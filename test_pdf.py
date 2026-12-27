import re
import tkinter as tk
import zlib

import pdf

SUMMARY = "SUMMARY\nGreet people (always).\n\nKEY POINTS\n\nFrom 0:00\n•  “Keep ₹50,000 ready,” they said."
TRANSCRIPT = "\n\n".join(f"[{n}:00] " + f"word{n} and some more talk about the shop. " * (60 if n == 5 else 6) for n in range(40))


def values(data):
    """What each box holds, read back from the file."""
    found = {}
    for name, value in re.findall(rb"/T \((.*?)\) /TU .*? /V (\(.*?(?<!\\)\)|<[0-9a-f]+>) /DA", data, re.S):
        if value[:1] == b"<":
            text = bytes.fromhex(value[1:-1].decode()).decode("utf-16")
        else:
            back = {code: chr(letter) for letter, code in pdf.OWN.items()}
            text = "".join(back.get(c, chr(c)) for c in re.sub(rb"\\([\\()])", rb"\1", value[1:-1].replace(b"\\r", b"\r")))
        found[name.decode()] = text
    return found


def test_nothing_is_lost_over_many_pages():
    data = pdf.make("Shop talk", "26 Dec 2026", SUMMARY, TRANSCRIPT)
    boxes = values(data)
    assert boxes["Title"] == "Shop talk" and boxes["Summary 1"] == "Greet people (always)."
    assert "“Keep Rs 50,000 ready,” they said." in boxes["Key points 1"]
    parts = [text for name, text in boxes.items() if name.startswith("Transcript")]
    assert len(parts) > 3 and " ".join(parts).split() == TRANSCRIPT.split()


def test_every_box_stays_on_its_page_and_can_be_typed_in():
    data = pdf.make("A very long name " * 9, "", SUMMARY, TRANSCRIPT)
    boxes = re.findall(rb"/FT /Tx /Ff (\d+).*?/Rect \[(\S+) (\S+) (\S+) (\S+)\]", data, re.S)
    assert boxes
    for flags, left, low, right, high in boxes:
        assert not int(flags) & 1  # 1 would mean: only for reading
        assert 50 < float(left) < float(right) < 545 and 50 < float(low) < float(high) <= 790


def test_the_file_is_well_formed():
    data = pdf.make("Shop talk", "", SUMMARY, TRANSCRIPT)
    start = int(re.search(rb"startxref\n(\d+)", data)[1])
    places = [int(one) for one in re.findall(rb"(\d{10}) 00000 n", data[start:])]
    assert all(data[place:].startswith(b"%d 0 obj" % number) for number, place in enumerate(places, 1))
    for length, body in re.findall(rb"/Length (\d+)>>\nstream\n(.*?)\nendstream", data, re.S):
        assert len(body) == int(length) and zlib.decompress(body)


def test_letters_it_cannot_show_are_noticed():
    assert pdf.fits("Is that so? “Yes” – ₹500 at the café, ő") and not pdf.fits("నమస్తే")
    assert pdf.plain("ő ₹5\u200b") == "o Rs 5"


def test_long_words_and_odd_summaries():
    assert "".join(pdf.wrap("https://example.com/" + "a" * 400, 300)) == "https://example.com/" + "a" * 400
    assert pdf.sections("My own summary", "") == [("Summary", "My own summary")]
    assert values(pdf.make("", "", "", "[0:00] Hi"))["Title"] == "EarNotes"


def test_the_app_saves_only_pdf(tmp_path, monkeypatch):
    monkeypatch.setenv("EARNOTES_HOME", str(tmp_path / "home"))
    import app
    monkeypatch.setattr(app, "HOME", tmp_path / "home")
    monkeypatch.setattr(app, "SETTINGS", tmp_path / "home/settings.json")
    folder = tmp_path / "home/2026-12-26 10-05-00"
    folder.mkdir(parents=True)
    (folder / "summary.txt").write_text(SUMMARY, "utf-8")
    (folder / "transcript.txt").write_text(TRANSCRIPT, "utf-8")
    asked = {}
    monkeypatch.setattr(app.filedialog, "asksaveasfilename", lambda **more: asked.update(more) or str(tmp_path / asked["typed"]))
    root = tk.Tk()
    root.withdraw()
    try:
        window = app.App(root)
        window.list.selection_set(0)
        for typed, saved in (("talk.pdf", "talk.pdf"), ("other.txt", "other.txt.pdf")):
            asked["typed"] = typed
            window.save_as()
            assert asked["filetypes"] == [("PDF", "*.pdf")]
            boxes = values((tmp_path / saved).read_bytes())
            assert "Summary 1" in boxes and "Transcript 1" in boxes
            assert window.status.cget("text") == f"Saved as {saved}."
        assert sorted(one.name for one in tmp_path.iterdir() if one.is_file()) == ["other.txt.pdf", "talk.pdf"]
    finally:
        root.destroy()