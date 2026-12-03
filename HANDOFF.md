# Chess Auto Scan — Handoff untuk Antigravity

Dokumen ini adalah konteks kerja utama untuk melanjutkan proyek. Baca seluruh file ini sebelum mengubah kode. Lakukan patch kecil dan terarah; jangan mendesain ulang aplikasi.

## Kondisi repository

- Branch: `main`
- Commit saat handoff: `8500ecf` (`v2`)
- `origin/main` berada pada commit yang sama.
- Worktree bersih ketika dokumen ini dibuat.
- Proyek Android berada di root repository ini.
- APK dibuat melalui GitHub Actions karena lingkungan lokal sebelumnya tidak mempunyai Android SDK/NDK lengkap.

## Tujuan aplikasi dan aturan yang tidak boleh dilanggar

Chess Auto Scan membaca papan Chess.com dari MediaProjection/screen capture, mendeteksi posisi, lalu melacak langkah legal.

- Mode `ONLINE` hanya untuk pelacakan langkah dan analisis setelah permainan selesai.
- Mode `ONLINE` **tidak boleh** menjalankan Stockfish secara langsung atau menampilkan panah BEST/MID/WORST selama permainan.
- Karena itu, tidak munculnya panah rekomendasi pada ONLINE adalah perilaku yang disengaja, bukan bug.
- Indikator yang harus tetap tampil di ONLINE adalah status tracking pada overlay, misalnya `tracking_online`, `confirming_move`, atau alasan recovery.
- Jangan menerima langkah tanpa bukti visual stabil dan pencocokan langkah legal yang unik.
- Jangan membuat langkah palsu ketika ada animasi, frame hilang, screenshot preview, volume panel, atau overlay Android lain.
- Pertahankan `lastVerifiedFEN` ketika pengamatan baru belum dapat dipercaya.

## Keluhan perangkat terbaru

Pada perangkat nyata status sering berubah menjadi:

```text
position_mismatch_invalid_board
```

Setelah itu tracking/status yang diharapkan tidak pulih dengan baik. Pengguna juga mengatakan “indikator tidak muncul”. Bedakan dua hal berikut ketika mendiagnosis:

1. Jika yang dimaksud panah rekomendasi: panah memang sengaja dinonaktifkan di ONLINE.
2. Jika yang dimaksud label/status overlay: itu bug. Periksa `scanStatus`, pemanggilan `OverlayService.refresh()`, dan lifecycle overlay/capture service.

## Akar masalah paling mungkin yang sudah teridentifikasi

Periksa `app/src/main/python/auto_vision.py`, terutama:

- `_piece_map_is_legal_placement`, sekitar baris 1002.
- Early-return `position_mismatch_invalid_board`, sekitar baris 1196–1203.

Saat ini `_piece_map_is_legal_placement` mengembalikan `False` jika satu saja elemen `piece_map` bernilai `None`:

```python
if piece_map is None or any(value is None for value in piece_map):
    return False
```

Kemudian `observe()` dapat langsung menganggap hasil tersebut sebagai papan ilegal jika full-board mismatch score lebih dari 12. Ini mencampur dua keadaan berbeda:

- **Incomplete/unknown observation**: classifier belum yakin terhadap satu atau beberapa kotak akibat highlight, animasi, tema buah, atau overlay sementara.
- **Verified illegal placement**: seluruh 64 kotak terbaca stabil dan susunannya benar-benar tidak mungkin menurut aturan catur.

Akibatnya, satu frame yang tidak lengkap dapat menghasilkan false `position_mismatch_invalid_board`. Early-return itu juga terjadi sebelum pipeline legal-move/occupancy recovery memperoleh kesempatan memulihkan posisi.

## Patch berikutnya yang disarankan

Terapkan perubahan minimal berikut, lalu buktikan dengan regression test:

1. Bedakan hasil pemeriksaan piece map menjadi `unknown/incomplete`, `legal`, dan `illegal` (tri-state atau representasi setara).
2. Jangan pernah menyebut piece map incomplete sebagai `invalid_board`.
3. Jangan hard-fail hanya dari satu hasil classifier semantik. Tunggu frame identik/stabil yang cukup dan abaikan frame lama/out-of-order.
4. Biarkan legal-move matching berbasis perubahan/occupancy mencoba memulihkan langkah ketika classifier tipe buah tidak yakin.
5. Hanya konfirmasi langkah jika kandidat legal unik dan cocok dengan bukti visual.
6. Jika tetap ambigu, masuk `RECOVERING` dengan alasan spesifik dan pertahankan `lastVerifiedFEN`; jangan reset ke posisi awal dan jangan memaksa `TRACKING`.
7. Status sementara sebaiknya memakai status recovery/verifying yang membuat Java terus meminta stable frame, bukan berhenti diam.

Jangan sekadar menghapus seluruh validasi papan. Validasi legal dan perlindungan terhadap fake move harus tetap ada.

## Pipeline yang perlu diaudit

### Python tracker

File utama: `app/src/main/python/auto_vision.py`

- `BoardTracker.observe()` menerima frame dan timestamp.
- `_update_stability()` mengelola frame stabil/identik.
- `_piece_map_is_legal_placement()` memvalidasi hasil klasifikasi seluruh papan.
- `_verify_after_obstruction()` memulihkan tracking setelah UI obstruction.
- `_find_full_board_recovery()` dan `_confirm_full_board_recovery()` mencari urutan langkah legal.
- State penting: `TRACKING`, `CONFIRMING_MOVE`, `RECOVERING`, `UI_OBSCURED`, `VERIFYING_POSITION`, dan `WAITING_NEW_GAME`.
- Jangan mereset `pending`, `last_confirmed_move`, atau stable counter kecuali ada alasan state yang benar.

