"""The saved recordings: their names, where they came from, searching them, and removing sound or whole recordings."""

import ctypes
import json
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

_texts = {}  # path -> (time changed, text), so typing in the search box does not reread every file


def read(path):
    try:
        changed = path.stat().st_mtime_ns
        if _texts.get(path, (None,))[0] != changed:
            _texts[path] = (changed, path.read_text("utf-8"))
        return _texts[path][1]
    except (OSError, UnicodeDecodeError):
        return ""


def when(folder):
    try:
        return datetime.strptime(folder.name, "%Y-%m-%d %H-%M-%S").strftime("%d %b %Y, %I:%M %p")
    except ValueError:
        return folder.name


def title(folder):
    return read(folder / "name.txt").strip() or when(folder)


def rename(folder, name):
    """An empty name goes back to showing the date."""
    name = " ".join(name.split())[:150]
    if name:
        (folder / "name.txt").write_text(name, "utf-8")
    else:
        (folder / "name.txt").unlink(missing_ok=True)


def file_name(name):
    """A name Windows accepts for a file."""
    name = "".join(" " if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in name)
    return " ".join(name.split())[:120].strip(" .") or "EarNotes"


def source(folder):
    """Where it came from: {"link", "file", "captions"}. Empty for something recorded here."""
    try:
        found = json.loads((Path(folder) / "source.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def mark_captions(folder, used):
    """Remember whether the transcript is YouTube's captions or was made by listening."""
    found = source(folder)
    if found and bool(found.get("captions")) != used:
        (folder / "source.json").write_text(json.dumps({**found, "captions": used}), "utf-8")


def set_length(folder, seconds):
    (folder / "length.txt").write_text(str(int(seconds)), "utf-8")


def length(folder):
    try:
        return (folder / "audio.wav").stat().st_size // 32000
    except OSError:
        saved = read(folder / "length.txt").strip()
        return int(saved) if saved.isdigit() else None


def details(folder):
    """'25 Dec 2026, 10:05 PM · 12 min'"""
    seconds = length(folder)
    text = when(folder)
    if seconds is not None:
        text += "  ·  " + (f"{round(seconds / 60)} min" if seconds >= 60 else f"{seconds} sec")
    text += "  ·  captions" if source(folder).get("captions") else ""
    return text + ("  ·  edited" if edited(folder, "transcript") or edited(folder, "summary") else "")


def remove_sound(folder):
    """Delete audio.wav once the notes are ready, keeping its length. Never when no words were found: then the
    sound is all there is. Returns True if it was removed."""
    audio = folder / "audio.wav"
    if not audio.exists() or not read(folder / "transcript.txt").strip() or not read(folder / "summary.txt").strip():
        return False
    try:
        set_length(folder, length(folder))
        audio.unlink()
    except OSError:
        return False  # in use, for example being played: keep it
    return True


def edited(folder, kind):
    """True when the user corrected this "transcript" or "summary". The first version is kept beside it."""
    return (folder / f"{kind}.original.txt").exists()


def save_edit(folder, kind, text):
    """Save the user's corrections. The old file stays whole until the new one is complete."""
    path, original, new = (folder / f"{kind}{end}.txt" for end in ("", ".original", ".new"))
    before = path.read_text("utf-8")
    if text == before:
        return
    if not original.exists():
        new.write_text(before, "utf-8")
        new.replace(original)
    new.write_text(text, "utf-8")
    new.replace(path)
    if text == original.read_text("utf-8"):  # corrected back to how it was
        original.unlink()


def undo_edits(folder, kind):
    (folder / f"{kind}.original.txt").replace(folder / f"{kind}.txt")


def forget_edits(folder, kind):
    """The notes were made again, so the kept first version no longer belongs to them."""
    (folder / f"{kind}.original.txt").unlink(missing_ok=True)


def words(query):
    return query.casefold().split()


def matches(folder, query):
    """True when every word typed appears somewhere in the name, date, summary or transcript."""
    text = "\n".join((title(folder), when(folder), read(folder / "summary.txt"), read(folder / "transcript.txt"))).casefold()
    return all(word in text for word in words(query))


class _Operation(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wintypes.LPCWSTR)]


def recycle(folder, home):
    """Move one recording's folder to the Recycle Bin. Returns True if it is gone from the list."""
    folder = Path(folder).resolve()
    if folder.parent != Path(home).resolve():
        raise ValueError("Only a recording can be deleted.")
    # Delete, with undo and no extra questions, but warn if Windows could only delete it for good.
    path = ctypes.create_unicode_buffer(str(folder) + "\0")
    operation = _Operation(None, 3, ctypes.cast(path, wintypes.LPCWSTR), None, 0x40 | 0x10 | 0x4 | 0x400 | 0x4000)
    ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
    return not folder.exists()
