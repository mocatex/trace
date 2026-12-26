"""The name reader: reads a handwritten name on this computer, never with the AI (spec §4.4).

TrOCR small (handwritten): Microsoft's model, converted to ONNX by Xenova (the image half in
16 bits, the text half in 8), run with onnxruntime. It's downloaded once, on first use, into
the data folder; each file is checked against its checksum, so a broken or changed download is
never used.

Tested on the teacher's handwriting (M6, 40 names): matched against the class list
(`domain/name_matching.py`), every student was found, 2 marked unsure, none wrong.
"""

import hashlib
import json
import threading
import urllib.error
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Protocol

import numpy as np
from PIL import Image

REPOSITORY: Final[str] = "Xenova/trocr-small-handwritten"
REVISION: Final[str] = "02bea33ca09a70e2e2d91140a7e6e1a729606a5b"
"""A fixed version of the files: a new one upstream changes nothing until TRACE names it."""

GUESSES: Final[int] = 5
"""The reader's best guesses per name, the best first; matching weighs them all."""
_MAX_TOKENS: Final[int] = 24
_SIZE: Final[int] = 384
"""TrOCR reads a square picture of 384 by 384 pixels: every name is scaled to it."""
_START: Final[int] = 2
_END: Final[int] = 2
_SPECIAL: Final[frozenset[int]] = frozenset({0, 1, 2, 3, 64001})


@dataclass(frozen=True)
class ModelFile:
    path: str
    sha256: str
    size: int


FILES: Final[tuple[ModelFile, ...]] = (
    ModelFile(  # 16 bits: on the teacher's names the 8-bit encoder missed one, the 16-bit none
        path="onnx/encoder_model_fp16.onnx",
        sha256="a6dfefa49aa9ec400f08a526e8c43b7ceb028bd6de14ac40f79250af8319cfda",
        size=43_954_313,
    ),
    ModelFile(
        path="onnx/decoder_model_quantized.onnx",
        sha256="40166e4f975b3cecd24bb422db80eb06912777c8e8a56ab44f6bd771ec5df553",
        size=40_159_904,
    ),
    ModelFile(
        path="tokenizer.json",
        sha256="68bcb5468c854362a615f3d2ff6a5e4091a85f4c8198993ed9a30afe0b143737",
        size=4_494_727,
    ),
)
DOWNLOAD_SIZE: Final[int] = sum(f.size for f in FILES)
"""Bytes to download on first use (about 88 MB)."""


class ReaderUnavailableError(Exception):
    """The model couldn't be downloaded (no internet?) or its files are broken."""


class NameReader(Protocol):
    def read(self, picture: Image.Image) -> list[str]:
        """The best guesses for the handwriting on `picture`, the best first."""
        ...


def installed(folder: Path) -> bool:
    """Every file is there, complete (checked against its checksum when it was downloaded)."""
    return all(
        (folder / f.path).is_file() and (folder / f.path).stat().st_size == f.size for f in FILES
    )


def download(folder: Path) -> None:
    """Downloads the files that are missing, each checked against its checksum before it's
    kept. ReaderUnavailableError if that fails."""
    for file in FILES:
        target: Path = folder / file.path
        if target.is_file() and target.stat().st_size == file.size:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        partial: Path = target.with_name(target.name + ".part")
        url = f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{file.path}"
        digest = hashlib.sha256()
        try:
            with urllib.request.urlopen(url, timeout=30) as response, partial.open("wb") as out:
                while chunk := response.read(1 << 20):
                    out.write(chunk)
                    digest.update(chunk)
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            partial.unlink(missing_ok=True)
            raise ReaderUnavailableError(f"Couldn't download the name reader: {error}") from error
        if digest.hexdigest() != file.sha256:
            partial.unlink(missing_ok=True)
            raise ReaderUnavailableError(f"The name reader's {file.path} came broken")
        partial.replace(target)


