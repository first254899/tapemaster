from pathlib import Path
from threading import Event

import numpy as np
from numpy.typing import NDArray

from .model_manager import GRAPHS, META
from .types import Mode, check_cancel

# Based on iApp's documented ONNX graph contract and edge_onnx.py reference.
# https://huggingface.co/iapp/OpenThai2.1-ASR-Edge-20261205/blob/main/onnx/edge_onnx.py


class EdgeEngine:
    def __init__(self, folder: Path, mode: Mode, threads: int, cancel: Event) -> None:
        import onnxruntime as ort
        import sentencepiece as spm

        self.mode = mode
        self.tokenizer = spm.SentencePieceProcessor(model_proto=(folder / "tokenizer.model").read_bytes())
        with np.load(folder / "frontend.npz", allow_pickle=False) as frontend:
            self.filters = frontend["fb"].astype(np.float32, copy=False)
            self.window = np.pad(frontend["window"].astype(np.float32, copy=False), (56, 56))
        if self.filters.shape != (80, 257) or self.window.shape != (512,):
            raise ValueError("Unexpected OpenThai feature dimensions")
        self.sessions = []
        for filename in GRAPHS[mode]:
            check_cancel(cancel)
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1 if filename == "decoder_joint.onnx" else threads
            opts.inter_op_num_threads = 1
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
            session = ort.InferenceSession(str(folder / filename), sess_options=opts,
                                           providers=["CPUExecutionProvider"])
            expected = (
                {"encoder_outputs": ("tensor(float)", (1, 256, 1)),
                 "targets": ("tensor(int32)", (1, 1)),
                 "target_length": ("tensor(int32)", (1,)),
                 "input_states_1": ("tensor(float)", (1, 1, 640)),
                 "input_states_2": ("tensor(float)", (1, 1, 640))}
                if filename == "decoder_joint.onnx" else
                {"audio_signal": ("tensor(float)", (1, 80, None)),
                 "length": ("tensor(int64)", (1,))}
            )
            if {item.name for item in session.get_inputs()} != expected.keys():
                raise ValueError(f"Unexpected ONNX input names in {filename}")
            for item in session.get_inputs():
                dtype, shape = expected[item.name]
                if item.type != dtype or len(item.shape) != len(shape) or any(
                    isinstance(got, int) and want is not None and got != want
                    for got, want in zip(item.shape, shape, strict=True)
                ):
                    raise ValueError(f"Unexpected ONNX input signature for {item.name}")
            self.sessions.append(session)

    def features(self, audio: NDArray[np.float32]) -> NDArray[np.float32]:
        filtered = audio.copy()
        filtered[1:] -= np.float32(0.97) * audio[:-1]
        padded = np.pad(filtered, 256, mode="reflect")
        frames = np.lib.stride_tricks.sliding_window_view(padded, 512)[::160]
        spectrum = np.fft.rfft(frames * self.window, axis=-1)
        power = spectrum.real.astype(np.float32) ** 2 + spectrum.imag.astype(np.float32) ** 2
        mel = np.log(power @ self.filters.T + np.float32(META["log_guard"]))
        centered = mel - mel.mean(axis=0)
        std = np.sqrt((centered ** 2).sum(axis=0) / max(len(mel) - 1, 1)) + 1e-5
        return (centered / std).T[None].astype(np.float32, copy=False)

    def transcribe(self, audio: NDArray[np.float32], cancel: Event) -> str:
        check_cancel(cancel)
        if not len(audio):
            return ""
        features = self.features(audio)
        outputs = self.sessions[0].run(None, {
            "audio_signal": features,
            "length": np.array([features.shape[-1]], dtype=np.int64),
        })
        check_cancel(cancel)
        blank = META["blank_id"]
        if self.mode == "ctc":
            ids = outputs[0][0].argmax(axis=-1)
            if not len(ids):
                return ""
            tokens = ids[np.r_[True, ids[1:] != ids[:-1]]]
            return self.tokenizer.decode(tokens[tokens != blank].tolist())
        encoded, length = outputs
        return self.tokenizer.decode(self._tdt(encoded, int(length[0]), cancel))

    def _tdt(self, encoded: NDArray[np.float32], length: int, cancel: Event) -> list[int]:
        blank = META["blank_id"]
        durations = META["durations"]
        hidden = np.zeros((1, 1, META["pred_hidden"]), dtype=np.float32)
        cell = np.zeros_like(hidden)
        token = np.array([[blank]], dtype=np.int32)
        one = np.ones(1, dtype=np.int32)
        tokens = []
        frame = 0
        while frame < length:
            check_cancel(cancel)
            for _ in range(META["max_symbols"]):
                logits, _, next_hidden, next_cell = self.sessions[1].run(None, {
                    "encoder_outputs": encoded[:, :, frame:frame + 1],
                    "targets": token, "target_length": one,
                    "input_states_1": hidden, "input_states_2": cell,
                })
                scores = logits[0, 0, 0]
                label = int(scores[:-len(durations)].argmax())
                step = durations[int(scores[-len(durations):].argmax())]
                if label != blank:
                    tokens.append(label)
                    hidden, cell = next_hidden, next_cell
                    token[0, 0] = label
                if step or label == blank:
                    frame += max(step, 1)
                    break
            else:
                frame += 1
        return tokens
