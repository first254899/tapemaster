from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

root = Path(SPECPATH).resolve().parent
src = root / "src"
resources = src / "thai_transcribe" / "resources"
analysis = Analysis(
    [str(src / "thai_transcribe" / "__main__.py")],
    pathex=[str(src)],
    binaries=collect_dynamic_libs("onnxruntime") + collect_dynamic_libs("_soundfile_data"),
    datas=[
        (str(resources / "thai-transcribe.ico"), "thai_transcribe/resources"),
        *collect_data_files("certifi"),
        *copy_metadata("huggingface-hub", recursive=True),
    ],
    hiddenimports=["huggingface_hub.file_download", "huggingface_hub.utils", "shiboken6"],
    excludes=["torch", "tensorflow", "nemo", "librosa", "IPython", "pytest", "tkinter"],
    noarchive=False,
)
python_code = PYZ(analysis.pure)
application = EXE(
    python_code,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="ThaiTranscribe",
    console=False,
    upx=False,
    icon=str(resources / "thai-transcribe.ico"),
)
distribution = COLLECT(
    application,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="ThaiTranscribe",
)
