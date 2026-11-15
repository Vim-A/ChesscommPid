# Chess Auto Scan v0.6: screen legality guard

Perbaikan pada mode latihan / simulasi:

- Aturan gerak **semua bidak** tetap ditangani oleh `python-chess` (`board.legal_moves`), termasuk giliran, jalan bidak, benteng, en passant, promosi dan skak.
- Sebelum menampilkan panah Stockfish, program kembali memeriksa kesesuaian **okupansi** 64 petak pada tangkapan layar terhadap posisi internal.
- Ratu, benteng dan gajah ditolak bila deteksi layar masih menunjukkan bidak penghalang di lintasannya.
- Calon langkah hasil pelacakan dibatalkan bila keadaan papan setelah langkah bertentangan dengan okupansi layar.
- Bila hasil klasifikasi tidak cocok, aplikasi menampilkan `visual_position_mismatch` atau `candidate_occupancy_mismatch` **tanpa panah**. Hal ini lebih aman daripada memberikan langkah yang salah.

Ini masih pemeriksaan berbasis heuristik warna/siluet, bukan klasifikasi tiap jenis bidak. Tidak ada jaminan pembacaan akurat untuk semua tema Chess.com, animasi, atau perubahan ukuran papan.

## Upload PATCH
Ekstrak `Chess_AutoScan_v06_LegalMove_PATCH.zip` ke akar repo (folder yang memuat `app`, `tests`). Jangan menimpa `.github/workflows/build.yml` yang sudah bisa build.

```
git add .
git commit -m "Validate legal moves against visible board v0.6"
git pull --rebase origin main
git push origin main
```

Mode ini terutama untuk **Play Bots**, **Analysis**, atau analisis setelah permainan.
