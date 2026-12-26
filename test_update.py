import hashlib
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import update
from transcribe import Cancelled
from version import VERSION

DATA = bytes(range(256)) * 9000
GOOD = hashlib.sha256(DATA).hexdigest()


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
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/good" else 404)
            self.send_header("Content-Length", str(len(DATA)))
            self.end_headers()
            self.wfile.write(DATA)

        def log_message(self, *_): pass
    server = HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(update, "FOLDER", tmp_path)
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_a_download_is_kept_only_when_it_is_right(site, tmp_path):
    said = []
    place = update.download(("99.0.0", site + "/good", len(DATA), GOOD), said.append)
    assert place.read_bytes() == DATA and said[-1].endswith("100%")
    update.tidy()
    for address, size, checksum in (("/good", len(DATA), "0" * 64), ("/good", len(DATA) - 5, GOOD), ("/missing", len(DATA), GOOD)):
        with pytest.raises(update.UpdateError):
            update.download(("99.0.0", site + address, size, checksum))
        assert not list((tmp_path / "update").iterdir())
    with pytest.raises(Cancelled):
        update.download(("99.0.0", site + "/good", len(DATA), GOOD), cancelled=lambda: True)
    assert not list((tmp_path / "update").iterdir())


def test_without_internet_nothing_is_offered(monkeypatch):
    monkeypatch.setattr(update, "API", "http://127.0.0.1:9/")
    assert update.look_for() is None


def test_the_project_folder_is_not_an_installed_app():
    assert not update.installed()
