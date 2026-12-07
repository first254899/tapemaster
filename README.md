# TapeMaster (Thai Transcribe)

Thai Transcribe is a native Windows 10/11 x64 app for offline Thai speech transcription.
It runs OpenThai 2.1 ASR Edge on the CPU and provides a Thai interface by default.

TapeMaster คือโปรแกรมถอดเสียงภาษาไทยจากไฟล์เสียงและวิดีโอบน Windows
ประมวลผลในเครื่องด้วย CPU แก้ข้อความที่ถอดได้ และส่งออกเป็น TXT, JSON, SRT หรือ VTT
หลังดาวน์โหลดโมเดลและตั้งค่า FFmpeg แล้ว สามารถถอดเสียงแบบออฟไลน์ได้

## Use the portable app

1. Extract the entire `ThaiTranscribe-windows-x64.zip` and open `ThaiTranscribe.exe`.
   Keep the `_internal` folder beside the executable.
2. In **โมเดล / Model**, choose **TDT** for accuracy, **CTC** for speed, or download
   both. Downloads are about 141 MB for TDT, 117 MB for CTC, and 259 MB for both.
   No Hugging Face account is required. A cancelled or interrupted download can resume
   when you select the same mode and folder again. If you already have the official
   ONNX model files, choose their folder in **Model** and save.
3. If FFmpeg is missing, the app opens **การตั้งค่า / Settings** when you start a job.
   Use the link there to download and extract the [FFmpeg Essentials ZIP](https://www.gyan.dev/ffmpeg/builds/).
   Select the extracted `bin` folder containing both `ffmpeg.exe` and `ffprobe.exe`.
   The app also detects both executables on PATH.
4. Add or drop one or more recordings. Supported extensions are MP4, MKV, MOV, AVI,
   WEBM, MP3, WAV, FLAC, M4A, AAC, and OGG. Inspect the selected file details, choose a
   mode, and start transcription. Multiple queued files are processed sequentially and
   exported to the folder and formats you select. Cancelling stops the batch and leaves
   the remaining files queued.
5. Select any transcript segment and edit it in the text area below the table. Search
   moves through matching segments, and **Copy all** copies the entire transcription.
   Export writes UTF-8 TXT, JSON, SRT, or VTT. Enable **Keep converted WAV** in Settings
   to also save 16 kHz mono PCM; choose the output folder when starting a job. Finished
   exports use the original media stem. Existing filenames receive a numbered suffix.

JSON, SRT and VTT use the start and end sample offsets of each processed audio segment.
These are segment-level estimates. Editing the text preserves its segment's timing.
The model usually produces Thai text without punctuation and does not identify speakers.

Preferences are stored using QSettings. Model files default to
`%LOCALAPPDATA%\ThaiTranscribe\models\onnx`. **Open log folder** in Settings opens the
rotating diagnostics under `%LOCALAPPDATA%\ThaiTranscribe\logs`. Model downloads use
Hugging Face. Audio decoding, inference, and exports run locally.

## Development

Install [uv](https://docs.astral.sh/uv/) and make `ffmpeg` and `ffprobe` available on PATH.
From this directory on Windows x64:

```powershell
uv python install 3.12
uv sync --locked
uv run --locked python -m thai_transcribe
uv run --locked pytest
uv run --locked ruff check src tests scripts
```

Installing dependencies for the first time requires network access. The checked-in
`uv.lock` pins dependencies for reproducible builds. Unit tests mock ASR and use real
FFmpeg for the media tests.
The GUI tests use Qt's offscreen platform. To exercise both real decoders, download
both heads and set these environment variables for the integration test:

```powershell
$env:THAI_TRANSCRIBE_TEST_MODEL = 'C:\path\to\model'
$env:THAI_TRANSCRIBE_TEST_AUDIO = 'C:\path\to\clear Thai speech.wav'
uv run --locked pytest -s tests/test_real_model.py
```

The integration test prints local load and inference times. The app reports measured
processing speed during inference and records real timing data in its log.

## Windows build

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build.ps1
```

The script resolves dependencies if a lock is missing, syncs the pinned Python 3.12
environment, builds a console-free PyInstaller one-directory app, collects dependency
notices, runs the frozen startup check, and creates `dist\ThaiTranscribe-windows-x64.zip`.
The startup check exercises Qt Widgets, the ONNX CPU provider, SentencePiece, SoundFile,
and the Hub imports. The ZIP requires no installed Python, uv, or development tools.
The in-app FFmpeg setup is available when the two media tools are absent.

## OpenThai model

The CPU integration follows the
[official ONNX runtime](https://huggingface.co/iapp/OpenThai2.1-ASR-Edge-20261205/blob/main/onnx/edge_onnx.py).
The model manager uses a pinned repository revision and verifies SHA-256 hashes for the
graphs, tokenizer and frontend data. It validates the model metadata against the release
contract. No weights are packaged. Model and dependencies have separate terms. See the
[OpenThai Community License 1.0](https://huggingface.co/iapp/OpenThai2.1-ASR-Edge-20261205/blob/main/LICENSE)
and [third-party notices](THIRD_PARTY_NOTICES.md).

## License

TapeMaster's source code is available under the [MIT License](LICENSE). The model is
downloaded separately under the OpenThai Community License 1.0. The Windows
package includes its dependency notices and license files.
