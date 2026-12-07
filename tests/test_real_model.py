import os
import tempfile
import unittest
from pathlib import Path
from threading import Event
from time import perf_counter

from thai_transcribe.core import audio_processor, model_manager, segmentation
from thai_transcribe.core.asr_engine import EdgeEngine

MODEL_DIR = os.environ.get("THAI_TRANSCRIBE_TEST_MODEL")
MEDIA = os.environ.get("THAI_TRANSCRIBE_TEST_AUDIO")


@unittest.skipUnless(MODEL_DIR and MEDIA, "Set the model directory and a Thai speech sample")
class RealModelTests(unittest.TestCase):
    def test_both_modes_with_thai_speech(self):
        cancel = Event()
        ffmpeg, ffprobe = audio_processor.tools()
        info = audio_processor.probe(Path(MEDIA), ffprobe, cancel)
        with tempfile.TemporaryDirectory() as temporary:
            wav = Path(temporary) / "audio.wav"
            audio_processor.convert(info, wav, ffmpeg, cancel, lambda _: None)
            with segmentation.open_audio(wav) as reader:
                _, samples = next(segmentation.chunks(reader, 30))
        for mode in ("tdt", "ctc"):
            with self.subTest(mode=mode):
                folder = model_manager.verify(Path(MODEL_DIR), mode, cancel, lambda _: None)
                start = perf_counter()
                model = EdgeEngine(folder, mode, 4, cancel)
                loaded = perf_counter()
                text = model.transcribe(samples, cancel)
                self.assertRegex(text, "[ก-๛]")
                print(f"{mode}: audio {len(samples) / 16000:.2f} s, "
                      f"load {loaded-start:.3f} s, inference {perf_counter()-loaded:.3f} s")
                del model
