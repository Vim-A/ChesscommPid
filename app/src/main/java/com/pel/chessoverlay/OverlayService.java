package com.pel.chessoverlay;

import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.os.Build;
import android.os.IBinder;
import android.provider.Settings;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** Non-touchable arrows. Floating label can be dragged; the screenshot capture hides it. */
public final class OverlayService extends Service {
    private static OverlayService current;
    private WindowManager wm;
    private ArrowView arrows;
    private LinearLayout bubble;
    private TextView title;
    private TextView pv;
    private WindowManager.LayoutParams bubbleParams;
    private boolean pvExpanded;

    @Override public int onStartCommand(Intent intent,int flags,int startId) {
        if(!Settings.canDrawOverlays(this)){stopSelf();return START_NOT_STICKY;}
        if(wm==null)createWindows();
        current=this;
        refresh();
        return START_STICKY;
    }
    public static void setScanHidden(boolean hidden) {
        OverlayService s=current;
        if(s==null)return;
        if(s.arrows!=null)s.arrows.setVisibility(hidden?View.INVISIBLE:View.VISIBLE);
        if(s.bubble!=null)s.bubble.setVisibility(hidden?View.INVISIBLE:View.VISIBLE);
    }
    public static void refresh() {
        OverlayService s=current;
        if(s==null)return;
        if(s.arrows!=null)s.arrows.invalidate();
        if(s.title!=null) {
            String status=s.getSharedPreferences("training",MODE_PRIVATE).getString("scanStatus","belum mulai");
            SharedPreferences preferences=s.getSharedPreferences("training",MODE_PRIVATE);
            String mode=preferences.getString("gameMode", "");
            if (mode.isEmpty()) {
                String legacy=preferences.getString("mode", "training");
                mode="online".equals(legacy)?"ONLINE":("accessibility".equals(legacy)?"ACCESSIBILITY":"PLAY_BOTS");
            }
            String prefix="ONLINE".equals(mode)?"ONLINE":("ANALYSIS".equals(mode)?"ANALYSIS":("POST_GAME_REVIEW".equals(mode)?"REVIEW":("ACCESSIBILITY".equals(mode)?"A11Y":"BOT")));
            s.title.setText(prefix+" · "+status);
            if (s.pv != null) {
                s.pv.setText(s.pvText(s.getSharedPreferences("training", MODE_PRIVATE)));
                s.pv.setVisibility(s.pvExpanded ? View.VISIBLE : View.GONE);
            }
        }
    }
    private String pvText(SharedPreferences preferences) {
        return preferences.getString("pvText", "PV belum tersedia");
    }
    private void createWindows() {
        wm=(WindowManager)getSystemService(Context.WINDOW_SERVICE);
        arrows=new ArrowView(this);
        WindowManager.LayoutParams full=new WindowManager.LayoutParams(
                -1,-1,WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE|
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT);
        full.alpha=.85f;
        full.gravity=Gravity.TOP|Gravity.START;
        if (Build.VERSION.SDK_INT >= 28) {
            full.layoutInDisplayCutoutMode =
                    WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        }
        wm.addView(arrows,full);
        bubble=new LinearLayout(this);
        bubble.setOrientation(LinearLayout.VERTICAL);
        bubble.setPadding(12,8,12,8);
        bubble.setBackgroundColor(0xDA182532);
        LinearLayout header=new LinearLayout(this);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);
        title=new TextView(this);
        title.setTextColor(Color.WHITE);title.setTextSize(12);
        title.setText("SCAN: menunggu");
        title.setPadding(9,8,9,8);
        header.addView(title);
        TextView resync=new TextView(this);
        resync.setText("↻");
        resync.setTextColor(0xFF22E57A);
        resync.setTextSize(15);
        resync.setPadding(12,6,10,6);
        resync.setOnClickListener(v -> startService(
                new Intent(this, CaptureService.class).setAction(CaptureService.ACTION_RESYNC)));
        header.addView(resync);
        bubble.addView(header);
        pv=new TextView(this);
        pv.setTextColor(0xFFE5F4F7);
        pv.setTextSize(11);
        pv.setPadding(9,4,9,8);
        pv.setVisibility(View.GONE);
        bubble.addView(pv);
        title.setOnClickListener(v -> { pvExpanded = !pvExpanded; refresh(); });
        bubbleParams=new WindowManager.LayoutParams(-2,-2,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE,PixelFormat.TRANSLUCENT);
        bubbleParams.gravity=Gravity.TOP|Gravity.START;
        bubbleParams.x=12;bubbleParams.y=75;
        wm.addView(bubble,bubbleParams);
        title.setOnTouchListener(new View.OnTouchListener(){
            int ix,iy;float sx,sy;
            @Override public boolean onTouch(View v,MotionEvent e){
                switch(e.getAction()){
                    case MotionEvent.ACTION_DOWN:
                        ix=bubbleParams.x;iy=bubbleParams.y;sx=e.getRawX();sy=e.getRawY();return true;
                    case MotionEvent.ACTION_MOVE:
                        bubbleParams.x=ix+(int)(e.getRawX()-sx);
                        bubbleParams.y=iy+(int)(e.getRawY()-sy);
                        wm.updateViewLayout(bubble,bubbleParams);return true;
                    case MotionEvent.ACTION_UP:
                        if(Math.hypot(e.getRawX()-sx,e.getRawY()-sy)<12f)v.performClick();
                        return true;
                }return false;
            }
        });
    }
    @Override public void onDestroy() {
        if(current==this)current=null;
        if(wm!=null) {
            if(arrows!=null){wm.removeView(arrows);arrows=null;}
            if(bubble!=null){wm.removeView(bubble);bubble=null;}
            wm=null;
        }
        super.onDestroy();
    }
    @Override public IBinder onBind(Intent i){return null;}
}
