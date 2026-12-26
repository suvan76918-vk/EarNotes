"""Gets captions or audio from a link, or audio from a file on the laptop. Also saves a recording as an MP3."""

import json
import re
import shutil
import tempfile
import wave
from pathlib import Path
from urllib.parse import urlsplit

import av
import numpy as np

import library
from transcribe import Cancelled, TranscribeError, clean, format_text

RATE = 16000


def add(folder, link="", file=""):
    """Prepare a folder for something to fetch. source.json lets an interrupted one be tried again."""
    folder = Path(folder)
    folder.mkdir(parents=True)
    (folder / "source.json").write_text(json.dumps({"link": link, "file": str(file)}), "utf-8")
    (folder / "name.txt").write_text(Path(file).stem if file else urlsplit(link).netloc.removeprefix("www."), "utf-8")


def check_link(link):
    """Return the cleaned link, or explain what is wrong with it."""
    link = link.strip()
    if link and "://" not in link:
        link = "https://" + link
    try:
        parts = urlsplit(link)
        host = parts.hostname or ""
    except ValueError:
        parts, host = None, ""
    if not parts or parts.scheme not in ("http", "https") or "." not in host or " " in link:
        raise TranscribeError("That does not look like a link. Copy it again from the podcast or video.")
    # Not byspotify.com: ordinary podcast files pass through it to count listeners.
    if host in ("spotify.link", "spotify.com") or host.endswith(".spotify.com"):
        raise TranscribeError("Spotify protects its audio, so links from it cannot be fetched. Look for the same episode on "
                              "YouTube or Apple Podcasts, or play it on this laptop and press Start listening.")
    return link


def fetch(folder, status=lambda text: None, cancelled=lambda: False):
    """Get the sound and save it as audio.wav."""
    folder = Path(folder)
    source = library.source(folder)
    if source.get("file"):
        path = Path(source["file"])
        if not path.exists():
            raise TranscribeError("The file is no longer where it was. Add it again.")
        convert(path, folder / "audio.wav", status, cancelled)
        return
    try:
        path, title = download(source["link"], folder, status, cancelled)
        if title and not (folder / "transcript.txt").exists():  # fetched again: keep the name it has now
            (folder / "name.txt").write_text(title, "utf-8")
        convert(path, folder / "audio.wav", status, cancelled)
    finally:
        for leftover in folder.glob("download.*"):
            leftover.unlink(missing_ok=True)


class Quiet:
    def debug(self, _): pass
    info = warning = error = debug


COMMON = {"noplaylist": True, "playlist_items": "1",  # a show's page means its newest episode
          "logger": Quiet(), "noprogress": True, "retries": 5, "socket_timeout": 30, "js_runtimes": {"deno": {}, "node": {}}}


def first_entry(info):
    while info and info.get("entries") is not None:
        info = next(iter(info["entries"]), None)
    return info or {}


def is_youtube(link):
    host = urlsplit(link).hostname or ""
    return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")


def pick_captions(info, language):
    """The captions in the language that is spoken. Automatic ones in other languages are only translations."""
    def same(code):
        return (code or "").split("-")[0] == language
    written = info.get("subtitles") or {}
    automatic = info.get("automatic_captions") or {}
    spoken = info.get("language")
    choices = [(written, code) for code in (language, *sorted(filter(same, written)))]
    if same(spoken) or not spoken:
        choices.append((automatic, language + "-orig"))
    if same(spoken):
        choices.append((automatic, language))
    for tracks, code in choices:
        for track in tracks.get(code) or []:
            if track.get("ext") == "json3" and track.get("url"):
                return track["url"]
    return ""


def caption_lines(data):
    """[(seconds, text)] without speaker arrows, music signs and notes such as [Applause]."""
    lines = []
    for event in data.get("events") or []:
        text = "".join(piece.get("utf8") or "" for piece in event.get("segs") or [])
        text = " ".join(clean(re.sub(r"\[[^\]]*\]|>>+|[♪♫]", " ", text.replace("\n", " "))).split())
        if text:
            lines.append(((event.get("tStartMs") or 0) / 1000, text))
    return lines


