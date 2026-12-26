import json
import wave

import numpy as np
import pytest

import importer as im
import library as lib
import reader as rd
import summarize as s
import transcribe as t
from recorder import RATE, Track, finalize


def write_wav(path, samples):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(samples.astype(np.int16).tobytes())


def noise(seconds, level=3000):
    return np.random.default_rng(1).integers(-level, level, int(seconds * RATE))


def test_split_lands_in_the_quiet_gap(tmp_path):
    audio = noise(65)
    audio[25 * RATE:26 * RATE] = 0
    write_wav(tmp_path / "a.wav", audio)
    points = t.split_points(tmp_path / "a.wav", 30)
    assert points[0] == 0 and points[-1] == len(audio)
    assert 25 * RATE <= points[1] <= 26 * RATE
    assert all(b - a <= 30 * RATE for a, b in zip(points, points[1:]))


def test_silence_is_filled_so_timestamps_hold(tmp_path):
    track = Track(tmp_path / "sound.pcm")
    track.drain(5.0)
    track.file.close()
    assert track.written == 5 * RATE


def test_stereo_48k_becomes_mono_16k(tmp_path):
    track = Track(tmp_path / "sound.pcm")
    track.use(48000, 2)
    for _ in range(10):
        track.callback(np.full(9600, 1000, np.int16).tobytes(), 0, None, 0)
    track.drain(1.0)
    track.file.close()
    assert abs(track.written - RATE) < 200


def test_finalize_mixes_lifts_quiet_sound_and_cleans_up(tmp_path):
    (tmp_path / "sound.pcm").write_bytes(noise(2, 500).astype(np.int16).tobytes())
    (tmp_path / "mic.pcm").write_bytes(noise(1, 500).astype(np.int16).tobytes())
    with wave.open(str(finalize(tmp_path)), "rb") as wav:
        assert wav.getnframes() == 2 * RATE
        assert np.abs(np.frombuffer(wav.readframes(2 * RATE), np.int16).astype(int)).max() > 5000
    assert not list(tmp_path.glob("*.pcm"))


def test_invented_phrases_are_dropped_only_when_unsure():
    assert t.invented(" Thank you.", 0.6)
    assert not t.invented("Thank you.", 0.01)
    assert not t.invented("తెలుగు", 0.6)


def test_an_interrupted_transcript_carries_on(tmp_path, monkeypatch):
    monkeypatch.setattr(t.split_points, "__defaults__", (30,))
    monkeypatch.setattr(t, "load_local", lambda status: "model")
    answers = [[(1.0, "first part")], t.Cancelled(), [(1.0, "second part")]]

    def heard(*_):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(t, "local", heard)
    write_wav(tmp_path / "audio.wav", noise(40))
    with pytest.raises(t.Cancelled):
        t.transcribe(tmp_path, "en")
    assert not (tmp_path / "transcript.txt").exists()
    text = t.transcribe(tmp_path, "en")
    assert "first part" in text and "second part" in text and not answers  # the first part was not done twice
    assert not (tmp_path / "parts.json").exists()


def test_summary_layout(tmp_path, monkeypatch):
    class Model:
        def __init__(self, *_): self.answers = ["- Training matters.", "It is about training."]
        def ask(self, *_): return self.answers.pop(0)
    monkeypatch.setattr(s, "Local", Model)
    (tmp_path / "transcript.txt").write_text("[00:00] " + "retail training matters " * 30, "utf-8")
    text = s.summarize(tmp_path)
    assert text == "SUMMARY\nIt is about training.\n\nKEY POINTS\n\n•  Training matters."
    assert (tmp_path / "summary.txt").read_text("utf-8") == text


def test_timestamps():
    assert t.stamp(75) == "01:15" and t.stamp(3725) == "1:02:05"


def test_parts_keep_their_times_and_lose_nothing():
    transcript = "\n\n".join(f"[{t.stamp(i * 30)}] " + f"word{i} " * 80 for i in range(60))
    parts = s.split_parts(transcript, 500)
    assert parts[0][0] == "00:00" and len(parts) > 5
    assert all(f"word{i} " in " ".join(text for _, text in parts) + " " for i in range(60))


def test_a_paragraph_split_by_the_user_keeps_its_time():
    long = "word " * 200
    parts = s.split_parts(f"[00:00] {long}\n\n[10:00] {long}\n\n\n\n{long}", 100)
    assert [at for at, _ in parts] == ["00:00", "10:00", "10:00"]