class TrocrReader:
    """The downloaded model, loaded once (about 1 s); reads one name in about 0.2 s."""

    def __init__(self, folder: Path) -> None:
        import onnxruntime  # here: loading it takes a moment, and most of TRACE never needs it

        if not installed(folder):
            raise ReaderUnavailableError("The name reader isn't downloaded")
        self._encoder = onnxruntime.InferenceSession(
            str(folder / FILES[0].path), providers=["CPUExecutionProvider"]
        )
        self._decoder = onnxruntime.InferenceSession(
            str(folder / FILES[1].path), providers=["CPUExecutionProvider"]
        )
        tokenizer: object = json.loads((folder / FILES[2].path).read_text(encoding="utf-8"))
        self._pieces: list[str] = _pieces(tokenizer)

    def read(self, picture: Image.Image) -> list[str]:
        pixels = np.asarray(
            picture.convert(mode="RGB").resize(
                size=(_SIZE, _SIZE), resample=Image.Resampling.BICUBIC
            ),
            dtype=np.float32,
        )
        pixels = ((pixels / 255 - 0.5) / 0.5).transpose(2, 0, 1)[np.newaxis]
        hidden: np.ndarray = np.asarray(self._encoder.run(None, {"pixel_values": pixels})[0])
        return [self._text(tokens) for tokens in self._beam_search(hidden)]

    def _beam_search(self, hidden: np.ndarray) -> list[list[int]]:
        """The `GUESSES` most likely token sequences, the best first: each step keeps the
        `GUESSES` best unfinished ones; a finished one's score is its log-probability per token."""
        running: list[tuple[list[int], float]] = [([_START], 0.0)]
        finished: list[tuple[float, list[int]]] = []
        for _ in range(_MAX_TOKENS):
            ids = np.array([tokens for tokens, _ in running], dtype=np.int64)
            out: object = self._decoder.run(
                ["logits"],
                {
                    "input_ids": ids,
                    "encoder_hidden_states": np.repeat(hidden, len(running), axis=0),
                },
            )[0]
            logits: np.ndarray = np.asarray(out)[:, -1, :].astype(np.float64)
            logits -= logits.max(axis=1, keepdims=True)
            log_p = logits - np.log(np.exp(logits).sum(axis=1, keepdims=True))
            total = (log_p + np.array([score for _, score in running])[:, np.newaxis]).ravel()
            best = np.argpartition(-total, 2 * GUESSES)[: 2 * GUESSES]
            best = best[np.argsort(-total[best])]
            vocabulary: int = int(log_p.shape[1])
            kept: list[tuple[list[int], float]] = []
            for rank, index in enumerate(best):
                beam, token = divmod(int(index), vocabulary)
                tokens: list[int] = [*running[beam][0], token]
                if token == _END:
                    if rank < GUESSES:  # as Hugging Face's generate: only a top candidate ends
                        finished.append((float(total[index]) / (len(tokens) - 1), tokens))
                elif len(kept) < GUESSES:
                    kept.append((tokens, float(total[index])))
            running = kept
            finished.sort(key=lambda f: f[0], reverse=True)
            finished = finished[:GUESSES]
            if not running or (
                len(finished) == GUESSES and running[0][1] / len(running[0][0]) <= finished[-1][0]
            ):
                break
        while len(finished) < GUESSES and running:  # ran out of length: the best unfinished
            tokens, score = running.pop(0)
            finished.append((score / len(tokens), tokens))
        return [tokens for _, tokens in finished]

    def _text(self, tokens: Sequence[int]) -> str:
        pieces: list[str] = [
            self._pieces[t] for t in tokens if t not in _SPECIAL and t < len(self._pieces)
        ]
        return "".join(pieces).replace("▁", " ").strip()


def _pieces(tokenizer: object) -> list[str]:
    """The tokenizer's text piece of each token id."""
    match tokenizer:
        case {"model": {"vocab": list() as vocab}}:
            return [str(entry[0]) for entry in vocab]
        case _:
            raise ReaderUnavailableError("The name reader's tokenizer.json has no vocabulary")


_loaded: dict[Path, TrocrReader] = {}
_loading = threading.Lock()


def trocr_reader(folder: Path) -> TrocrReader:
    """The model in `folder`, loaded once per run of TRACE."""
    with _loading:
        if folder not in _loaded:
            _loaded[folder] = TrocrReader(folder)
        return _loaded[folder]
