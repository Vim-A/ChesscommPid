# Chess Auto Scan v0.7 — Accessibility text probe

## Tujuan
Menguji apakah aplikasi Chess.com Android mengekspos **notasi langkah** sebagai teks atau *contentDescription* melalui API aksesibilitas Android. **Tidak memerlukan screenshot**, tetapi **tidak dijamin** notasi pertandingan live benar-benar tersedia. Ini **belum** membangun posisi Stockfish atau menampilkan panah dari data Accessibility.

## Yang baru
- `ChessMoveAccessibilityService.java`: hanya menerima event paket `com.chess`, membatasi 500 node per pemindaian, hanya menyimpan kandidat notasi (`e2e4`, `e4`, `Nf3`, `O-O`) bukan seluruh teks UI.
- `ChessNotation.java`: parser notasi untuk pengujian awal. Kandidat belum diverifikasi sebagai langkah legal pada posisi sekarang.
- `res/xml/chess_accessibility.xml`: izin layanan aksesibilitas dengan `canRetrieveWindowContent`.
- Tombol baru **Mode baca notasi (tanpa screenshot)** dan **Buka pengaturan Accessibility HP**.
- Overlay status `A11Y · SCAN: a11y_candidate_...`, `a11y_no_move_text`, atau `a11y_no_accessible_tree`. Panah dari mode screenshot sebelumnya selalu disembunyikan ketika mode ini aktif.

## Cara menggunakan
1. Ekstrak ZIP patch ke akar proyek `ChesscommPid` (pertahankan `.github/workflows/build.yml` yang sebelumnya berhasil).
2. Commit dan push perubahan; jalankan GitHub Actions dan instal APK build baru.
3. Buka Chess Auto Scan > **Mode baca notasi (tanpa screenshot)**.
4. Buka pengaturan **Accessibility** Android dan aktifkan **Chess Auto Scan**. Android dapat meminta **Allow restricted settings** pada APK sideload; aktifkan hanya setelah kamu memeriksa kode aplikasi dan yakin dapat mempercayainya.
5. Buka Chess.com di mode bot atau halaman analisis, lalu lihat overlay `A11Y` dan tombol **Lihat hasil baca notasi**.
6. Jika `a11y_no_move_text` muncul, itu berarti UI saat ini belum mengekspos notasi yang dapat dibaca. Kita tidak bisa menyimpulkan data langkah live bisa diambil tanpa menguji aplikasi asli.

## Privasi dan keterbatasan
- Membaca teks dari **hanya** paket `com.chess`; tidak mengambil screenshot atau menyimpan percakapan, identitas, dan teks bebas.
- Data yang tersimpan secara lokal hanya kandidat notasi terakhir, jumlah, dan status. Tidak ada jaringan yang digunakan modul ini.
- Tidak menggunakan gesture injection, intersepsi trafik, root, atau upaya melewati perlindungan screenshot Android.
- Kandidat `e4` dapat berarti koordinat petak, bukan langkah. Jangan menganggapnya langkah terkonfirmasi tanpa verifikasi urutan legal.
- Aplikasi lain mungkin hanya menggambar papan sebagai Canvas tanpa semantik aksesibilitas; dalam kondisi itu layanan tidak bisa membaca setiap gerakan.
- Mode ini masih **eksperimen diagnostik**, bukan produk final otomatis dan belum diuji langsung pada HP.

## Integrasi
Jika tes nyata menampilkan notasi langkah yang konsisten, tahap berikutnya adalah membuat parser yang validasi urutan SAN/UCI dengan `python-chess`, lalu merekonstruksi FEN. Untuk penempatan panah juga dibutuhkan koordinat papan yang benar; Accessibility Service tidak otomatis menyediakan lokasi 64 petak.

## Git
```powershell
git add .
git commit -m "Add accessibility notation probe v0.7"
git pull --rebase origin main
git push origin main
```
