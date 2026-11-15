# Aturan gerak yang dipakai engine

Program memakai library `python-chess` dan `board.legal_moves` untuk mengecek semua langkah yang sah. Ia bukan mempelajari aturan dari gambar panah.

| Bidak | Gerak | Batasan |
|---|---|---|
| Pion | Maju 1; boleh maju 2 dari posisi awal jika jalur kosong | Memakan diagonal maju satu petak; en passant dan promosi mengikuti aturan resmi |
| Kuda | Berbentuk L (2 petak di satu arah lalu 1 ke samping) | Boleh melompati bidak lain |
| Gajah | Diagonal sejauh mungkin | Tidak boleh melewati bidak lain |
| Benteng | Horizontal atau vertikal sejauh mungkin | Tidak boleh melewati bidak lain |
| Ratu | Gabungan gajah dan benteng | Tidak boleh melewati bidak lain |
| Raja | Satu petak ke segala arah | Tidak boleh ke petak yang diserang; rokade dalam kondisi sah |

Semua bidak tidak bisa bergerak ke petak yang ditempati bidak sendiri, dan tidak boleh meninggalkan raja sendiri dalam keadaan skak.

## Kenapa ratu pernah salah?

Di v0.5, hasil Stockfish sudah legal **menurut posisi internal (FEN)**. Jika pembaca gambar salah mengira pion di depan ratu sudah pindah, Stockfish bisa menyarankan gerakan yang tidak legal **menurut papan asli**. Versi v0.6 mengecek okupansi petak pada tangkapan layar sebelum menggambar panah; ketika tidak yakin, ia tidak memberikan rekomendasi.

Keterbatasan: fitur ini memvalidasi ada/tidaknya bidak secara heuristik, **belum bisa mengenali tipe setiap bidak dari screenshot secara independen**. Pengujian pada tema bidak dan resolusi HP yang berbeda tetap diperlukan.
