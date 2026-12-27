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


def tidy(keep=None):
    """Remove the setup files of versions that are already here. A newer one waits, whole or partly downloaded."""
    folder = FOLDER / "update"
    for file in folder.glob("*"):
        match = re.fullmatch(r"EarNotes-Setup-(\d+\.\d+\.\d+)\.(exe|part)", file.name)
        if match and number(match[1]) > number(VERSION) and keep in (None, match[1]):
            continue
        try:
            file.unlink()
        except OSError:
            pass  # still running: it goes next time
    try:
        folder.rmdir()
    except OSError:
        pass  # not empty, or never made


def download(found, status=lambda text: None, cancelled=lambda: False):
    """Returns the setup file, only if every byte is as published. An interrupted download carries on where it stopped."""
    import requests
    version, address, size, checksum = found
    place = FOLDER / "update" / f"EarNotes-Setup-{version}.exe"
    part = place.with_suffix(".part")
    try:
        tidy(version)
        place.parent.mkdir(exist_ok=True)
        if place.exists():
            with open(place, "rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() == checksum:
                    return place
            place.unlink()
        seen, have = hashlib.sha256(), 0
        if part.exists() and part.stat().st_size < size:
            with open(part, "rb") as file:
                while block := file.read(1 << 20):
                    seen.update(block)
                    have += len(block)
        headers = {"User-Agent": "EarNotes", "Accept-Encoding": "identity", **({"Range": f"bytes={have}-"} if have else {})}
        with requests.get(address, stream=True, timeout=30, headers=headers) as answer:
            answer.raise_for_status()
            if answer.status_code != 206:  # the whole file is coming
                seen, have = hashlib.sha256(), 0
            with open(part, "ab" if have else "wb") as file:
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
            if have >= size:
                part.unlink()  # wrong, not just unfinished
            raise UpdateError("The update did not arrive complete. Try again.")
        part.replace(place)
        return place
    except (requests.RequestException, OSError) as error:
        raise UpdateError("The update could not be downloaded. Check the internet connection and try again.") from error


def install(setup, stay=False):
    """Setup waits for this window to close and puts the new version in place. It opens it too, unless it should stay closed."""
    subprocess.Popen([str(setup), "/update", *(["/stay"] if stay else []), f"/dir={FOLDER}"], cwd=str(setup.parent), close_fds=True)
