"""Finds and installs a newer EarNotes from its GitHub page. Only the installed app does this, and only the version is asked for:
nothing about the person or their recordings is sent."""

import hashlib
import re
import shutil
import subprocess
from pathlib import Path

from transcribe import Cancelled
from version import REPO, VERSION

API = f"https://api.github.com/repos/{REPO}/releases/latest"
FILES = f"https://github.com/{REPO}/releases/download/"
SETUP = "EarNotes-Setup.exe"
FOLDER = Path(__file__).resolve().parent.parent  # the install folder, when this is the installed app
LARGEST = 1 << 30


class UpdateError(Exception):
    pass


def installed():
    return (FOLDER / "earnotes-install.txt").exists() and (FOLDER / "python" / "pythonw.exe").exists()


def number(version):
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version or "")
    return tuple(map(int, match.groups())) if match else None


def newer(release):
    """(version, address, size, sha256) if GitHub's answer describes a newer EarNotes that can be checked, or None."""
    found = number(release.get("tag_name"))
    if not found or found <= number(VERSION) or release.get("draft") or release.get("prerelease"):
        return None
    for file in release.get("assets", ()):
        address, digest = file.get("browser_download_url") or "", file.get("digest") or ""
        if (file.get("name") == SETUP and address.startswith(FILES) and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
                and 0 < file.get("size", 0) <= LARGEST):
            return ".".join(map(str, found)), address, file["size"], digest[7:]
    return None


def look_for():
    """The newer version, or None. Without internet it is simply None."""
    import requests
    try:
        answer = requests.get(API, headers={"Accept": "application/vnd.github+json", "User-Agent": "EarNotes"}, timeout=15)
        return newer(answer.json()) if answer.status_code == 200 else None
    except (requests.RequestException, ValueError, AttributeError, TypeError):
        return None


def tidy():
    """Remove the setup file of the last update."""
    shutil.rmtree(FOLDER / "update", ignore_errors=True)


def download(found, status=lambda text: None, cancelled=lambda: False):
    """Returns the setup file, only if every byte is as published."""
    import requests
    version, address, size, checksum = found
    place = FOLDER / "update" / SETUP
    part, seen, have = place.with_suffix(".part"), hashlib.sha256(), 0
    try:
        place.parent.mkdir(exist_ok=True)
        with requests.get(address, stream=True, timeout=30, headers={"User-Agent": "EarNotes"}) as answer, open(part, "wb") as file:
            answer.raise_for_status()
            for block in answer.iter_content(1 << 20):
                if cancelled():
                    raise Cancelled
                have += len(block)
                if have > size:
                    break
                file.write(block)
                seen.update(block)
                status(f"Downloading EarNotes {version}… {have * 100 // size}%")
        if have != size or seen.hexdigest() != checksum:
            raise UpdateError("The update did not arrive complete. Try again.")
        part.replace(place)
        return place
    except (requests.RequestException, OSError) as error:
        raise UpdateError("The update could not be downloaded. Check the internet connection and try again.") from error
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass  # tidy() removes it next time


def install(setup):
    """Setup waits for this window to close, puts the new version in place and opens it."""
    subprocess.Popen([str(setup), "/update", f"/dir={FOLDER}"], cwd=str(setup.parent), close_fds=True)
