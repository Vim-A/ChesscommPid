# Chess Auto Scan v0.4 - perbaikan tracking real-time untuk latihan bot

Prototipe, belum diuji langsung pada HP. Tidak menjamin pembacaan sempurna pada semua tema bidak.

## Apa yang diperbaiki dari v0.3
- Pemindaian setiap ~900 ms, bukan ~2200 ms.
- Membandingkan tampilan petak sebelum dan sesudah langkah, selain model occupancy lama.
- Memastikan perubahan muncul pada dua scan berturut-turut sebelum mengubah posisi FEN.
- Mencoba pemulihan dua langkah jika pemain dan bot bergerak dalam satu interval pemindaian.
- Mematikan panah lama segera saat memeriksa posisi baru.
- Hanya menganalisis giliran pemain (warna bidak di bagian bawah papan).
- `out_of_sync_restart_at_opening`: gambar papan tidak cocok dengan FEN. Mulai ulang sesi pada posisi awal, bukan memakai panah yang salah.
- Panah dan teks lebih kecil sehingga menghalangi lebih sedikit bagian papan.
- Masih memerlukan izin overlay dan tangkap layar Android per sesi.

## Cara build / update GitHub
1. Ekstrak ZIP ini.
2. Upload isi folder (termasuk `.github`, `app`, `tests`) ke ROOT repository GitHub milikmu. Timpa file lama (bukan folder bertingkat).
3. Buka Actions -> Build One-APK Chess Auto Scan, cek push run berhasil, atau Run workflow.
4. Download Artifacts `Chess-AutoScan-Android-APK-v04`, ekstrak, instal `app-debug.apk`.
5. Saat muncul konflik tanda tangan debug, uninstall APK lama sebelum install yang baru. Setelah uninstall, izin overlay perlu diaktifkan ulang.
6. Mulai scan dari papan *awal* permainan bot dengan tema papan tetap. Pilih 'Entire screen' saat izin rekam layar.

## Status indikator
- `board_not_found`: papan belum ditemukan.
- `need_start_position`: detektor perlu papan awal lengkap.
- `tracking_started`: posisi awal sudah dipelajari.
- `checking_position`: sedang menganalisis frame baru, panah lama disembunyikan.
- `waiting_opponent_move`: menunggu bot, belum ada rekomendasi untuk pemain.
- `confirming_move`: perubahan satu langkah terdeteksi, menunggu frame stabil.
- `confirming_two_moves`: mencoba mengikuti dua langkah yang terlewat.
- `ready_N`: posisi cocok, giliran pemain, rekomendasi ada (N nomor langkah).
- `out_of_sync_restart_at_opening`: sinkronisasi gagal; perlu sesi baru dari posisi awal.

### Catatan akurasi
Deteksi perubahan bidak masih menggunakan metode heuristik gambar, bukan klasifikator bidak terlatih. Efek animasi, tema dekoratif dan screenshot yang melewatkan >2 langkah masih bisa menyebabkan gagal sinkronisasi. Jika gagal, rekomendasi tidak muncul daripada menampilkan langkah ilegal. Mode ini ditujukan untuk latihan melawan bot dan analisis, bukan kompetisi melawan pemain lain.
