import hashlib
import json
import math
import shutil
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from threading import Event
from unittest.mock import patch

import numpy as np

from thai_transcribe.core import audio_processor, exporter, model_manager, segmentation
from thai_transcribe.core.asr_engine import EdgeEngine
from thai_transcribe.core.job_queue import JobQueue
from thai_transcribe.core.pipeline import Pipeline
from thai_transcribe.core.types import AppError, Cancelled, Segment

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def make_wave(path: Path, seconds: float = 1.0) -> None:
    with wave.open(str(path), "wb") as stream:
        stream.setparams((2, 2, 8000, 0, "NONE", "not compressed"))
        stream.writeframes(b"".join(
            struct.pack("<hh", value, value)
            for i in range(round(8000 * seconds))
            for value in [int(1200 * math.sin(2 * math.pi * 440 * i / 8000))]
        ))


class MediaTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cancel = Event()

    @unittest.skipUnless(FFMPEG and FFPROBE, "FFmpeg and FFprobe are required")
    def test_convert_unicode_filename_and_probe(self):
        path = self.root / "สนทนา test.wav"
        make_wave(path)
        info = audio_processor.probe(path, FFPROBE, self.cancel)
        self.assertEqual((info.seconds, info.codec, info.rate, info.channels),
                         (1.0, "pcm_s16le", 8000, 2))
        result = self.root / "เสียง ใหม่.wav"
        updates = []
        audio_processor.convert(info, result, FFMPEG, self.cancel, updates.append)
        with wave.open(str(result), "rb") as audio:
            self.assertEqual((audio.getframerate(), audio.getnchannels(), audio.getsampwidth()),
                             (16000, 1, 2))
            self.assertEqual(audio.getnframes(), 16000)
        self.assertEqual(updates[-1].done, 1.0)

    @unittest.skipUnless(FFPROBE, "FFprobe is required")
    def test_corrupted_file_and_unsupported_extension(self):
        invalid = self.root / "เสีย.wav"
        invalid.write_bytes(b"Invalid WAV")
        with self.assertRaisesRegex(AppError, "invalid_media"):
            audio_processor.probe(invalid, FFPROBE, self.cancel)
        with self.assertRaisesRegex(AppError, "unsupported"):
            audio_processor.probe(self.root / "test.exe", FFPROBE, self.cancel)

    @unittest.skipUnless(FFMPEG and FFPROBE, "FFmpeg and FFprobe are required")
    def test_media_without_audio(self):
        import subprocess

        video = self.root / "ภาพ.mov"
        subprocess.run([FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=size=32x32:rate=1:duration=1", "-an", "-c:v", "mpeg4",
                        str(video)], check=True, capture_output=True)
        with self.assertRaisesRegex(AppError, "no_audio"):
            audio_processor.probe(video, FFPROBE, self.cancel)

    @unittest.skipUnless(FFMPEG and FFPROBE, "FFmpeg and FFprobe are required")
    def test_mocked_pipeline_persists_outputs_and_reuses_model(self):
        path = self.root / "บันทึก.wav"
        make_wave(path, 6)
        model = self.root / "onnx"
        model.mkdir()
        for name in model_manager.files("tdt"):
            (model / name).touch()
        queue = Pipeline()
        segments = []
        expected_text = "สวัสดี"
        with (patch("thai_transcribe.core.pipeline.model_manager.verify", return_value=model),
              patch("thai_transcribe.core.pipeline.EdgeEngine") as engine):
            engine.return_value.transcribe.return_value = expected_text
            outputs = queue.run(path, model, "tdt", 2, 5, "", self.root, ("txt", "srt"),
                                True, self.cancel, lambda _: None, lambda _: None, segments.append)
            self.assertEqual(len(outputs), 3)
            self.assertIn(expected_text, outputs[0].read_text(encoding="utf-8"))
            self.assertEqual(segments[0].start, 0)
            self.assertEqual(segments[-1].end, 6)
            self.assertEqual(segments[0].end, segments[1].start)
            self.assertNotEqual(outputs[-1], path)

            def stop_after_first(segment: Segment) -> None:
                self.cancel.set()

            with self.assertRaises(Cancelled):
                queue.run(path, model, "tdt", 2, 5, "", None, (), False, self.cancel,
                          lambda _: None, lambda _: None, stop_after_first)
            engine.assert_called_once()
            self.assertEqual(engine.return_value.transcribe.call_count, 3)

    def test_pause_and_bounded_coverage(self):
        samples = np.full(16000 * 5, 0.1, dtype=np.float32)
        samples[16000 * 4:16000 * 4 + 8000] = 0
        self.assertTrue(4 * 16000 < segmentation.pause_cut(samples) < 4.5 * 16000)
        audio = self.root / "fixture.wav"
        with wave.open(str(audio), "wb") as writer:
            writer.setparams((1, 2, 16000, 0, "NONE", ""))
            writer.writeframes((np.tile(samples, 3) * 32767).astype("<i2").tobytes())
        with segmentation.open_audio(audio) as reader:
            ranges = [(start, len(chunk)) for start, chunk in segmentation.chunks(reader, 5)]
        self.assertEqual(sum(size for _, size in ranges), 3 * len(samples))
        self.assertTrue(all(0 < size <= 80000 for _, size in ranges))
        self.assertEqual([start + size for start, size in ranges[:-1]],
                         [start for start, _ in ranges[1:]])


class ExportModelAndQueueTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cancel = Event()

    def test_exports_collision_and_segment_estimates(self):
        segments = [Segment(0.13, 2.27, "สวัสดี <โลก>"), Segment(2.27, 4, "")]
        text = segments[0].text
        outputs = {}
        for kind in exporter.FORMATS:
            target = self.root / f"งาน.{kind}"
            target.write_bytes(b"previous output")
            out = exporter.transcript(target, kind, segments, text, self.cancel)
            self.assertEqual(target.read_bytes(), b"previous output")
            self.assertNotEqual(target, out)
            outputs[kind] = out.read_text(encoding="utf-8")
        self.assertEqual(outputs["txt"], text + "\n")
        data = json.loads(outputs["json"])
        self.assertEqual(data["segments"][0], {"start": 0.13, "end": 2.27, "text": text})
        self.assertEqual(data["timestamp_type"], "segment_estimate")
        self.assertIn("00:00:00,130 --> 00:00:02,270", outputs["srt"])
        self.assertIn("00:00:00.130 --> 00:00:02.270", outputs["vtt"])
        self.assertIn("&lt;โลก&gt;", outputs["vtt"])
        self.cancel.set()
        with self.assertRaises(Cancelled):
            exporter.transcript(self.root / "cancel.txt", "txt", segments, text, self.cancel)
        self.assertFalse((self.root / "cancel.txt").exists())
        self.assertFalse(list(self.root.glob(".thai-transcribe-*")))

    def test_model_presence_verified_per_mode(self):
        directory = self.root / "onnx"
        directory.mkdir()
        self.assertFalse(model_manager.present(self.root, "tdt"))
        content = b"verified bytes"
        hashes = {}
        for name in model_manager.files("tdt"):
            path = directory / name
            if name == "meta.json":
                path.write_text(json.dumps(model_manager.META), encoding="utf-8")
            else:
                path.write_bytes(content)
                hashes[name] = hashlib.sha256(content).hexdigest()
        with patch.object(model_manager, "SHA256", hashes):
            self.assertTrue(model_manager.present(self.root, "tdt"))
            self.assertFalse(model_manager.present(self.root, "ctc"))
            self.assertEqual(model_manager.verify(self.root, "tdt", self.cancel, lambda _: None), directory)
            (directory / "encoder.onnx").write_bytes(b"damaged")
            with self.assertRaisesRegex(AppError, "model_invalid"):
                model_manager.verify(self.root, "tdt", self.cancel, lambda _: None)

    def test_download_resumes_and_verifies_before_publication(self):
        from contextlib import contextmanager

        content = b"abcdef"
        partial = self.root / f"ctc.onnx.{model_manager.REVISION[:8]}.part"
        partial.write_bytes(content[:2])
        cancel = self.cancel

        class Response:
            status_code = 206
            headers = {"Content-Range": "bytes 2-5/6"}

            def raise_for_status(self):
                pass

            def iter_bytes(self, chunk_size):
                yield content[2:4]
                if cancel.is_set():
                    yield content[4:]

        class Client:
            @contextmanager
            def stream(self, method, url, headers):
                assert method == "GET" and headers == {"Range": "bytes=2-"}
                yield Response()

        with patch.dict(model_manager.SHA256, {"ctc.onnx": hashlib.sha256(content).hexdigest()}):
            with self.assertRaises(Cancelled):
                model_manager._download_file(
                    Client(), self.root, "ctc.onnx", "example", len(content), cancel,
                    lambda count: cancel.set() if count == 4 else None)
            self.assertEqual(partial.read_bytes(), content[:4])
            self.assertFalse((self.root / "ctc.onnx").exists())

            class ResumeClient:
                @contextmanager
                def stream(self, method, url, headers):
                    assert headers == {"Range": "bytes=4-"}
                    response = Response()
                    response.headers = {"Content-Range": "bytes 4-5/6"}
                    response.iter_bytes = lambda _: iter([content[4:]])
                    yield response

            cancel.clear()
            model_manager._download_file(ResumeClient(), self.root, "ctc.onnx", "example",
                                         len(content), cancel, lambda _: None)
        self.assertEqual((self.root / "ctc.onnx").read_bytes(), content)
        self.assertFalse(partial.exists())

    def test_queue_runs_one_job_at_a_time(self):
        queue = JobQueue()
        first = queue.add(self.root / "one.wav")
        removed = queue.add(self.root / "two.wav")
        last = queue.add(self.root / "three.wav")
        self.assertIs(queue.start_next(), first)
        queue.remove(first)
        self.assertIn(first, queue.jobs)
        queue.remove(removed)
        with self.assertRaisesRegex(RuntimeError, "already"):
            queue.start_next()
        queue.finish("cancelled")
        self.assertEqual(first.status, "cancelled")
        self.assertIs(queue.start_next(), last)
        queue.finish("done")
        self.assertIsNone(queue.start_next())


