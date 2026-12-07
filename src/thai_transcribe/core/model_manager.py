import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from threading import Event

from .types import AppError, Mode, Progress, check_cancel

REPO = "iapp/OpenThai2.1-ASR-Edge-20261205"
REVISION = "c4124d6ff6e0df7b82b0199b3098726691b710f6"
MODEL_URL = f"https://huggingface.co/{REPO}"
LICENSE_URL = f"{MODEL_URL}/blob/{REVISION}/LICENSE"
GRAPHS = {"tdt": ("encoder.onnx", "decoder_joint.onnx"), "ctc": ("ctc.onnx",)}
COMMON = ("frontend.npz", "tokenizer.model", "meta.json")
SHA256 = {
    "encoder.onnx": "8a0ea0e3d1b840b69cbc2feeabbf00e11a7c15ca9acc5928b88788cdaa7917e1",
    "decoder_joint.onnx": "e6639872668e2707c9af28f59abca759940e5b5d308972df3fa077d25456c9e2",
    "ctc.onnx": "3b61b8990762649bc0a1fe91645f5d28238d7ca7f71d2eb9a823bd02c19b91e3",
    "frontend.npz": "905b756e42cb3209653588a3f2a35e0f54e7382dfc37c81154526c905742020a",
    "tokenizer.model": "c822212df292d1f21ed12733a45e5c6dc646e9cb566026f88f47ec7827b6f3a6",
}
META = {
    "source": "OpenThai2.1-ASR-Edge-20261205.nemo",
    "parameters": 33139847,
    "vocab_size": 2048,
    "blank_id": 2048,
    "durations": [0, 1, 2, 3, 4],
    "max_symbols": 10,
    "pred_hidden": 640,
    "pred_layers": 1,
    "enc_hidden": 256,
    "subsampling": 8,
    "sample_rate": 16000,
    "n_fft": 512,
    "hop": 160,
    "win": 400,
    "preemph": 0.97,
    "mag_power": 2.0,
    "log_guard": 5.960464477539063e-08,
    "normalize": "per_feature",
    "n_mels": 80,
}


def model_folder(root: Path) -> Path:
    if root.name == "onnx" or (root / "meta.json").is_file():
        return root
    return root / "onnx"


def files(mode: Mode) -> tuple[str, ...]:
    return (*COMMON, *GRAPHS[mode])


def present(root: Path, mode: Mode) -> bool:
    folder = model_folder(root)
    try:
        return all((folder / name).stat().st_size > 0 for name in files(mode))
    except OSError:
        return False


def valid(path: Path, name: str, cancel: Event) -> bool:
    try:
        if not path.is_file():
            return False
        if name == "meta.json":
            return path.stat().st_size < 4096 and json.loads(path.read_bytes()) == META
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while block := stream.read(1024 * 1024):
                check_cancel(cancel)
                digest.update(block)
        return digest.hexdigest() == SHA256[name]
    except (OSError, ValueError):
        return False


def verify(root: Path, mode: Mode, cancel: Event,
           progress: Callable[[Progress], None]) -> Path:
    folder = model_folder(root)
    names = files(mode)
    progress(Progress("verifying", 0, len(names)))
    for index, name in enumerate(names, start=1):
        check_cancel(cancel)
        if not valid(folder / name, name, cancel):
            raise AppError("model_invalid", name)
        progress(Progress("verifying", index, len(names)))
    return folder


def download(root: Path, modes: tuple[Mode, ...], cancel: Event,
             progress: Callable[[Progress], None]) -> None:
    import httpx
    from filelock import FileLock, Timeout
    from huggingface_hub import get_hf_file_metadata, hf_hub_url

    folder = model_folder(root)
    folder.mkdir(parents=True, exist_ok=True)
    lock = FileLock(str(folder / ".thai-transcribe.lock"))
    try:
        with lock.acquire(timeout=0), httpx.Client(
            follow_redirects=True, timeout=10, headers={"Accept-Encoding": "identity"}
        ) as client:
            progress(Progress("checking_download"))
            names = dict.fromkeys(name for mode in modes for name in files(mode))
            pending = []
            for name in names:
                check_cancel(cancel)
                if not valid(folder / name, name, cancel):
                    url = hf_hub_url(REPO, name, subfolder="onnx", revision=REVISION,
                                     endpoint="https://huggingface.co")
                    try:
                        size = get_hf_file_metadata(url, token=False, timeout=10).size
                    except Exception as exc:
                        raise AppError("download_failed") from exc
                    pending.append((name, url, size))
            total = sum(size for _, _, size in pending) if all(
                size is not None for _, _, size in pending) else None
            done = 0
            for name, url, size in pending:
                done += _download_file(client, folder, name, url, size, cancel,
                                       lambda count: progress(
                                           Progress("downloading", done + count, total)))
            check_cancel(cancel)
            progress(Progress("downloading", done, total))
    except Timeout as exc:
        raise AppError("model_busy") from exc
    except AppError:
        raise
    except (httpx.HTTPError, RuntimeError) as exc:
        raise AppError("download_failed") from exc


def _download_file(client, folder, name, url, size, cancel, report) -> int:
    destination = folder / name
    part = folder / f"{name}.{REVISION[:8]}.part"
    count = part.stat().st_size if part.exists() else 0
    if size is not None and count > size:
        part.unlink()
        count = 0
    if count and valid(part, name, cancel):
        check_cancel(cancel)
        part.replace(destination)
        report(count)
        return count
    if size is not None and count == size:
        part.unlink(missing_ok=True)
        count = 0
    if size is not None and shutil.disk_usage(folder).free < size - count:
        raise AppError("disk_space")
    report(count)
    headers = {"Range": f"bytes={count}-"} if count else {}
    with client.stream("GET", url, headers=headers) as response:
        response.raise_for_status()
        if response.status_code == 200:
            count = 0
        elif response.status_code != 206 or not response.headers.get(
            "Content-Range", "").startswith(f"bytes {count}-"
        ):
            raise AppError("download_failed", "Invalid HTTP range response")
        with part.open("ab" if count else "wb") as out:
            for block in response.iter_bytes(128 * 1024):
                check_cancel(cancel)
                out.write(block)
                count += len(block)
                report(count)
    check_cancel(cancel)
    if size is not None and count != size:
        raise AppError("download_failed", f"Incomplete transfer: {name}")
    if not valid(part, name, cancel):
        part.unlink()
        raise AppError("download_failed", f"Integrity check failed: {name}")
    part.replace(destination)
    return count
