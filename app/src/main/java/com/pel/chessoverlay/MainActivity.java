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
        label(root, "CHESS AUTO SCAN v0.7 · ACCESSIBILITY PROBE", 22);
        label(root, "Deteksi papan dan langkah otomatis dari tangkapan layar Android. " +
                "Buka Chess.com lalu mulai dari posisi awal permainan. Aplikasi ini bekerja lokal tanpa Termux.", 15);
        SharedPreferences prefs=getSharedPreferences("training",MODE_PRIVATE);
        String mode=prefs.getString("mode","training");
        status = label(root, "Mode aktif: "+("accessibility".equals(mode)?"ACCESSIBILITY TEXT TEST":("online".equals(mode)?"ONLINE DEMO":"PLAY BOTS"))+".", 15);
        button(root, "Mode Play Bots / Analysis", () -> setMode("training"));
        button(root, "Mode Online Demo (pertandingan teman)", () -> setMode("online"));
        button(root, "Mode baca notasi (tanpa screenshot)", this::enableTextMode);
        button(root, "Buka pengaturan Accessibility HP", () ->
                startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        button(root, "Lihat hasil baca notasi", () -> {
            SharedPreferences x=getSharedPreferences("training",MODE_PRIVATE);
            status.setText("Status: "+x.getString("scanStatus","belum aktif")+
                    " | Kandidat: "+x.getString("a11yCandidate","belum ada"));
        });
        button(root, "1. Izinkan tampil di atas aplikasi", this::requestOverlay);
        button(root, "2. Mulai deteksi otomatis (izin tangkap layar)", this::startCaptureRequest);
        button(root, "3. Buka Chess.com", this::openChess);
        button(root, "Hentikan deteksi & overlay", () -> {
            stopService(new Intent(this, CaptureService.class));
            stopService(new Intent(this, OverlayService.class));
            status.setText("Deteksi berhenti. Tidak ada tangkapan layar aktif.");
        });
        label(root, "MODE TEKS (eksperimen): aktifkan layanan Chess Auto Scan di Pengaturan > Aksesibilitas. " +
                "Buka Chess.com dan lihat status kandidat notasi. Jika a11y_no_move_text, aplikasi " +
                "Chess.com tidak mengekspos notasi yang bisa dibaca oleh layanan ini. " +
                "Kandidat bukan langkah yang terverifikasi. Mode ini TIDAK mengaktifkan panah Stockfish.", 14);
        label(root, "MODE ONLINE: Mulai scan SEBELUM pertandingan dimulai, ketika papan masih pada posisi awal. " +
                "Pindai hanya papan yang tampil di layar. Jika scan kehilangan sinkronisasi, mulai ulang sesi. " +
                "Mode ini untuk demonstrasi pertandingan yang disetujui kedua pemain, bukan untuk pertandingan kompetitif.",14);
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
    private void setMode(String mode) {
        stopService(new Intent(this, CaptureService.class));
        stopService(new Intent(this, OverlayService.class));
        getSharedPreferences("training",MODE_PRIVATE).edit()
                .putString("mode",mode)
                .remove("best").remove("mid").remove("worst")
                .remove("fen").remove("scanStatus").apply();
        status.setText("Mode: "+("online".equals(mode)?"ONLINE DEMO":"PLAY BOTS")+
                ". Tekan Mulai Deteksi. Mulai dari posisi awal papan.");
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
