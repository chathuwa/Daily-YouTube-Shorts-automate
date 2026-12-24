"""Offline English word starts from two Vosk decodes of the same narration."""

import argparse
from difflib import SequenceMatcher
import hashlib
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile


MODEL = Path(__file__).resolve().parents[1] / ".models" / "vosk-model-small-en-us-0.15"
SHA256 = "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"
RATE = 16000


def setup() -> None:
    """Download once, verify the pinned release, then install it atomically."""
    import requests

    if MODEL.is_dir():
        return
    MODEL.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=MODEL.parent) as tmp:
        archive = Path(tmp) / f"{MODEL.name}.zip"
        url = f"https://alphacephei.com/vosk/models/{archive.name}"
        digest = hashlib.sha256()
        with requests.get(url, stream=True, timeout=90) as response, archive.open("wb") as out:
            response.raise_for_status()
            for block in response.iter_content(1024 * 128):
                out.write(block)
                digest.update(block)
        if digest.hexdigest() != SHA256:
            raise ValueError("English speech model failed integrity check")
        with ZipFile(archive) as bundle:
            bundle.extractall(tmp)
        (Path(tmp) / MODEL.name).rename(MODEL)


def _tokens(words: list[str]) -> tuple[list[str], list[int]]:
    """Return spoken units and the index of each display word's first unit."""
    if not words:
        raise ValueError("The narration script is empty")
    tokens, indices = [], []
    for word in words:
        normalized = word.lower().replace("’", "'").strip(".,!?:;()\"'“”‘…")
        if not re.fullmatch(r"[a-z]+(?:'[a-z]+)*(?:[-‐‑][a-z]+)*", normalized):
            raise ValueError(f"Spell out {word!r} in spoken English or review timestamps manually")
        indices.append(len(tokens))
        tokens.extend(re.split("[-‐‑]", normalized))
    return tokens, indices


def _decode(model, audio: bytes, script: list[str] | None = None) -> list[dict]:
    from vosk import KaldiRecognizer

    grammar = [json.dumps([" ".join(script), "[unk]"])] if script else []
    decoder = KaldiRecognizer(model, RATE, *grammar)
    decoder.SetWords(True)
    events = []
    for offset in range(0, len(audio), 8000):
        if decoder.AcceptWaveform(audio[offset:offset + 8000]):
            events.extend(json.loads(decoder.Result()).get("result", []))
    events.extend(json.loads(decoder.FinalResult()).get("result", []))
    return events


def _check_transcript(expected: list[str], free: list[dict]) -> None:
    """An unconstrained decode must agree before we trust guided timestamps."""
    heard = [event["word"] for event in free]
    difference = SequenceMatcher(None, expected, heard, autojunk=False)
    changes = 0
    for tag, i, j, a, b in difference.get_opcodes():
        if tag == "equal":
            continue
        length = max(j - i, b - a)
        changes += length
        changed = expected[i:j] + heard[a:b]
        different_word = (tag == "replace" and length == 1 and free[a]["conf"] >= 0.9
                          and SequenceMatcher(None, expected[i], heard[a]).ratio() < 0.6)
        if (length > 2 or different_word
                or any(w in {"no", "never", "not"} or w.endswith("n't") for w in changed)):
            raise ValueError(f"Check narration near word {i + 1}: heard {heard[a:b]!r}")
    if changes > len(expected) * 0.12:
        raise ValueError("Too much disagreement between narration and script")


def _split_prefix(event: dict, following: dict, free: list[dict]) -> bool:
    # Both decoders can split off a syllable, e.g. "for" + "forward".
    # Rejoin only a short, adjacent prefix confirmed by the free decode.
    start = event["start"]
    return (following["start"] - start <= 0.24
            and abs(following["start"] - event["end"]) <= 0.04
            and any(abs(w["start"] - start) < 0.05 and len(w["word"]) >= 2
                    and following["word"].startswith(w["word"])
                    and following["word"] != w["word"] for w in free))


def _starts(expected: list[str], free: list[dict], guided: list[dict], duration: float) -> list[float]:
    _check_transcript(expected, free)
    result = []
    for i, event in enumerate(guided):
        word = event["word"]
        start = event["start"]
        if not 0 <= start < event["end"] <= duration + 0.03 or not 0.5 <= event["conf"] <= 1:
            raise ValueError(f"Unreliable speech alignment at {word!r}")
        if word == "[unk]":
            if i + 1 < len(guided) and _split_prefix(event, guided[i + 1], free):
                continue
            raise ValueError(f"Unrecognized speech at {start:.2f}s")
        if i and guided[i - 1]["word"] == "[unk]":
            start = guided[i - 1]["start"]
        index = len(result)
        if index >= len(expected) or word != expected[index]:
            raise ValueError(f"Check narration at {start:.2f}s, heard {word!r} at word {index + 1}")
        if result and start <= result[-1]:
            raise ValueError("Overlapping speech timestamps")
        result.append(start)
    if len(result) != len(expected):
        raise ValueError("Missing narrated words at end of script")
    return result


def align(wav: Path, words: list[str]) -> list[float]:
    """Return seconds per whitespace-delimited word. Never invent missing times."""
    tokens, positions = _tokens(words)
    if not MODEL.is_dir():
        raise ValueError("Install the speech model with python -m shorts.align --setup")
    try:
        import imageio_ffmpeg
        import vosk
    except (ImportError, OSError) as exc:
        raise ValueError("Install alignment dependencies with pip install -r requirements-align.txt") from exc
    vosk.SetLogLevel(-1)
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin", "-f", "wav",
               "-i", str(wav.resolve()), "-t", "36", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"]
    audio = subprocess.run(command, capture_output=True, timeout=45)
    if audio.returncode or not audio.stdout:
        raise ValueError("Could not decode narration WAV")
    duration = len(audio.stdout) / (2 * RATE)
    if duration > 35:
        raise ValueError("Narration exceeds 35 seconds")
    model = vosk.Model(str(MODEL))
    free = _decode(model, audio.stdout)
    guided = _decode(model, audio.stdout, tokens)
    starts = _starts(tokens, free, guided, duration)
    return [starts[i] for i in positions]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Install the local English speech model")
    parser.add_argument("--setup", action="store_true", required=True)
    parser.parse_args()
    setup()
    print(MODEL)
