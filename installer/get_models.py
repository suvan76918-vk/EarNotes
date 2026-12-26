"""Downloads the speech and summary models during setup. Run again, it carries on where it stopped. Exit code 0: all there.

Hugging Face's own downloader starts a big file again in every new run, so this one keeps each unfinished file and asks only for
the rest. Files are put where that library looks for them, and only after their size and checksum are right.
"""

import hashlib
import os
import sys
import time
import traceback
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
SITE = "https://huggingface.co"
SPEECH, SPEECH_REVISION = "Systran/faster-whisper-base", "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"


def files(repo, revision):
    """[(name, size, sha256 or None)] of what the program needs."""
    answer = requests.get(f"{SITE}/api/models/{repo}/revision/{revision}", params={"blobs": "true"}, timeout=30)
    answer.raise_for_status()
    return [(one["rfilename"], one["size"], (one.get("lfs") or {}).get("sha256")) for one in answer.json()["siblings"]
            if one["rfilename"].endswith((".json", ".txt", ".bin"))]


def right(path, size, checksum):
    if not path.exists() or path.stat().st_size != size:
        return False
    if checksum is None:
        return True
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == checksum


def fetch(address, target, size, checksum):
    if target.exists() and target.stat().st_size == size:
        return
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    if have > size:
        part.unlink()
        have = 0
    if have < size:
        with requests.get(address, headers={"Range": f"bytes={have}-"} if have else {}, stream=True, timeout=30) as answer:
            answer.raise_for_status()
            with open(part, "ab" if answer.status_code == 206 else "wb") as file:  # 200: the site sends it from the start
                for block in answer.iter_content(1 << 20):
                    file.write(block)
    if part.exists() and part.stat().st_size < size:
        raise OSError(f"{target.name}: the connection closed early")
    if not right(part, size, checksum):
        part.unlink(missing_ok=True)
        raise OSError(f"{target.name} arrived damaged")
    os.replace(part, target)


def get(repo, revision):
    home = Path(os.environ["HF_HOME"]) / "hub" / ("models--" + repo.replace("/", "--"))
    folder = home / "snapshots" / revision
    folder.mkdir(parents=True, exist_ok=True)
    for name, size, checksum in files(repo, revision):
        fetch(f"{SITE}/{repo}/resolve/{revision}/{name}", folder / name, size, checksum)
    (home / "refs").mkdir(exist_ok=True)
    (home / "refs" / "main").write_text(revision)


def main():
    import summarize
    wanted = f"{SPEECH_REVISION} {summarize.LOCAL_REVISION}"
    ready = Path(os.environ["HF_HOME"]) / "ready.txt"  # written when all is there: an update needs no internet for the models
    if ready.exists() and ready.read_text() == wanted:
        return 0
    for repo, revision in ((SPEECH, SPEECH_REVISION), (summarize.LOCAL_MODEL, summarize.LOCAL_REVISION)):
        for attempt in range(8):
            try:
                get(repo, revision)
                break
            except Exception:
                traceback.print_exc()
                time.sleep(3 * attempt)
        else:
            return 1
    ready.write_text(wanted)
    return 0


if __name__ == "__main__":
    sys.exit(main())
