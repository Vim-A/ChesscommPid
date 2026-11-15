package com.pel.chessoverlay;

import android.Manifest;
import android.app.Activity;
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
        label(root, "CHESS AUTO SCAN v0.4 · TRAINING", 22);
        label(root, "Deteksi papan dan langkah otomatis dari tangkapan layar Android. " +
                "Buka Chess.com lalu mulai dari posisi awal permainan. Aplikasi ini bekerja lokal tanpa Termux.", 15);
        status = label(root, "Pada APK hasil build, Stockfish berjalan lokal. Tekan Mulai Deteksi.", 15);
        button(root, "1. Izinkan tampil di atas aplikasi", this::requestOverlay);
        button(root, "2. Mulai deteksi otomatis (izin tangkap layar)", this::startCaptureRequest);
        button(root, "3. Buka Chess.com", this::openChess);
        button(root, "Hentikan deteksi & overlay", () -> {
            stopService(new Intent(this, CaptureService.class));
            stopService(new Intent(this, OverlayService.class));
            status.setText("Deteksi berhenti. Tidak ada tangkapan layar aktif.");
        });
        label(root, "PENTING: Saat Android menanyakan apa yang akan dibagikan, pilih Seluruh layar. " +
                "Setelah izin aktif, mulai permainan bot dari papan awal agar sistem bisa mempelajari " +
                "warna dan bentuk bidak. Jangan mengganti tema papan di tengah sesi. " +
                "Jika status out_of_sync, mulai sesi baru dari posisi awal. Panah hanya muncul saat posisi terkonfirmasi dan giliranmu.", 14);
        label(root, "Privasi: screenshot hanya diproses di memori HP, tanpa diunggah atau disimpan. " +
                "Sistem menampilkan notifikasi selama tangkapan layar berjalan.", 13);
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 15);
        }
    }

    private int dp(int n) {return (int)(getResources().getDisplayMetrics().density*n+.5f);}
    private TextView label(LinearLayout root,String msg,int size) {
        TextView t=new TextView(this);t.setText(msg);t.setTextSize(size);
        t.setPadding(0,dp(9),0,dp(9));root.addView(t);return t;
    }
    private void button(LinearLayout root,String text,Runnable action) {
        Button b=new Button(this);b.setText(text);root.addView(b);
        b.setOnClickListener(v->action.run());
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