class DecoderTests(unittest.TestCase):
    def test_ctc_collapses_repeats_before_removing_blanks(self):
        from unittest.mock import Mock

        engine = EdgeEngine.__new__(EdgeEngine)
        engine.mode = "ctc"
        engine.features = Mock(return_value=np.zeros((1, 80, 32), dtype=np.float32))
        scores = np.zeros((1, 5, 2049), dtype=np.float32)
        scores[0, np.arange(5), [2, 2, 2048, 2, 3]] = 1
        engine.sessions = [Mock()]
        engine.sessions[0].run.return_value = [scores]
        engine.tokenizer = Mock()
        engine.transcribe(np.zeros(320, dtype=np.float32), Event())
        engine.tokenizer.decode.assert_called_once_with([2, 2, 3])

    def test_tdt_blank_no_advance_and_nonblank_duration(self):
        from unittest.mock import Mock

        engine = EdgeEngine.__new__(EdgeEngine)
        decoder = Mock()
        engine.sessions = [None, decoder]
        state = np.zeros((1, 1, 640), dtype=np.float32)

        def result(label, step):
            logits = np.zeros((1, 1, 1, 2054), dtype=np.float32)
            logits[0, 0, 0, [label, 2049 + step]] = 1
            return logits, None, state, state

        decoder.run.side_effect = [result(2048, 0), result(7, 2)]
        self.assertEqual(engine._tdt(np.zeros((1, 256, 3), dtype=np.float32), 3, Event()), [7])
        self.assertEqual(decoder.run.call_count, 2)
