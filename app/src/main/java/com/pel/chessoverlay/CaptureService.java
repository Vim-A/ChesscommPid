package com.pel.chessoverlay;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.Looper;
import android.util.DisplayMetrics;
import android.util.Log;
import android.view.WindowManager;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.Arrays;
import java.util.concurrent.atomic.AtomicBoolean;

/** No Accessibility Service, root, or Chess.com injection is used. */
public final class CaptureService extends Service {
    public static final String EXTRA_RESULT="projectionResult";
    public static final String EXTRA_DATA="projectionData";
    public static final String ACTION_STOP="com.pel.chessoverlay.STOP_CAPTURE";
    public static final String ACTION_RESYNC="com.pel.chessoverlay.RESYNC_CAPTURE";
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private final AtomicBoolean busy=new AtomicBoolean(false);
    private HandlerThread captureThread;
    private Handler captureHandler;
    private MediaProjection projection;
    private VirtualDisplay display;
    private ImageReader reader;
    private int width,height,density;
    private boolean stopped=false;
    private volatile boolean pythonInitialized=false;
    private SharedPreferences sp;
    private long capturedFrameCount;
    private long processedFrameCount;
    private long skippedFrameCount;
    private long lastFrameTimestamp;
    private byte[] lastFrame;
    private double lastScaleX=1.0;
    private double lastScaleY=1.0;
    private volatile boolean needsStableFrame;
    private volatile boolean arrowsSteady;
    private volatile boolean mediaProjectionActive;
    private volatile boolean preserveStopStatus;
    private int consecutiveCaptureFailures;