### Python/Android bridge

File utama: `app/src/main/python/embedded_engine.py`

- `_tracking_diagnostics()` sudah mengeluarkan state, FEN, pending move, confirmed move, session, obstruction, frame count, dan alasan kegagalan.
- `observe()` mengembalikan `moves: []` dan tidak menjalankan engine saat mode `online`.
- Status menjadi `tracking_online` hanya jika snapshot trusted dan visual screen sesuai dengan internal board.
- Frame out-of-order harus ditolak tanpa mengubah posisi terverifikasi.

### Capture service

File utama: `app/src/main/java/com/pel/chessoverlay/CaptureService.java`

- MediaProjection mengirim JPEG dan timestamp ke `embedded_engine.observe()`.
- Diagnostic JSON dicatat dengan tag Logcat `ChessAutoScan`.
- `needsStableFrame` harus tetap `true` untuk status confirming/verifying/obscured/recovery yang membutuhkan frame lanjutan.
- Hasil backend disimpan ke SharedPreferences sebagai `scanStatus` lalu `OverlayService.refresh()` dipanggil.
- ONLINE selalu menghapus `best`, `mid`, `worst`, dan `pvText`; jangan membalik perilaku ini.

### Overlay

File utama:

- `app/src/main/java/com/pel/chessoverlay/OverlayService.java`
- `app/src/main/java/com/pel/chessoverlay/ArrowView.java`

Jika label status benar-benar hilang, telusuri `scanStatus`, lifecycle `OverlayService`, dan setiap pemanggilan yang menyembunyikan overlay saat capture. Jangan menyimpulkan bahwa panah kosong adalah bug pada ONLINE.

## Diagnostik yang sudah tersedia

Logcat tag `ChessAutoScan` memuat antara lain:

- `gameMode`
- `captureServiceActive`
- `mediaProjectionActive`
- `latestFrameTimestamp`
- `stableFrameCount`
- `lastVerifiedFEN`
- `pendingMove`
- `lastConfirmedMove`
- `sessionId`
- `trackingState`
- `confirmationFailureReason`
- `timeInCurrentStateMs`
- visibility/obstruction data
- processed/skipped frame counts
- state transition dan alasannya

Untuk investigasi perangkat, ambil Logcat tepat sebelum, ketika, dan sesudah status gagal. Jangan memakai countdown Auto-abort milik Chess.com sebagai indikator error aplikasi.

## Regression fixture penting

Posisi setelah:

```text
1. e3 d5 2. d4
```

harus tetap dapat dikonfirmasi. FEN yang diharapkan:

```text
rnbqkbnr/ppp1pppp/8/3p4/3P4/4P3/PPP2PPP/RNBQKBNR b KQkq - 0 2
```

Tambahkan/pertahankan tes untuk:

- starting position initialization dua frame stabil;
- `1.e3 d5 2.d4`;
- piece map dengan satu atau beberapa kotak `None` tidak menjadi `invalid_board`;
- full piece map salah pada satu frame tidak langsung menjadi hard failure;
- repeated identical frames;
- slow piece animation;
- dropped dan out-of-order frames;
- screenshot preview/temporary overlay;
- recovery setelah obstruction hilang;
- white-bottom dan black-bottom;
- CaptureService/MediaProjection interruption;
- `CONFIRMING_MOVE` timeout;
- ONLINE tidak pernah menjalankan live Stockfish/recommendation.

## Menjalankan pengujian

Dependensi test tercatat di `requirements-test.txt`. Dari root repository:

```powershell
python -m pip install -r requirements-test.txt
python -m py_compile app/src/main/python/auto_vision.py app/src/main/python/embedded_engine.py app/src/main/python/move_prediction.py
python tests/test_synthetic.py
python tests/test_embedded_engine.py
python tests/test_endgame_states.py
python tests/test_move_prediction.py
git diff --check
```

GitHub Actions menjalankan rangkaian yang sama sebelum membangun Stockfish ARM64 dan APK debug. Workflow: `.github/workflows/build.yml`.

Artifact hasil build bernama:

```text
Chess-AutoScan-Android-APK
```

dan berisi `app-debug.apk` serta checksum SHA-256. APK saat ini menargetkan ARM64 dan Android 8+.

## Kriteria selesai

Pekerjaan belum dianggap selesai hanya karena unit test lulus. Syaratnya:

- false `position_mismatch_invalid_board` tidak terjadi pada frame incomplete/temporer;
- tracking dapat pulih tanpa membuat fake move;
- status overlay tetap memberi alasan yang jelas;
- `1.e3 d5 2.d4` dan seluruh regression test lulus;
- GitHub Actions menghasilkan APK;
- APK diuji pada perangkat fisik dengan screenshot preview/overlay dan kedua orientasi papan;
- laporan akhir menyebut root cause, file yang diubah, hasil test, build APK, hasil perangkat, serta keterbatasan yang tersisa.

## Batasan yang harus dilaporkan dengan jujur

- Synthetic/unit test tidak membuktikan akurasi pada Chess.com perangkat nyata.
- Tema buah, highlight, animasi, scaling, promosi, dan overlay Android masih dapat mengurangi confidence classifier.
- Jangan menyatakan APK atau physical-device test berhasil tanpa benar-benar menjalankannya.
- Jangan commit file build, APK, cache Python, credential, token, atau data pengguna.