def captions(folder, language, status=lambda text: None, cancelled=lambda: False):
    """Write transcript.txt from YouTube's captions, without any audio. False means: listen to the audio instead."""
    folder = Path(folder)
    link = library.source(folder).get("link") or ""
    if not is_youtube(link):
        return False
    import yt_dlp
    status("Looking for captions…")
    try:
        with yt_dlp.YoutubeDL({**COMMON, "skip_download": True}) as loader:
            info = first_entry(loader.extract_info(link, download=False))
            url = "" if info.get("is_live") else pick_captions(info, language)
            if cancelled():
                raise Cancelled
            if not url:
                return False
            with loader.urlopen(url) as response:
                lines = caption_lines(json.loads(response.read()))
    except Cancelled:
        raise
    except Exception:
        return False  # no captions to be had: the audio is still there, and explains itself if it fails too
    if cancelled():
        raise Cancelled
    seconds = info.get("duration") or (lines[-1][0] if lines else 0)
    if sum(len(text.split()) for _, text in lines) < max(5, seconds / 60 * 20):
        return False  # only a few words, such as a title: not what was said
    title = " ".join(str(info.get("title") or "").split())[:150]
    if title and not (folder / "transcript.txt").exists():
        (folder / "name.txt").write_text(title, "utf-8")
    (folder / "transcript.txt").write_text(format_text(lines), "utf-8")
    library.set_length(folder, seconds)
    library.mark_captions(folder, True)
    return True


def download(link, folder, status, cancelled):
    import yt_dlp

    def progress(update):
        if cancelled():
            raise Cancelled
        total = update.get("total_bytes") or update.get("total_bytes_estimate")
        done = update.get("downloaded_bytes") or 0
        status(f"Downloading… {min(99, int(done / total * 100))}%" if total else f"Downloading… {done // 1_000_000} MB")

    def no_live(info, *, incomplete=False):
        return "live now" if info.get("is_live") else None

    options = {
        "format": "bestaudio[abr<=130]/bestaudio/best",  # speech does not need more
        "outtmpl": str(folder / "download.%(ext)s"),
        "match_filter": no_live, "progress_hooks": [progress], **COMMON,
    }
    status("Opening the link…")
    try:
        with yt_dlp.YoutubeDL(options) as loader:
            info = loader.extract_info(link)
    except yt_dlp.utils.DownloadError as error:
        if cancelled():
            raise Cancelled from None
        raise TranscribeError(explain(str(error))) from None
    info = first_entry(info)
    files = [path for path in folder.glob("download.*") if path.suffix not in (".part", ".ytdl")]
    if not files:
        live = info.get("is_live")
        raise TranscribeError("This is live right now. Use the link after it ends, or press Start listening." if live
                              else "No audio was found at this link.")
    title = info.get("title")
    if info.get("direct"):  # a bare audio file: its web address is no title, but it may carry one inside
        try:
            with av.open(str(files[0])) as media:
                title = media.metadata.get("title")
        except av.error.FFmpegError:
            title = None
    return files[0], " ".join(str(title or "").split())[:150]


def explain(message):
    text = message.casefold()
    if "drm" in text:
        return "This site protects its audio, so it cannot be fetched. Play it on this laptop and press Start listening."
    if any(word in text for word in ("sign in", "log in", "login", "private", "members", "cookies")):
        return "This link needs an account, so it cannot be fetched. Play it on this laptop and press Start listening."
    if any(word in text for word in ("getaddrinfo", "timed out", "connection", "unreachable", "resolve")):
        return "The site could not be reached. Check the link and the internet connection."
    if "unsupported url" in text or "no video formats" in text:
        return "No audio was found at this link. Open the episode itself and copy the link from there."
    if "404" in text or "unavailable" in text or "not available" in text:
        return "This episode or video is no longer available, or not in this country."
    return ("This link could not be fetched. The site may have changed: run 'Setup (run once)' again to update EarNotes, "
            "or play it on this laptop and press Start listening.")


