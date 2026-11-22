package com.pel.chessoverlay;

import android.Manifest;
import android.app.Activity;
import android.content.SharedPreferences;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.projection.MediaProjectionManager;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.ArrayAdapter;
import android.widget.TextView;

/** Starts explicit, user-approved screen capture for LOCAL chess training. */
public final class MainActivity extends Activity {
    private static final int REQUEST_SCREEN = 191;
    private TextView status;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroller = new ScrollView(this);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(18), dp(30), dp(18), dp(30));
        scroller.addView(root);
        setContentView(scroller);
        label(root, "CHESS AUTO SCAN", 24);
        SharedPreferences prefs=getSharedPreferences("training",MODE_PRIVATE);
        String mode=prefs.getString("gameMode", legacyGameMode(prefs.getString("mode", "training")));
        Spinner selector=new Spinner(this);
        String[] modes={"PLAY_BOTS","ONLINE","ANALYSIS","POST_GAME_REVIEW"};
        selector.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, modes));
        for(int i=0;i<modes.length;i++) if(modes[i].equals(mode)) selector.setSelection(i);
        root.addView(selector, new LinearLayout.LayoutParams(-1, -2));
        status = label(root, "Mode aktif: "+mode, 15);
        selector.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
            public void onNothingSelected(android.widget.AdapterView<?> parent) {}
            public void onItemSelected(android.widget.AdapterView<?> parent, android.view.View view, int position, long id) {
                setMode(modes[position]);
            }
        });
        button(root, "Izinkan tampil di atas aplikasi", this::requestOverlay);
        button(root, "Mulai deteksi otomatis", this::startCaptureRequest);
        button(root, "Buka Chess.com", this::openChess);
        button(root, "Hentikan deteksi & overlay", () -> {
            stopService(new Intent(this, CaptureService.class));
            stopService(new Intent(this, OverlayService.class));
            status.setText("Deteksi berhenti.");
        });
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 15);
        }
    }

    private String legacyGameMode(String mode) {
        return "online".equals(mode) ? "ONLINE" : "PLAY_BOTS";
    }
    private int dp(int n) {return (int)(getResources().getDisplayMetrics().density*n+.5f);}
    private TextView label(LinearLayout root,String msg,int size) {
        TextView t=new TextView(this);t.setText(msg);t.setTextSize(size);
        t.setPadding(0,dp(9),0,dp(9));root.addView(t);return t;
    }
    private void button(LinearLayout root,String text,Runnable action) {
        Button b=new Button(this);
        b.setText(text);
        LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(-1, -2);
        params.setMargins(0, dp(6), 0, dp(6));
        root.addView(b, params);
        b.setOnClickListener(v->action.run());
    }
    private void setMode(String mode) {
        stopService(new Intent(this, CaptureService.class));
        stopService(new Intent(this, OverlayService.class));
        String legacyMode="ONLINE".equals(mode)?"online":"training";
        getSharedPreferences("training",MODE_PRIVATE).edit()
                .putString("gameMode",mode)
                .putString("mode",legacyMode)
                .remove("best").remove("mid").remove("worst")
                .remove("fen").remove("analysisId").remove("pvText")
                .remove("scanStatus").apply();
        status.setText("Mode aktif: "+mode+". Tekan Mulai Deteksi.");
    }

    private void enableTextMode() {
        stopService(new Intent(this, CaptureService.class));
        getSharedPreferences("training",MODE_PRIVATE).edit()
                .putString("mode","accessibility")
                .putString("scanStatus","a11y_waiting_permission")
                .remove("best").remove("mid").remove("worst")
                .remove("a11yCandidate").apply();
        if (Settings.canDrawOverlays(this)) {
            startService(new Intent(this, OverlayService.class));
        }
        status.setText("Mode baca notasi aktif. Aktifkan Chess Auto Scan di Accessibility HP, " +
                "kemudian buka Chess.com. Screenshot tidak diperlukan.");
    }

    private void requestOverlay() {
        if (Settings.canDrawOverlays(this)) {status.setText("Izin overlay sudah aktif.");return;}
        startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:"+getPackageName())));
    }
    private void startCaptureRequest() {
        if (!Settings.canDrawOverlays(this)) {
            status.setText("Aktifkan izin overlay terlebih dahulu.");requestOverlay();return;
        }
        MediaProjectionManager manager = (MediaProjectionManager)getSystemService(MEDIA_PROJECTION_SERVICE);
        startActivityForResult(manager.createScreenCaptureIntent(), REQUEST_SCREEN);
    }
    @Override protected void onActivityResult(int req,int result,Intent data) {
        super.onActivityResult(req,result,data);
        if (req != REQUEST_SCREEN) return;
        if (result != RESULT_OK || data == null) {
            status.setText("Izin tangkap layar dibatalkan. Scan tidak dijalankan.");return;
        }
        Intent overlay=new Intent(this,OverlayService.class);
        startService(overlay);
        Intent capture=new Intent(this,CaptureService.class);
        capture.putExtra(CaptureService.EXTRA_RESULT,result);
        capture.putExtra(CaptureService.EXTRA_DATA,data);
        if (Build.VERSION.SDK_INT>=26)startForegroundService(capture);
        else startService(capture);
        status.setText("Deteksi berjalan. Buka Chess.com dari posisi awal.");
    }
    private void openChess() {
        Intent launch=getPackageManager().getLaunchIntentForPackage("com.chess");
        if(launch==null){status.setText("Aplikasi Chess.com belum ditemukan.");return;}
        startActivity(launch);
    }
}
