# Chess Auto Scan v0.8: Intelligent Chess Engine & Predictive Analysis

Saya sedang mengembangkan aplikasi Android bernama **Chess Auto Scan**. Proyek ini sudah memiliki integrasi Stockfish, pembacaan papan melalui screen capture dan Accessibility Service, serta overlay rekomendasi langkah.

Saya ingin kamu bertindak sebagai Senior Android Engineer, Chess Engine Developer, Computer Vision Engineer, dan Machine Learning Engineer.

**Tugas utama kamu adalah memperbaiki seluruh sistem yang sudah ada dan membangun Chess Intelligence Engine yang akurat, responsif, dan stabil. Jangan membuat proyek baru dari awal.**

## 1. Audit dan Perbaikan Sistem

Baca seluruh source code pada repository terlebih dahulu.

Fokus pada:

- `MainActivity.java`
- `CaptureService.java`
- `ArrowView.java`
- `auto_vision.py`
- `embedded_engine.py`
- Semua file Accessibility Service
- Konfigurasi Android Manifest
- Seluruh pengujian dan GitHub Actions

Identifikasi dan perbaiki:

1. Rekomendasi langkah ilegal.
2. Ratu yang disarankan bergerak meskipun jalurnya terhalang pion.
3. Posisi internal yang tidak sinkron dengan papan sebenarnya.
4. Kesalahan deteksi giliran putih dan hitam.
5. Kesalahan orientasi papan.
6. Overlay yang menampilkan rekomendasi kedaluwarsa.
7. Deteksi langkah yang terlewat ketika pemain dan lawan bergerak cepat.
8. Masalah sinkronisasi antara Accessibility, Computer Vision, dan Stockfish.

Jangan hanya menambahkan validasi visual. Cari akar penyebab kesalahan pada seluruh pipeline.

## 2. Chess Rule Validation Engine

Gunakan `python-chess` sebagai sumber utama validasi aturan.

Sistem wajib mendukung:

- Pawn: satu atau dua langkah awal, diagonal capture, en passant, promotion.
- Knight: L-shaped movement dan dapat melompati bidak.
- Bishop: gerakan diagonal tanpa melewati bidak.
- Rook: horizontal dan vertikal tanpa melewati bidak.
- Queen: gabungan rook dan bishop tanpa melompati bidak.
- King: satu petak, castling, dan tidak boleh masuk ke petak yang diserang.

Validasi seluruh aturan tambahan:

- Check dan checkmate.
- Stalemate.
- Pin.
- Castling rights.
- En passant.
- Pawn promotion.
- Threefold repetition.
- Fifty-move rule.
- Draw conditions.

Gunakan validasi wajib:

```python
if move not in board.legal_moves:
    reject_move()
    clear_overlay()
    request_resynchronization()
```

Setiap rekomendasi Stockfish harus diperiksa kembali menggunakan posisi papan yang paling baru.

Jangan pernah menampilkan rekomendasi jika board state belum terverifikasi.

## 3. Automatic Board State Synchronization

Bangun sistem yang mempertahankan posisi papan menggunakan FEN sebagai single source of truth.

Pipeline:

`Input → Move Detection → Move Validation → Board State Update → Position Verification → Engine Analysis → Overlay`

Gunakan state machine:

- WAITING_FOR_BOARD
- BOARD_DETECTED
- POSITION_CONFIRMED
- WAITING_FOR_MOVE
- MOVE_DETECTED
- VALIDATING_MOVE
- ANALYZING
- ANALYSIS_READY
- OUT_OF_SYNC

Persyaratan:

1. Identifikasi posisi awal secara otomatis jika datanya tersedia.
2. Rekonstruksi papan berdasarkan urutan langkah yang valid.
3. Simpan history posisi dan langkah.
4. Pastikan perubahan papan berasal dari langkah yang sah.
5. Tangani pergantian orientasi papan.
6. Abaikan animasi gerakan yang belum selesai.
7. Batalkan hasil analisis lama ketika posisi berubah.
8. Jika terdapat beberapa kemungkinan posisi, jangan memilih secara acak.
9. Jika kehilangan sinkronisasi, hentikan overlay dan tampilkan status yang jelas.
10. Dukung resynchronization dari riwayat notasi yang tersedia.

Accessibility Service hanya boleh membaca informasi yang memang diekspos oleh aplikasi. Jangan mencoba melewati proteksi screen capture atau mengakses data privat.

## 4. Predictive Chess Analysis: 2–5 Langkah ke Depan

Bangun modul prediksi variasi langkah menggunakan Stockfish sebagai mesin analisis utama.