def test_bullets_accept_any_list_style_and_drop_chatter():
    assert s.bullets("Here are the points:\n- One.\n* **Two.**\n3. Three. - Four.\n- one.") == ["One.", "Two.", "Three.", "Four."]


def test_short_recording_is_not_summarised(tmp_path):
    (tmp_path / "transcript.txt").write_text("[00:00] hello", "utf-8")
    assert "too short" in s.summarize(tmp_path)


def test_overview_is_written_without_figures_when_possible():
    assert s.for_overview(["Up 14%.", "Greet people.", "Ask first."]) == ["Greet people.", "Ask first."]
    assert s.for_overview(["Up 14%.", "Greet people."]) == ["Up 14%.", "Greet people."]


def test_links_are_checked():
    assert im.check_link(" youtube.com/watch?v=x ") == "https://youtube.com/watch?v=x"
    for bad in ("", "hello there", "file:///C:/secret.txt", "http://", "http://[bad"):
        with pytest.raises(t.TranscribeError, match="link"):
            im.check_link(bad)
    with pytest.raises(t.TranscribeError, match="Spotify"):
        im.check_link("https://open.spotify.com/episode/1")
    assert im.check_link("https://prfx.byspotify.com/e/show/episode.mp3")


def test_file_becomes_a_recording(tmp_path):
    source = tmp_path / "My talk.wav"
    with wave.open(str(source), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(44100)
        wav.writeframes(np.full(44100 * 2 * 3, 900, np.int16).tobytes())
    im.add(tmp_path / "r", file=source)
    im.fetch(tmp_path / "r")
    with wave.open(str(tmp_path / "r/audio.wav"), "rb") as wav:
        assert wav.getframerate() == RATE and wav.getnchannels() == 1 and abs(wav.getnframes() - 3 * RATE) < 100
    assert (tmp_path / "r/name.txt").read_text("utf-8") == "My talk"
    assert source.exists()


def test_unreadable_file_is_explained(tmp_path):
    (tmp_path / "notes.mp3").write_text("not audio at all", "utf-8")
    im.add(tmp_path / "r", file=tmp_path / "notes.mp3")
    with pytest.raises(t.TranscribeError, match="could not be read"):
        im.fetch(tmp_path / "r")
    assert not list((tmp_path / "r").glob("audio.*"))


def test_overview_is_short_and_never_cut_mid_sentence():
    assert s.short("It covers:\n- One.\n- Two.\n- Three and th") == "It covers: One. Two."
    assert s.short("No full stop") == "No full stop"


def recording(home, stamp, transcript="", summary="", name=""):
    folder = home / stamp
    folder.mkdir()
    (folder / "audio.wav").write_bytes(bytes(32000 * 120))
    for file, text in (("transcript.txt", transcript), ("summary.txt", summary), ("name.txt", name)):
        if text:
            (folder / file).write_text(text, "utf-8")
    return folder


def test_names(tmp_path):
    folder = recording(tmp_path, "2026-12-25 22-05-00")
    assert lib.title(folder) == "25 Dec 2026, 10:05 PM" and lib.details(folder).endswith("2 min")
    lib.rename(folder, "  Retail \n training ")
    assert lib.title(folder) == "Retail training"
    lib.rename(folder, " ")
    assert lib.title(folder) == "25 Dec 2026, 10:05 PM"


def test_corrections_keep_the_first_version(tmp_path):
    folder = recording(tmp_path, "2026-12-25 22-05-00", "[00:00] I met Rahool", "SUMMARY\nAbout Rahool")
    lib.save_edit(folder, "transcript", "[00:00] I met Rahool")
    assert not lib.edited(folder, "transcript")  # nothing was changed
    lib.save_edit(folder, "transcript", "[00:00] I met Rahul")
    lib.save_edit(folder, "transcript", "[00:00] I met Rahul.\n\nతెలుగు 🙂")
    assert lib.read(folder / "transcript.txt") == "[00:00] I met Rahul.\n\nతెలుగు 🙂"
    assert lib.edited(folder, "transcript") and not lib.edited(folder, "summary") and lib.details(folder).endswith("edited")
    assert lib.matches(folder, "rahul")
    lib.undo_edits(folder, "transcript")
    assert lib.read(folder / "transcript.txt") == "[00:00] I met Rahool" and not lib.edited(folder, "transcript")
    lib.save_edit(folder, "summary", "Better")
    lib.save_edit(folder, "summary", "SUMMARY\nAbout Rahool")  # typed back by hand
    assert not lib.edited(folder, "summary") and not list(folder.glob("*.new.txt"))


def test_a_failed_save_keeps_the_old_text(tmp_path):
    folder = recording(tmp_path, "2026-12-25 22-05-00", "old words")
    (folder / "transcript.new.txt").mkdir()  # stands in for a disk that cannot be written
    with pytest.raises(OSError):
        lib.save_edit(folder, "transcript", "new words")
    assert lib.read(folder / "transcript.txt") == "old words" and not lib.edited(folder, "transcript")


def test_search_needs_every_word_anywhere(tmp_path):
    folder = recording(tmp_path, "2026-12-25 22-05-00", "Watch three Sales a day", "About managers", "Shop floor")
    assert all(lib.matches(folder, q) for q in ("", "sales", "SHOP managers", "25 dec", "three  floor"))
    assert not lib.matches(folder, "sales podcast")
    (folder / "transcript.txt").write_text("A longer podcast about sales", "utf-8")
    assert lib.matches(folder, "sales podcast")


def test_only_a_recording_can_be_deleted(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    for wrong in (home, tmp_path, home / "a" / "b", home / ".." / "other"):
        with pytest.raises(ValueError):
            lib.recycle(wrong, home)
    assert home.exists()


def test_reading_skips_times_and_keeps_positions():
    text = ("SUMMARY\nIt covers sales.\n\nKEY POINTS\n\nFrom 02:15\n•  Sales rose 14.5% by 10:30 today. Ask first!\n\n"
            "[1:02:05] From 9 to 5 we work. Dr")
    parts = rd.sentences(text)
    assert [words for _, _, words in parts] == ["Summary", "It covers sales.", "Key points", "Sales rose 14.5% by 10:30 today.",
                                                "Ask first!", "From 9 to 5 we work.", "Dr"]
    assert all(words.casefold() in text[start:end].casefold() for start, end, words in parts)


def test_reading_long_speech_without_full_stops_loses_nothing():
    text = "[00:00] " + " ".join(f"word{i}" for i in range(400))
    parts = rd.sentences(text)
    assert " ".join(words for _, _, words in parts) == text[8:]
    assert all(end - start <= rd.LONGEST for start, end, _ in parts)
    assert rd.sentences("[00:00]\n\n --- ") == []


def test_file_names_are_safe():
    assert lib.file_name('25 Dec 2026, 10:05 PM - what? a/b') == "25 Dec 2026, 10 05 PM - what a b"
    assert lib.file_name("???") == "EarNotes"


def track(url):
    return [{"ext": "vtt", "url": "no"}, {"ext": "json3", "url": url}]


def test_captions_are_only_used_in_the_spoken_language():
    auto = {"en": track("translated"), "en-orig": track("heard"), "hi-orig": track("hindi")}
    assert im.pick_captions({"language": "en-US", "automatic_captions": auto}, "en") == "heard"
    assert im.pick_captions({"language": "en", "automatic_captions": {"en": track("plain")}}, "en") == "plain"
    assert im.pick_captions({"language": "hi", "automatic_captions": auto}, "en") == ""
    assert im.pick_captions({"language": None, "automatic_captions": {"en": track("unsure")}}, "en") == ""
    assert im.pick_captions({"language": "en", "subtitles": {"en-GB": track("written")}, "automatic_captions": auto}, "en") == "written"
    assert im.pick_captions({}, "en") == ""


def test_caption_lines_are_clean():
    data = {"events": [{"tStartMs": 0}, {"tStartMs": 1500, "segs": [{"utf8": ">> Hello"}, {"utf8": "\nthere"}]},
                       {"tStartMs": 2000, "segs": [{"utf8": "\n"}]}, {"tStartMs": 3000, "segs": [{"utf8": "[Applause] ♪"}]},
                       {"tStartMs": 65000, "segs": [{"utf8": "5 > 3 [clears throat] yes"}]}]}
    assert im.caption_lines(data) == [(1.5, "Hello there"), (65.0, "5 > 3 yes")]


def test_only_youtube_links_look_for_captions(tmp_path):
    assert all(map(im.is_youtube, ("https://youtu.be/x", "https://www.youtube.com/watch?v=x", "https://m.youtube.com/x")))
    assert not any(map(im.is_youtube, ("https://notyoutube.com/x", "https://youtube.com.evil.org/x")))
    im.add(tmp_path / "r", link="https://example.com/a.mp3")
    assert im.captions(tmp_path / "r", "en") is False


@pytest.fixture
def youtube(monkeypatch):
    """A stand-in for yt_dlp that serves one video's captions."""
    import io
    import yt_dlp
    video = {"title": "A  talk", "duration": 60, "language": "en", "automatic_captions": {"en-orig": track("u")}, "words": 40}

    class Fake:
        def __init__(self, _options): pass
        def __enter__(self): return self
        def __exit__(self, *_): pass

        def extract_info(self, _link, download):
            assert download is False
            if video.get("broken"):
                raise yt_dlp.utils.DownloadError("no")
            return video

        def urlopen(self, _url):
            return io.BytesIO(json.dumps({"events": [{"tStartMs": 2000, "segs": [{"utf8": "word " * video["words"]}]}]}).encode())
    monkeypatch.setattr(yt_dlp, "YoutubeDL", Fake)
    return video


def test_captions_become_a_transcript_without_audio(tmp_path, youtube):
    folder = tmp_path / "2026-12-26 10-00-00"
    im.add(folder, link="https://youtu.be/x")
    assert im.captions(folder, "en") is True
    assert (folder / "transcript.txt").read_text("utf-8").startswith("[00:02] word word")
    assert lib.title(folder) == "A talk" and lib.details(folder).endswith("1 min  ·  captions")
    assert not (folder / "audio.wav").exists()
    lib.rename(folder, "My name")
    assert im.captions(folder, "en") and lib.title(folder) == "My name"  # doing it again keeps a chosen name
    lib.mark_captions(folder, False)
    assert "captions" not in lib.details(folder) and lib.source(folder)["link"] == "https://youtu.be/x"


@pytest.mark.parametrize("change", [{"broken": True}, {"is_live": True}, {"language": "hi"}, {"words": 3}])
def test_without_good_captions_the_audio_is_used(tmp_path, youtube, change):
    youtube.update(change)
    im.add(tmp_path / "r", link="https://youtu.be/x")
    assert im.captions(tmp_path / "r", "en") is False
    assert not (tmp_path / "r/transcript.txt").exists()


def test_looking_for_captions_can_be_cancelled(tmp_path, youtube):
    im.add(tmp_path / "r", link="https://youtu.be/x")
    with pytest.raises(t.Cancelled):
        im.captions(tmp_path / "r", "en", cancelled=lambda: True)


def test_sound_is_removed_only_when_the_notes_are_ready(tmp_path):
    for number, (words, summary) in enumerate((("", ""), ("said", ""), ("", "summary"))):
        folder = recording(tmp_path, f"2026-12-25 22-05-0{number}", words, summary)
        assert not lib.remove_sound(folder) and (folder / "audio.wav").exists()
    folder = recording(tmp_path, "2026-12-25 22-06-00", "said", "summary")
    before = lib.details(folder)
    with open(folder / "audio.wav", "rb"):  # being played
        assert not lib.remove_sound(folder)
    assert lib.remove_sound(folder) and not (folder / "audio.wav").exists()
    assert lib.details(folder) == before and before.endswith("2 min")
    assert not im.can_save_audio(folder)
    with pytest.raises(t.TranscribeError, match="removed"):
        im.save_audio(folder, tmp_path / "x.mp3")
    assert not (tmp_path / "x.mp3").exists()


def test_a_recording_is_saved_as_mp3(tmp_path):
    import av
    folder = tmp_path / "r"
    folder.mkdir()
    lib.rename(folder, "తెలుగు talk")
    write_wav(folder / "audio.wav", noise(5))
    im.save_audio(folder, tmp_path / "out.mp3")
    with av.open(str(tmp_path / "out.mp3")) as media:
        assert media.metadata["title"] == "తెలుగు talk"
        assert abs(sum(f.samples / f.sample_rate for f in media.decode(audio=0)) - 5) < 0.1
    (tmp_path / "out.mp3").write_bytes(b"old")
    with pytest.raises(t.Cancelled):
        im.save_audio(folder, tmp_path / "out.mp3", cancelled=lambda: True)
    assert (tmp_path / "out.mp3").read_bytes() == b"old"  # cancelling never harms a file already there
