"""Turns audio.wav into timed text on this laptop.

The "invented phrases" filter is adapted from Notype (MIT licence, see THIRD-PARTY-NOTICES.md).
"""

import json
import os
import re
import unicodedata
import wave
from pathlib import Path

import numpy as np

RATE = 16000
LOCAL_MODEL = os.environ.get("EARNOTES_LOCAL_MODEL", "base")
CHUNK_SECONDS = 600  # each finished part is saved, so little is lost if it is interrupted

# Things Whisper is known to "hear" when nobody is speaking.
INVENTED = {"thank you", "thank you for watching", "thank you very much", "thank you so much",
            "thanks for watching", "please subscribe", "like and subscribe", "you"}


class TranscribeError(Exception):
    pass


class Cancelled(Exception):
    pass


def cannot_load(model, gigabytes, error):
    """Say what would help: memory and internet are the two usual reasons."""
    if isinstance(error, MemoryError) or "alloc" in str(error).lower():
        return TranscribeError(f"There is not enough free memory for the {model} model. It needs about {gigabytes} GB. Close some "
                               "programs, such as browser windows, then press the button again.")
    return TranscribeError(f"The offline {model} model could not be loaded. The first use needs internet. ({error})")


def normalize(text):
    text = unicodedata.normalize("NFKC", text.casefold())
    return " ".join("".join(c if c.isalnum() or unicodedata.combining(c) else " " for c in text).split())


def invented(text, no_speech):
    value = normalize(text)
    return not value or no_speech >= 0.1 and (value in INVENTED or "amara org" in value)


def clean(text):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text).strip()


def split_points(path, seconds=CHUNK_SECONDS):
    """Cut long audio at the quietest moment near each limit, so words are not sliced in half."""
    with wave.open(str(path), "rb") as wav:
        total, points = wav.getnframes(), [0]
        while total - points[-1] > seconds * RATE:
            limit = points[-1] + seconds * RATE
            window = min(20, seconds // 2) * RATE
            wav.setpos(limit - window)
            samples = np.frombuffer(wav.readframes(window), np.int16).astype(np.float32)
            step = RATE // 5
            loudness = np.abs(samples[:len(samples) // step * step]).reshape(-1, step).mean(axis=1)
            quiet = len(loudness) - 1 - int(np.argmin(loudness[::-1]))
            points.append(limit - window + quiet * step + step // 2)
    return points + [total]


def read_part(path, start, end):
    with wave.open(str(path), "rb") as wav:
        wav.setpos(start)
        return wav.readframes(end - start)


def load_local(status):
    status("Loading the speech model (the first time downloads about 150 MB)…")
    from faster_whisper import WhisperModel
    try:
        try:  # the copy on this laptop, without going online to look for a newer one
            return WhisperModel(LOCAL_MODEL, device="cpu", compute_type="int8", local_files_only=True)
        except Exception:  # never downloaded, or only partly
            return WhisperModel(LOCAL_MODEL, device="cpu", compute_type="int8")
    except Exception as error:
        raise cannot_load("speech", 1, error) from error


def local(model, pcm, language, progress, cancelled):
    audio = np.frombuffer(pcm, np.int16).astype(np.float32) / 32768
    # vad_filter skips silence; condition_on_previous_text=False stops one mistake repeating for minutes.
    segments, _ = model.transcribe(audio, language=language or None, beam_size=1, vad_filter=True,
                                   condition_on_previous_text=False)
    lines = []
    for segment in segments:
        if cancelled():
            raise Cancelled
        progress(segment.end)
        if not invented(segment.text, segment.no_speech_prob):
            lines.append((segment.start, clean(segment.text)))
    return lines


def stamp(seconds):
    seconds = int(seconds)
    hours, rest = divmod(seconds, 3600)
    return (f"{hours}:" if hours else "") + f"{rest // 60:02d}:{rest % 60:02d}"


def format_text(lines):
    """Group short lines into readable paragraphs of about half a minute, each with its time."""
    paragraphs = []
    for start, text in lines:
        if not paragraphs or start - paragraphs[-1][0] >= 30:
            paragraphs.append([start, [text]])
        else:
            paragraphs[-1][1].append(text)
    return "\n\n".join(f"[{stamp(start)}] {' '.join(texts)}" for start, texts in paragraphs)


def transcribe(folder, language="", status=lambda text: None, cancelled=lambda: False):
    """Write transcript.txt in the recording's folder and return its text."""
    folder = Path(folder)
    audio = folder / "audio.wav"
    points = split_points(audio)
    total = points[-1] / RATE
    if total < 0.5:
        raise TranscribeError("This recording is empty.")
    # Finished parts are saved, so an interrupted long transcript carries on where it stopped.
    saved_path = folder / "parts.json"
    tag = f"local/{language}/{LOCAL_MODEL}"
    try:
        saved = json.loads(saved_path.read_text("utf-8"))
        done = saved["parts"] if saved["tag"] == tag else {}
    except (OSError, ValueError, KeyError):
        done = {}
    model, lines = None, []
    for start, end in zip(points, points[1:]):
        if cancelled():
            raise Cancelled
        offset = start / RATE
        if str(start) not in done:
            def progress(position):
                status(f"Transcribing… {min(99, int((offset + position) / total * 100))}%")
            pcm = read_part(audio, start, end)
            if not np.abs(np.frombuffer(pcm, np.int16).astype(np.int32)).max(initial=0) > 60:
                part = []  # pure silence
            else:
                model = model or load_local(status)
                progress(0)
                part = local(model, pcm, language, progress, cancelled)
            done[str(start)] = part
            saved_path.write_text(json.dumps({"tag": tag, "parts": done}, ensure_ascii=False), "utf-8")
        lines += [(offset + at, text) for at, text in done[str(start)]]
    text = format_text(lines)
    (folder / "transcript.txt").write_text(text, "utf-8")
    saved_path.unlink(missing_ok=True)
    return text