Saya ingin sistem mampu mengevaluasi kemungkinan respons lawan dan kelanjutan permainan dengan konfigurasi:

- 2 ply
- 3 ply
- 4 ply
- 5 ply

Berikan juga pilihan analisis berdasarkan kedalaman engine dan batas waktu.

Gunakan Stockfish MultiPV untuk menghasilkan tiga atau lebih kandidat langkah legal.

Untuk setiap kandidat, hasilkan:

- Move UCI.
- Move SAN.
- Evaluation score.
- Principal Variation.
- Predicted opponent response.
- Continuation line.
- Mate score jika ada.
- Search depth.
- Analysis time.

Contoh:

```json
{
  "position_verified": true,
  "side_to_move": "white",
  "best_move": "g1f3",
  "evaluation_cp": 35,
  "search_depth": 18,
  "variation": [
    "g1f3",
    "b8c6",
    "f1c4",
    "g8f6",
    "e1g1"
  ],
  "alternatives": [
    {
      "move": "d2d4",
      "evaluation_cp": 22
    },
    {
      "move": "b1c3",
      "evaluation_cp": 15
    }
  ]
}
```

Variasi merupakan hasil analisis engine, bukan jaminan bahwa lawan akan memilih urutan tersebut.

Jangan menciptakan langkah atau skor evaluasi tanpa output engine yang sebenarnya.

## 5. Opponent Move Prediction

Tambahkan modul Machine Learning opsional untuk mempelajari kecenderungan pilihan langkah lawan dari data pertandingan yang sah.

Tujuan model:

- Memperkirakan beberapa langkah respons yang mungkin dipilih.
- Mengidentifikasi kecenderungan pembukaan.
- Menganalisis pola agresif dan defensif.
- Menghasilkan distribusi probabilitas pada langkah legal.
- Membandingkan respons model dengan principal variation Stockfish.

Gunakan data PGN publik yang memiliki izin penggunaan sesuai.

Buat pipeline:

`PGN Dataset → Preprocessing → Board Encoding → Legal Move Masking → Training → Evaluation → Model Export`

Syarat:

1. Gunakan FEN atau representasi papan sebagai input.
2. Gunakan legal move mask untuk mencegah prediksi langkah ilegal.
3. Gunakan baseline sederhana sebelum melatih model kompleks.
4. Pisahkan data berdasarkan pertandingan untuk menghindari data leakage.
5. Evaluasi Top-1, Top-3, dan Top-5 move accuracy.
6. Evaluasi kalibrasi probabilitas.
7. Bandingkan model terhadap baseline berbasis frekuensi dan Stockfish.
8. Jangan menampilkan persentase probabilitas jika model belum terkalibrasi.
9. Pastikan model dapat berjalan dengan sumber daya Android yang terbatas.

Machine Learning merupakan komponen tambahan. Sistem analisis harus tetap bekerja jika model belum tersedia.

## 6. Real-Time Analysis Backend

Bangun architecture modular yang mendukung analisis secara asynchronous.

Pisahkan komponen:

- BoardReader
- AccessibilityNotationReader
- BoardStateManager
- LegalMoveValidator
- EngineManager
- PredictionManager
- AnalysisController
- OverlayRenderer

Persyaratan performa:

- Jangan menjalankan engine di Android UI Thread.
- Batalkan proses analisis lama ketika FEN berubah.
- Gunakan position hash atau analysis ID.
- Gunakan cache hanya jika posisi dan parameter analisis sama.
- Batasi CPU dan memory usage.
- Tangani engine timeout dan crash.
- Jangan memblokir interaksi pengguna.
- Gunakan debouncing pada input yang berubah cepat.
- Ukur latency masing-masing tahap.

Hasil analisis hanya boleh dikirim ke overlay jika position hash cocok dengan posisi yang sedang aktif.

## 7. Overlay Recommendation System

Perbaiki tampilan rekomendasi langkah.

Untuk mode Play Bots dan Analysis, tampilkan:

**BEST (Hijau)**

Langkah dengan evaluasi terbaik menurut engine.

**ALTERNATIVE (Kuning)**

Alternatif langkah legal dengan evaluasi yang lebih rendah.

**RISKY (Merah)**

Langkah legal yang berpotensi menyebabkan kerugian posisi.

Jangan menganggap langkah RISKY selalu langkah terburuk secara absolut.

Tampilan overlay:

- Panah dari pusat petak asal ke pusat petak tujuan.
- Koordinat mengikuti orientasi papan.
- Ketebalan panah dapat disesuaikan.
- Label tidak menutupi bidak.
- Tampilkan evaluasi jika diperlukan.
- Panah hanya muncul untuk giliran pemain.
- Hilangkan panah ketika posisi tidak sinkron.
- Tampilkan hanya satu variasi utama secara default.
- Variasi 2–5 ply dapat dilihat melalui panel analisis terpisah.

