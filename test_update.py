import hashlib
import threading
import time
import tkinter as tk
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import update
from transcribe import Cancelled
from version import VERSION

DATA = bytes(range(256)) * 9000
GOOD = hashlib.sha256(DATA).hexdigest()
asked = []  # the Range of every request


def release(tag="v99.0.0", **change):
    file = {"name": update.SETUP, "browser_download_url": update.FILES + "v99.0.0/" + update.SETUP, "size": len(DATA),
            "digest": "sha256:" + GOOD}
    return {"tag_name": tag, "assets": [{"name": "notes.txt"}, {**file, **change}]}


def test_only_a_newer_checked_version_is_offered():
    assert update.newer(release())[0] == "99.0.0"
    assert update.newer(release("v" + VERSION)) is None and update.newer(release("v0.9.9")) is None
    for tag in ("latest", "", None, "v2", "v99.0.0-beta"):
        assert update.newer(release(tag)) is None
    assert update.newer({**release(), "prerelease": True}) is None
    assert update.newer(release(browser_download_url="https://example.com/EarNotes-Setup.exe")) is None
    assert update.newer(release(digest=None)) is None and update.newer(release(size=0)) is None
    assert update.newer({"message": "Not Found"}) is None
    assert update.number("v1.10.0") > update.number("1.9.9")


@pytest.fixture
def site(tmp_path, monkeypatch):
    asked.clear()

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.headers.get("Range"))
            start = int(asked[-1][6:-1]) if asked[-1] and self.path == "/good" else 0
            self.send_response(404 if self.path == "/missing" else 206 if start else 200)
            self.send_header("Content-Length", str(len(DATA) - start))
            self.end_headers()
            self.wfile.write(DATA[start:])

        def log_message(self, *_): pass
    server = HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(update, "FOLDER", tmp_path)
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_a_download_is_kept_only_when_it_is_right(site, tmp_path):
    said = []
    good = ("99.0.0", site + "/good", len(DATA), GOOD)
    place = update.download(good, said.append)
    assert place.read_bytes() == DATA and said[-1].endswith("100%")
    assert update.download(good) == place and len(asked) == 1  # it is here already
    place.write_bytes(DATA[:-1] + b"x")  # damaged since
    assert update.download(good).read_bytes() == DATA and len(asked) == 2
    place.unlink()
    for address, size, checksum in (("/good", len(DATA), "0" * 64), ("/good", len(DATA) - 5, GOOD), ("/missing", len(DATA), GOOD)):
        with pytest.raises(update.UpdateError):
            update.download(("99.0.0", site + address, size, checksum))
        assert not list((tmp_path / "update").iterdir())


@pytest.mark.parametrize("address", ["/good", "/whole"])  # /whole always sends everything
def test_an_interrupted_download_carries_on(site, tmp_path, address):
    calls = []
    with pytest.raises(Cancelled):
        update.download(("99.0.0", site + address, len(DATA), GOOD), cancelled=lambda: calls.append(1) or len(calls) > 1)
    assert [one.name for one in (tmp_path / "update").iterdir()] == ["EarNotes-Setup-99.0.0.part"]
    update.tidy()  # what EarNotes does when it opens
    assert update.download(("99.0.0", site + address, len(DATA), GOOD)).read_bytes() == DATA
    assert asked == [None, f"bytes={1 << 20}-"]


def test_old_setup_files_go(monkeypatch, tmp_path):
    monkeypatch.setattr(update, "FOLDER", tmp_path)
    update.tidy()  # nothing there yet
    names = ["EarNotes-Setup.exe", f"EarNotes-Setup-{VERSION}.exe", "EarNotes-Setup-98.0.0.part", "EarNotes-Setup-99.0.0.exe"]
    (tmp_path / "update").mkdir()
    for name in names:
        (tmp_path / "update" / name).write_bytes(b"x")
    update.tidy()
    assert sorted(one.name for one in (tmp_path / "update").iterdir()) == names[2:]
    update.tidy("99.0.0")
    assert [one.name for one in (tmp_path / "update").iterdir()] == names[3:]
    (tmp_path / "update" / names[3]).unlink()
    update.tidy()
    assert not (tmp_path / "update").exists()


def test_it_updates_itself_but_never_in_the_way(tmp_path, monkeypatch):
    monkeypatch.setenv("EARNOTES_HOME", str(tmp_path))
    import app
    monkeypatch.setattr(app, "HOME", tmp_path)
    monkeypatch.setattr(app, "SETTINGS", tmp_path / "settings.json")
    started, fetched, away = [], [], [0]
    monkeypatch.setattr(app, "untouched", lambda: away[0])
    monkeypatch.setattr(update, "install", lambda setup, stay=False: started.append(stay))
    monkeypatch.setattr(update, "download", lambda found, *_: fetched.append(found[0]) or tmp_path / "setup.exe")
    monkeypatch.setattr(app.messagebox, "askyesno", lambda *_, **__: True)
    found = ("99.0.0", "address", 1, "0" * 64)
    root = tk.Tk()

    def run(window, seconds=0.35):
        end = time.monotonic() + seconds
        while time.monotonic() < end and not closed:
            root.update()
            time.sleep(0.01)

    class Recording:
        failed = warning = None
        heard, device, level, seconds = True, "Test", 0, 1

        def stop(self): pass
    closed = []
    try:
        root.deiconify()
        window = app.App(root)
        monkeypatch.setattr(root, "destroy", lambda: closed.append(1))
        window.events.put(("newer", None, found))
        run(window)
        assert fetched == ["99.0.0"] and window.setup and window.update_button.shown and not started  # someone is at the laptop
        away[0] = app.ALONE + 1
        for name, value in (("recorder", Recording()), ("storing", True), ("busy", tmp_path), ("saving", threading.Event()),
                            ("editing", (tmp_path, "summary")), ("asked", True)):
            before = getattr(window, name)
            setattr(window, name, value)
            assert not window.may_update(), name
            setattr(window, name, before)
        box = tk.Toplevel(root)
        run(window)
        assert not started  # a question is open
        box.destroy()
        # Closing during a recording only saves the recording; closing otherwise installs, and does not open it again.
        ready, window.recorder = window.setup, Recording()
        window.close()
        assert closed == [1] and not started
        closed.clear()
        window.setup, window.recorder = ready, None
        window.close()
        assert started == [True] and closed == [1]
        # That version was tried now. Only the button tries it again.
        closed.clear()
        run(window)
        window.close()
        assert started == [True] and app.load_settings()["tried"] == "99.0.0"
        closed.clear()
        window.get_update()
        assert started == [True, False] and closed == [1]
        # Nobody at the laptop: it installs and opens again.
        closed.clear()
        window.asked = False
        window.settings.pop("tried")
        run(window)
        assert started == [True, False, False] and closed == [1]
    finally:
        monkeypatch.undo()
        root.destroy()

def test_without_internet_nothing_is_offered(monkeypatch):
    monkeypatch.setattr(update, "API", "http://127.0.0.1:9/")
    assert update.look_for() is None


def test_the_project_folder_is_not_an_installed_app():
    assert not update.installed()