def convert(path, target, status, cancelled):
    """Any common audio or video file to the 16 kHz mono sound the speech model reads."""
    temporary = target.with_suffix(".tmp")
    written = 0
    try:
        with av.open(str(path)) as media:
            if not media.streams.audio:
                raise TranscribeError("This file has no sound in it.")
            stream = media.streams.audio[0]
            total = media.duration / av.time_base if media.duration else 0
            resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            with wave.open(str(temporary), "wb") as out:
                out.setnchannels(1)
                out.setsampwidth(2)
                out.setframerate(RATE)

                def write(frames):
                    nonlocal written
                    for frame in frames:
                        data = frame.to_ndarray().astype(np.int16).tobytes()
                        out.writeframes(data)
                        written += len(data) // 2
                shown = -1
                for packet in media.demux(stream):
                    if cancelled():
                        raise Cancelled
                    try:
                        frames = packet.decode()
                    except av.error.InvalidDataError:
                        continue  # a damaged moment in the file: skip it, keep the rest
                    for frame in frames:
                        frame.pts = None
                        write(resampler.resample(frame))
                    percent = min(99, int(written / RATE / total * 100)) if total else 0
                    if percent != shown:
                        shown = percent
                        status(f"Preparing the audio… {percent}%")
                if written:
                    write(resampler.resample(None))
        if not written:
            raise TranscribeError("This file has no sound in it.")
        temporary.replace(target)
    except av.error.FFmpegError as error:
        raise TranscribeError("This file could not be read as audio or video.") from error
    finally:
        temporary.unlink(missing_ok=True)


def can_save_audio(folder):
    """Whether there is still sound to save or listen to: on this laptop, or behind the link."""
    source = library.source(folder)
    return bool((Path(folder) / "audio.wav").exists() or source.get("link") or source.get("file") and Path(source["file"]).exists())


def save_audio(folder, target, status=lambda text: None, cancelled=lambda: False):
    """Save the sound as an MP3. A link is fetched again, because audio.wav is only good enough for the speech model."""
    folder, target = Path(folder), Path(target)
    source = library.source(folder)
    with tempfile.TemporaryDirectory(prefix="EarNotes-", ignore_cleanup_errors=True) as place:
        place = Path(place)
        if source.get("link"):
            path, _ = download(source["link"], place, status, cancelled)
        elif source.get("file") and Path(source["file"]).exists():
            path = Path(source["file"])
        elif (folder / "audio.wav").exists():
            path = folder / "audio.wav"
        else:
            raise TranscribeError("The sound of this recording was removed after its notes were made, so it cannot be saved.")
        made = place / "made.mp3"
        to_mp3(path, made, library.title(folder), status, cancelled)
        shutil.copyfile(made, target)


def to_mp3(path, target, title, status, cancelled):
    try:
        with av.open(str(path)) as media, av.open(str(target), "w") as out:
            if not media.streams.audio:
                raise TranscribeError("This file has no sound in it.")
            sound = media.streams.audio[0]
            total = media.duration / av.time_base if media.duration else 0
            layout, rate = ("mono", 64000) if sound.codec_context.channels == 1 else ("stereo", 128000)
            out.metadata["title"] = title
            stream = out.add_stream("libmp3lame", rate=44100, layout=layout)
            stream.codec_context.bit_rate = rate
            resampler = av.AudioResampler(format="s16p", layout=layout, rate=44100, frame_size=1152)
            written, shown = 0, -1
            for packet in media.demux(sound):
                if cancelled():
                    raise Cancelled
                try:
                    frames = packet.decode()
                except av.error.InvalidDataError:
                    continue  # a damaged moment in the file: skip it, keep the rest
                for frame in frames:
                    frame.pts = None
                    for piece in resampler.resample(frame):
                        written += piece.samples
                        out.mux(stream.encode(piece))
                percent = min(99, int(written / 44100 / total * 100)) if total else 0
                if percent != shown:
                    shown = percent
                    status(f"Making the MP3… {percent}%")
            if written:
                for piece in resampler.resample(None):
                    out.mux(stream.encode(piece))
            out.mux(stream.encode(None))
        if not written:
            raise TranscribeError("This file has no sound in it.")
    except av.error.FFmpegError as error:
        raise TranscribeError("The MP3 could not be made from this sound.") from error