    @Override public void onCreate() {
        super.onCreate();
        sp=getSharedPreferences("training",MODE_PRIVATE);
        sp.edit().putBoolean("captureServiceActive",true)
                .putBoolean("mediaProjectionActive",false)
                .putString("scanStatus","capture_service_starting").apply();
    }
    @Override public int onStartCommand(Intent intent,int flags,int id) {
        if (intent!=null && ACTION_STOP.equals(intent.getAction())) {stopSelf();return START_NOT_STICKY;}
        if (intent!=null && ACTION_RESYNC.equals(intent.getAction())) {
            if (projection!=null && !stopped) {
                arrowsSteady=false;
                needsStableFrame=true;
                sp.edit().putString("scanStatus","resyncing")
                        .remove("best").remove("bestScore").remove("mid").remove("worst")
                        .remove("pvText").remove("fen").remove("analysisId").apply();
                OverlayService.refresh();
                io.execute(()->{
                    if (Python.isStarted() && pythonInitialized) {
                        try {
                            Python.getInstance().getModule("embedded_engine").callAttr("force_resync");
                        } catch (Exception ignored) {
                        }
                    }
                });
            }
            return START_NOT_STICKY;
        }
        if(projection!=null)return START_NOT_STICKY;
        if (intent==null || !intent.hasExtra(EXTRA_DATA)) {
            preserveStopStatus=true;
            sp.edit().putString("scanStatus","capture_start_missing_permission")
                    .putBoolean("mediaProjectionActive",false).apply();
            OverlayService.refresh();
            stopSelf();return START_NOT_STICKY;
        }
        NotificationManager nm=(NotificationManager)getSystemService(NOTIFICATION_SERVICE);
        nm.createNotificationChannel(new NotificationChannel("autoscan","Chess Auto Scan",NotificationManager.IMPORTANCE_LOW));
        Intent stop=new Intent(this,CaptureService.class).setAction(ACTION_STOP);
        PendingIntent stopPi=PendingIntent.getService(this,7,stop,PendingIntent.FLAG_IMMUTABLE|PendingIntent.FLAG_UPDATE_CURRENT);
        Notification notification=new Notification.Builder(this,"autoscan")
                .setSmallIcon(android.R.drawable.ic_menu_camera)
                .setContentTitle("Chess Training · screen capture active")
                .setContentText("Memindai papan lokal untuk latihan · Tekan Hentikan untuk berhenti")
                .setOngoing(true).addAction(android.R.drawable.ic_media_pause,"Hentikan",stopPi).build();
        if (Build.VERSION.SDK_INT>=29)
            startForeground(45,notification,ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
        else startForeground(45,notification);
        MediaProjectionManager manager=(MediaProjectionManager)getSystemService(MEDIA_PROJECTION_SERVICE);
        Intent data;
        if (Build.VERSION.SDK_INT>=33)
            data=intent.getParcelableExtra(EXTRA_DATA,Intent.class);
        else data=intent.getParcelableExtra(EXTRA_DATA);
        if(data==null){
            preserveStopStatus=true;
            sp.edit().putString("scanStatus","capture_start_missing_permission")
                    .putBoolean("mediaProjectionActive",false).apply();
            OverlayService.refresh();
            stopSelf();return START_NOT_STICKY;
        }
        projection=manager.getMediaProjection(intent.getIntExtra(EXTRA_RESULT,0),data);
        if(projection==null){
            preserveStopStatus=true;
            sp.edit().putString("scanStatus","capture_start_failed")
                    .putBoolean("mediaProjectionActive",false).apply();
            OverlayService.refresh();
            stopSelf();return START_NOT_STICKY;
        }
        sp.edit().remove("playerColor").remove("best").remove("mid").remove("worst")
                .remove("fen").remove("analysisId").remove("pvText")
                .remove("finalVerifiedFEN").remove("gameResult")
                .remove("terminationReason").apply();
        captureThread=new HandlerThread("ChessCapture");captureThread.start();
        captureHandler=new Handler(captureThread.getLooper());
        DisplayMetrics metrics=new DisplayMetrics();
        ((WindowManager)getSystemService(WINDOW_SERVICE)).getDefaultDisplay().getRealMetrics(metrics);
        width=metrics.widthPixels;height=metrics.heightPixels;density=metrics.densityDpi;
        projection.registerCallback(new MediaProjection.Callback() {
            @Override public void onStop(){
                if(stopped)return;
                preserveStopStatus=true;
                mediaProjectionActive=false;
                sp.edit().putBoolean("mediaProjectionActive",false)
                        .putString("scanStatus","capture_interrupted_projection_stopped")
                        .remove("best").remove("mid").remove("worst").apply();
                Log.w("ChessAutoScan","MediaProjection stopped unexpectedly");
                ui.post(()->{OverlayService.refresh();stopSelf();});
            }
            @Override public void onCapturedContentResize(int w,int h) {
                if (Build.VERSION.SDK_INT >= 34 && w>0 && h>0)
                    ui.post(()->resize(w,h));
            }
        },captureHandler);
        try {
            reader=ImageReader.newInstance(width,height,PixelFormat.RGBA_8888,2);
            display=projection.createVirtualDisplay("ChessTrainingFullScreen",width,height,density,
                    DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,reader.getSurface(),null,captureHandler);
        } catch(Exception error) {
            preserveStopStatus=true;
            sp.edit().putString("scanStatus","capture_start_failed: "+error.getClass().getSimpleName())
                    .putBoolean("mediaProjectionActive",false).apply();
            Log.e("ChessAutoScan","Virtual display creation failed",error);
            OverlayService.refresh();
            stopSelf();return START_NOT_STICKY;
        }
        if(display==null) {
            preserveStopStatus=true;
            sp.edit().putString("scanStatus","capture_start_failed: no_virtual_display")
                    .putBoolean("mediaProjectionActive",false).apply();
            OverlayService.refresh();
            stopSelf();return START_NOT_STICKY;
        }
        mediaProjectionActive=true;
        sp.edit().putBoolean("captureServiceActive",true)
                .putBoolean("mediaProjectionActive",true)
                .putString("scanStatus","capture_active_waiting_for_board").apply();
        ui.postDelayed(loop,400);
        return START_NOT_STICKY;
    }
    private void resize(int w,int h) {
        if(stopped||display==null||reader==null||(w==width&&h==height))return;
        ImageReader next=ImageReader.newInstance(w,h,PixelFormat.RGBA_8888,2);
        display.resize(w,h,density);
        display.setSurface(next.getSurface());
        reader.close();reader=next;width=w;height=h;
        lastFrame=null;
        sp.edit().remove("best").remove("mid").remove("worst").apply();
        OverlayService.refresh();
    }
    private final Runnable loop=new Runnable(){
        @Override public void run() {
            if(stopped)return;
            if(!busy.get()) {
                OverlayService.setScanHidden(true);
                ui.postDelayed(()->{
                    if(stopped)return;
                    try {
                        ImageReader r=reader;
                        if(r!=null) {
                            Image image=r.acquireLatestImage();
                            if(image!=null) {
                                consecutiveCaptureFailures=0;
                                try {
                                    if (busy.compareAndSet(false,true)) {
                                        Bitmap shot=toBitmap(image);
                                        int ow=shot.getWidth();int oh=shot.getHeight();
                                        int newW=Math.min(480,ow);
                                        int newH=Math.max(1,(int)Math.round((double)oh*newW/ow));
                                        Bitmap small=Bitmap.createScaledBitmap(shot,newW,newH,true);
                                        shot.recycle();
                                        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
                                        small.compress(Bitmap.CompressFormat.JPEG,82,bytes);
                                        small.recycle();
                                         byte[] jpg=bytes.toByteArray();
                                         capturedFrameCount++;
                                         long frameTimestamp=android.os.SystemClock.elapsedRealtime();
                                         lastFrameTimestamp=frameTimestamp;
                                         if (lastFrame != null && Arrays.equals(lastFrame, jpg)
                                                 && !needsStableFrame) {
                                             skippedFrameCount++;
                                             busy.set(false);
                                             return;
                                         }
                                         needsStableFrame=false;
                                         lastFrame=jpg;
                                         lastScaleX=(double)ow/newW;
                                         lastScaleY=(double)oh/newH;
                                         processedFrameCount++;
                                         io.execute(()->observe(jpg,lastScaleX,
                                                 lastScaleY,frameTimestamp));
                                    }
                                } finally {image.close();}
                            } else if (lastFrame != null) {
                                consecutiveCaptureFailures=0;
                                if (needsStableFrame && busy.compareAndSet(false,true)) {
                                    needsStableFrame=false;
                                    long frameTimestamp=android.os.SystemClock.elapsedRealtime();
                                    lastFrameTimestamp=frameTimestamp;
                                    processedFrameCount++;
                                    byte[] cached=lastFrame;
                                    double sx=lastScaleX, sy=lastScaleY;
                                    io.execute(()->observe(cached,sx,sy,frameTimestamp));
                                }
                            } else {
                                consecutiveCaptureFailures++;
                                if(consecutiveCaptureFailures>=5) {
                                    needsStableFrame=true;
                                    sp.edit().putString("scanStatus","capture_waiting_for_frame")
                                            .remove("best").remove("mid").remove("worst").apply();
                                    ui.post(OverlayService::refresh);
                                }
                            }
                        }
                    } catch(Exception e) {
                        busy.set(false);
                        needsStableFrame=true;
                        consecutiveCaptureFailures++;
                        String reason="frame_capture_failed: "+e.getClass().getSimpleName();
                        sp.edit().putString("scanStatus",reason)
                                .remove("best").remove("mid").remove("worst").apply();
                        Log.e("ChessAutoScan",reason,e);
                        ui.post(OverlayService::refresh);
                    }
                    finally {OverlayService.setScanHidden(false);}
                },50);
            }
            long nextDelay=(arrowsSteady && !needsStableFrame)?750L:400L;
            ui.postDelayed(this,nextDelay);
        }
    };
    private Bitmap toBitmap(Image image) {
        Image.Plane plane=image.getPlanes()[0];
        ByteBuffer buffer=plane.getBuffer();
        int stride=plane.getRowStride(),pixel=plane.getPixelStride();
        int padded=image.getWidth()+(stride-pixel*image.getWidth())/pixel;
        Bitmap wide=Bitmap.createBitmap(padded,image.getHeight(),Bitmap.Config.ARGB_8888);
        wide.copyPixelsFromBuffer(buffer);
        Bitmap copy=Bitmap.createBitmap(wide,0,0,image.getWidth(),image.getHeight());
        wide.recycle();return copy;
    }
    private void observe(byte[] jpeg,double scaleX,double scaleY,long frameTimestamp) {
        try {
            if (!Python.isStarted()) {
                Python.start(new AndroidPlatform(getApplicationContext()));
            }
            if (!pythonInitialized) {
                String enginePath=getApplicationInfo().nativeLibraryDir+"/libstockfish.so";
                String visualModelPath=new java.io.File(getFilesDir(),"piece-templates.json")
                        .getAbsolutePath();
                Python.getInstance().getModule("embedded_engine")
                        .callAttr("initialize",enginePath,visualModelPath);
                Python.getInstance().getModule("embedded_engine").callAttr("reset");
                pythonInitialized=true;
            }
            String activeMode=sp.getString("gameMode", "");
            if (activeMode.isEmpty()) {
                String legacy=sp.getString("mode", "training");
                activeMode="online".equals(legacy)?"ONLINE":"PLAY_BOTS";
            }
            String backendMode="ONLINE".equals(activeMode)?"online":"training";
            String playerColor=sp.getString("playerColor", "");
            String result=Python.getInstance().getModule("embedded_engine")
                    .callAttr("observe",jpeg,backendMode,playerColor,frameTimestamp)
                    .toString();
            JSONObject obj=new JSONObject(result);
            String status=obj.optString("status","");
            if("frame_out_of_order".equals(status))skippedFrameCount++;
            JSONObject diagnostics=obj.optJSONObject("diagnostics");
            if (diagnostics != null) {
                diagnostics.put("capturedFrameCount",capturedFrameCount);
                diagnostics.put("processedFrameCount",processedFrameCount);
                diagnostics.put("skippedFrameCount",skippedFrameCount);
                diagnostics.put("frameTimestamp",frameTimestamp);
                diagnostics.put("latestFrameTimestamp",lastFrameTimestamp);
                diagnostics.put("sessionId",obj.optString("sessionId",""));
                diagnostics.put("gameMode",activeMode);
                diagnostics.put("captureServiceActive",!stopped);
                diagnostics.put("mediaProjectionActive",mediaProjectionActive);
                Log.i("ChessAutoScan",diagnostics.toString());
                sp.edit().putString("trackingDiagnostics", diagnostics.toString())
                        .putLong("capturedFrameCount", capturedFrameCount)
                        .putLong("processedFrameCount", processedFrameCount)
                        .putLong("skippedFrameCount", skippedFrameCount)
                        .putLong("lastFrameTimestamp", lastFrameTimestamp)
                        .putString("playerColor", obj.optString("playerColor", sp.getString("playerColor", "")))
                        .apply();
            }
            if(!obj.optBoolean("ok",false)) {
                String error=obj.optString("error","unknown_error");
                needsStableFrame=true;
                sp.edit().putString("scanStatus",status+": "+error)
                        .remove("best").remove("mid").remove("worst").apply();
                ui.post(OverlayService::refresh);
                return;
            }
            if("frame_out_of_order".equals(status))return;
            String responsePlayerColor=obj.optString("playerColor","");
            String sideToMove=obj.optString("sideToMove","");
            boolean playerTurn=!responsePlayerColor.isEmpty()
                    && responsePlayerColor.equals(sideToMove);
            String trackingState=diagnostics==null?"":diagnostics.optString("trackingState","");
            String warning=obj.optString("engine_warning","");
            needsStableFrame=status.startsWith("confirming_")
                    || status.startsWith("verifying_")
                    || status.startsWith("ui_obscured_")
                    || !warning.isEmpty()
                    || "syncing_position".equals(status)
                    || "visual_position_mismatch".equals(status)
                    || "ambiguous_two_move_candidates".equals(status)
                    || status.endsWith("confirmation_timeout")
                    || "UI_OBSCURED".equals(trackingState)
                    || "VERIFYING_POSITION".equals(trackingState)
                    // Recovery needs repeated identical frames; without this the
                    // duplicate-frame filter starves the tracker and the overlay
                    // stays on the mismatch status until the screen changes.
                    || ("RECOVERING".equals(trackingState)
                        && !"recovery_unresolved".equals(status))
                    || "board_repositioned".equals(status);
            if(!warning.isEmpty())status += " | engine: " + warning;
            if((status.startsWith("ui_obscured_")||status.startsWith("verifying_"))
                    && diagnostics!=null) {
                String debug=diagnostics.optString("debugStatus","");
                if(!debug.isEmpty())status += " | " + debug;
            }
            SharedPreferences.Editor edit=sp.edit().putString("scanStatus",status)
                     .putString("playerColor",responsePlayerColor)
                     .putString("sideToMove",sideToMove)
                     .remove("best").remove("bestScore").remove("mid").remove("worst").remove("pvText")
                     .remove("fen").remove("analysisId");

            JSONObject rect=obj.optJSONObject("rect");
            String fen=obj.optString("fen","");
            boolean gameOver=diagnostics!=null
                    && diagnostics.optBoolean("gameOverDetected",false);
            if(gameOver && !fen.isEmpty()) {
                edit.putString("finalVerifiedFEN",fen)
                        .putString("gameResult",obj.optString("gameResult",""))
                        .putString("terminationReason",obj.optString("terminationReason",""));
            } else if("waiting_for_opening".equals(status)) {
                edit.remove("finalVerifiedFEN").remove("gameResult")
                        .remove("terminationReason");
            }
            if(obj.optBoolean("trusted",false) && playerTurn && rect!=null
                    && rect.optInt("size")>0 && !fen.isEmpty()) {
                edit.putInt("x",(int)Math.round(rect.optDouble("x")*scaleX));
                edit.putInt("y",(int)Math.round(rect.optDouble("y")*scaleY));
                edit.putInt("size",(int)Math.round(rect.optDouble("size")*scaleX));
                edit.putBoolean("blackBottom",obj.optBoolean("blackBottom",false));
                edit.putBoolean("border",false);
                 edit.putString("fen",fen);
                 edit.putString("analysisId",obj.optString("analysisId",fen));
                 JSONArray moves=obj.optJSONArray("moves");
                 // Only the top engine move is shown. Later entries are used
                 // as a fallback when the top move fails the screen check.
                 if(moves!=null)for(int i=0;i<moves.length();i++){
                     JSONObject mv=moves.optJSONObject(i);
                     if(mv==null)continue;
                     String uci=mv.optString("uci","");
                     if(!uci.matches("[a-h][1-8][a-h][1-8][qrbn]?")
                             || !moveStartsFromPlayerPiece(fen,uci,responsePlayerColor))continue;
                     String score=formatScore(mv);
                     edit.putString("best",uci);
                     edit.putString("bestScore",score);
                     StringBuilder pvText=new StringBuilder("Terbaik: ")
                             .append(mv.optString("san",uci)).append("  (").append(score).append(")");
                     JSONArray line=mv.optJSONArray("pv");
                     if(line!=null&&line.length()>1){
                         pvText.append("\nLanjutan:");
                         for(int j=1;j<line.length()&&j<5;j++){
                             JSONObject step=line.optJSONObject(j);
                             if(step!=null)pvText.append(" ").append(step.optString("san",step.optString("uci","")));
                         }
                     }
                     edit.putString("pvText",pvText.toString());
                     break;
                 }

             }

            arrowsSteady=obj.optBoolean("trusted",false) && playerTurn
                    && status.startsWith("ready_") && warning.isEmpty();
            edit.apply();
            ui.post(OverlayService::refresh);
        } catch(Exception ex) {
            String name=ex.getClass().getSimpleName();
            needsStableFrame=true;
            sp.edit().putString("scanStatus","error: "+name+" "+ex.getMessage())
                    .remove("best").remove("mid").remove("worst").apply();
            ui.post(OverlayService::refresh);
        } finally {
            busy.set(false);
        }
    }
    private String formatScore(JSONObject move) {
        if (move.has("mate") && !move.isNull("mate")) {
            return "M" + move.optInt("mate");
        }
        return String.format(java.util.Locale.US, "%+.2f", move.optDouble("cp", 0) / 100.0);
    }
    private boolean moveStartsFromPlayerPiece(String fen,String uci,String playerColor) {
        if(fen==null||uci==null||uci.length()<2)return false;
        String[] fields=fen.split(" ",2);
        String[] ranks=fields[0].split("/");
        if(ranks.length!=8)return false;
        int targetFile=uci.charAt(0)-'a';
        int targetRank=8-(uci.charAt(1)-'0');
        if(targetFile<0||targetFile>7||targetRank<0||targetRank>7)return false;
        int file=0;
        for(char token:ranks[targetRank].toCharArray()) {
            if(Character.isDigit(token)) {
                file+=token-'0';
            } else {
                if(file==targetFile) {
                    return "white".equals(playerColor)
                            ? Character.isUpperCase(token)
                            : "black".equals(playerColor)&&Character.isLowerCase(token);
                }
                file++;
            }
        }
        return false;
    }
    @Override public void onDestroy() {
        stopped=true;ui.removeCallbacks(loop);
        OverlayService.setScanHidden(false);
        mediaProjectionActive=false;
        SharedPreferences.Editor lifecycle=sp.edit()
                .putBoolean("captureServiceActive",false)
                .putBoolean("mediaProjectionActive",false);
        if(!preserveStopStatus && projection!=null)
            lifecycle.putString("scanStatus","capture_service_stopped");
        lifecycle.apply();
        if(display!=null){display.release();display=null;}
        if(reader!=null){reader.close();reader=null;}
        if(projection!=null){projection.stop();projection=null;}
        if(captureThread!=null){captureThread.quitSafely();captureThread=null;}
        io.shutdownNow();
        if (Python.isStarted()) {
            try {
                Python.getInstance().getModule("embedded_engine").callAttr("close");
            } catch (Exception ignored) {
            }
        }
        OverlayService.refresh();
        super.onDestroy();
    }
    @Override public IBinder onBind(Intent intent){return null;}
}
