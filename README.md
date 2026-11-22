# Chess Auto Scan Android (standalone APK project)

**Status:** Source code + automation to build **one installable APK**. No APK is included in this archive because this environment does not contain an Android SDK, NDK or Gradle, and cannot download them. A successful GitHub Actions job outputs `app-debug.apk`.

## What this version contains

- A full-screen Android screen capture using MediaProjection, with explicit user consent every session.
- A transparent, non-touchable overlay drawing BEST, MID, WORST arrows on top of the Chess.com Android application.
- Automatic detection of an 8×8 chessboard and changes of piece positions. Starts from the **standard initial position** so it can learn pieces for the current chess theme. No FEN input is needed as long as the session starts at the initial position.
- Local `python-chess` move validation and local Stockfish 17.1 analysis, inside the same app using Chaquopy. **No Termux, laptop, server, root, browser or internet** is required **after installation**.
- Screenshots stay in phone memory, and the app has no INTERNET permission.

**Limitations**: Screenshot detection was tested only with synthetic images, not on a real Chess.com app. Theme changes, animation, board scaling, castling, underpromotion, custom starting positions and Android overlays may reduce accuracy. Detection evaluates plausible legal transitions; it is **not a trained neural-network object detector**. The WORST arrow is the lowest evaluated candidate (among up to 4 lines), not necessarily the worst of all legal moves. Stockfish may consume significant battery.

## Make the APK with GitHub Actions (no Android Studio)

1. Create a new **private** GitHub repository.
2. Upload the **contents** of this ZIP to the repository root. Include the `.github` hidden folder. GitHub's web upload can upload files but may require uploading nested folders or using a Git client to preserve structure.
3. Open the repository > **Actions** > **Build One-APK Chess Auto Scan** > **Run workflow**.
4. Wait for the workflow status to be green. Open the run > **Artifacts** > `Chess-AutoScan-Android-APK`.
5. Download the artifact ZIP, extract it, and obtain **`app-debug.apk`**.
6. Share `app-debug.apk` with a friend (e.g. as a WhatsApp document). On their phone, they install it, grant **Display over other apps**, then **Screen capture** when starting a session.
7. Open Chess.com through the button in the app. Start from the normal opening position.

The native Stockfish engine is built within CI from the official tag `sf_17.1` using Android NDK `27.2.12479018`, renamed to `libstockfish.so`, packaged under `jniLibs/arm64-v8a`, and run from the application's native library directory. The APK currently targets **64-bit ARM Android 8+**. A new workflow run's debug signing key may differ from previous runs: uninstall a previous debug build before installing a new one if the installer reports a signing conflict.

If GitHub's workflow fails, open the failed step's logs. Typical causes include an unavailable upstream build dependency, Python wheel/Gradle version incompatibility, or changes in Stockfish build requirements. The APK is not certified to build successfully until a real CI run succeeds.

## Project layout

- `app/src/main/java/.../CaptureService.java`: screen capture, image downsampling, background Python calls
- `app/src/main/java/.../OverlayService.java` and `ArrowView.java`: overlay display and arrows
- `app/src/main/python/auto_vision.py`: board coordinate detection and legal move tracker
- `app/src/main/python/embedded_engine.py`: bridge between tracker and bundled UCI Stockfish binary
- `.github/workflows/build.yml`: reproducible Android NDK/Gradle build in the cloud
- `tests/test_synthetic.py`: synthetic rendering test, both orientations, `e2e4`, `e7e5`, new-game detection

## Tests completed

- `python -m py_compile` for the two embedded Python modules: successful.
- `python tests/test_synthetic.py`: successful for both board orientations, including move tracking and new-game detection.

**Not tested yet:** compiling a real APK, app launch, MediaProjection service and on-device visual detection in the Chess.com app, Stockfish execution through Android ProcessBuilder, battery/performance measurements. Computer vision accuracy on genuine Chess.com screenshots is **NOT MEASURED**. Do not treat the ZIP itself as a ready-to-install APK.

## Phase 3 device validation protocol

Use Play Bots and Analysis separately. Capture frames at the initial position, after one move, after two consecutive moves, after board rotation, during animation, and after returning to a stable position. For each frame record board localization error in pixels, occupied-square precision/recall, full piece reconstruction result, detected move, engine response latency, and whether any displayed move was illegal. Count a frame as a full-position success only when every piece, color, side to move, orientation, and FEN field match the known board. Synthetic tests must be reported separately from these device measurements.

Recommendations are disabled for `online` mode. Percentages remain disabled because the current opponent model is not calibrated. The collapsible PV panel shows engine continuation only and does not promise an opponent response.

## Third-party software

Stockfish by the Stockfish developers, licensed GPL-3.0. Build configuration downloads official source tag `sf_17.1` from https://github.com/official-stockfish/Stockfish and downloads the corresponding NNUE networks. The person distributing a built APK must comply with Stockfish's GPL license and provide corresponding source code and the license terms. Python components rely on Chaquopy, Pillow and python-chess and their respective licenses.