Jangan menggambar seluruh variasi sekaligus karena panah akan saling bertumpuk.

Tambahkan loading indicator saat engine menganalisis posisi.

## 8. Training dan Evaluation Mode

Bangun fitur latihan yang memungkinkan pengguna mempelajari hasil analisis tanpa bantuan engine pada pertandingan kompetitif yang sedang berlangsung.

Fitur:

1. Opening practice.
2. Tactical puzzle.
3. Blunder detection.
4. Post-game analysis.
5. Compare player move vs engine move.
6. Explain why a move is good or bad.
7. Show alternative continuation.
8. Analyze mistakes from PGN.
9. Track user improvement.
10. Replay 2–5 ply variations.

Untuk pertandingan online, mode pengamatan boleh mencatat langkah yang tersedia secara sah dan melakukan analisis setelah pertandingan berakhir.

## 9. Automated Testing

Buat unit test, integration test, dan regression test.

Wajib menguji:

- Queen blocked by pawn.
- Bishop blocked by piece.
- Rook blocked by piece.
- Knight jumping over pieces.
- Pawn double move only from starting rank.
- Pawn diagonal capture.
- En passant.
- Castling through check.
- King moving into check.
- Pinned piece.
- Checkmate.
- Stalemate.
- Board orientation flipped.
- Missing opponent move.
- Two consecutive missed moves.
- Incorrect FEN.
- Stale engine result.
- Interrupted analysis.
- Accessibility returning incomplete notation.

Gunakan `python-chess` untuk memvalidasi legalitas test case.

Untuk setiap bug yang ditemukan, tambahkan regression test agar kesalahan yang sama tidak kembali muncul.

Jangan melaporkan hasil pengujian berhasil jika pengujian tersebut belum benar-benar dijalankan.

## 10. Android APK and GitHub Actions

Pertahankan konfigurasi build Android yang sebelumnya sudah berhasil.

Jangan mengganti seluruh workflow GitHub Actions jika tidak diperlukan.

Persyaratan:

- Satu APK Android.
- Stockfish berjalan lokal.
- Tidak membutuhkan Termux.
- Tidak membutuhkan Python eksternal.
- Tidak membutuhkan server cloud.
- Tidak membutuhkan input FEN untuk latihan dari posisi awal jika deteksi berhasil.
- Tidak membutuhkan konfigurasi tambahan di luar izin Android yang diperlukan.
- Mendukung perangkat Android ARM64.
- Menyertakan lisensi dan source code yang diwajibkan oleh dependensi.
- Menjaga privasi data layar dan Accessibility.

Jika build berhasil, pastikan APK benar-benar tersedia sebagai artifact.

## 11. Acceptance Criteria

Proyek hanya dianggap selesai jika:

1. Seluruh unit test aturan catur berhasil.
2. Ratu tidak pernah direkomendasikan melewati pion sendiri.
3. Engine tidak pernah mengirim langkah ilegal dari FEN terverifikasi.
4. Posisi papan tetap sinkron selama simulasi gerakan berturut-turut.
5. Analisis diperbarui saat posisi berubah.
6. Tidak ada panah lama ketika engine masih memproses posisi baru.
7. Prediksi variasi 2–5 ply valid.
8. Seluruh variasi terdiri dari langkah legal.
9. Overlay mengikuti orientasi papan.
10. Build Android berhasil menghasilkan APK.

Pisahkan hasil pengujian simulasi dari pengujian langsung pada perangkat Android.

## 12. Output yang Saya Inginkan

Kerjakan perubahan langsung pada source code yang sudah ada.

Berikan:

- Penjelasan akar masalah.
- Daftar file yang diperbaiki.
- Implementasi lengkap.
- Unit test dan regression test.
- Hasil pengujian yang benar-benar dijalankan.
- Perbandingan sebelum dan sesudah.
- Perubahan arsitektur backend.
- Dokumentasi teknis.
- Instruksi build APK.
- Daftar keterbatasan yang masih ada.

**PENTING:**

Jangan hanya menjelaskan konsep atau membuat pseudocode.

Jangan menghapus fitur yang sudah berjalan.

Jangan menambahkan model Machine Learning jika justru memperburuk akurasi atau performa.

Prioritaskan ketepatan posisi papan, legalitas gerakan, stabilitas engine, dan sinkronisasi sebelum menambahkan prediksi kompleks.

Implementasikan secara bertahap, verifikasi hasil setiap tahap, dan jangan mengklaim fitur selesai tanpa bukti pengujian.