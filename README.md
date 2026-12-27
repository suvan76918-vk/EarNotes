<p align="center">
  <img src="logo/app-icon/earnotes-icon-256.png" width="120" alt="EarNotes logo: an ear shaped like the letter e">
</p>
<h1 align="center">EarNotes</h1>
<p align="center">Writes down what you listen to on your laptop, even through earphones.<br>
You get a transcript, a short summary and the key points.</p>
<p align="center">
  <a href="https://github.com/suvan76918-vk/EarNotes/releases/latest/download/EarNotes-Setup.exe"><b>Download EarNotes for Windows</b></a>
</p>

![The EarNotes window with a recording's summary](docs/earnotes.png)

## Install
You need 64-bit Windows 10 or 11 and 3 GB of free space. No password is needed.

1. Download **EarNotes-Setup.exe** with the link above and open it.
2. Windows may say "Windows protected your PC", because this free app has no paid signature. Choose **More info**, then
   **Run anyway**.
3. Press **Install**. It downloads about 1.6 GB of speech and summary models, once. If the internet drops, press **Try again** and
   it carries on where it stopped.
4. EarNotes opens by itself when it is ready. After that, use its icon on the desktop or in the Start menu. To keep it on the taskbar,
   right-click it there and choose **Pin to taskbar**.

To remove it, use **Installed apps** in Windows' settings. Your recordings are kept.

**Updates:** EarNotes updates itself. It downloads a new version while it is open, and installs it when you close EarNotes or when
nobody has used the laptop for a few minutes, never during a recording. To have it at once, press **Update** at the bottom of the
window. Versions before 1.4.0 update only with that button.

## Use
1. Press **Start listening**, then play the podcast, video or call.
2. Press **Stop**. The transcript, then the summary with key points, appear by themselves.

Or press **Add link or file** and paste the link of one episode or video, or choose audio or video files. YouTube, Apple
Podcasts and most podcast websites work. Spotify links do not: play the episode and record it instead.

For YouTube, EarNotes uses the video's captions when it has them, so no audio is downloaded. Otherwise it listens to the
audio. If captions are poor, press **Redo** and choose Yes to listen instead.

**Save audio (MP3)** saves the sound as a normal audio file wherever you choose. Links are downloaded again for this. Only
save audio you own or have permission to download.

When the notes are ready, EarNotes removes its own copy of the sound to save space. Turn on **Keep audio after the notes**
before a recording if you want to keep it. Without the sound, a recording's transcript cannot be made again. MP3s you
saved and your own files are never touched.

**Read aloud** reads the summary or transcript with the voices built into Windows, offline, without the timestamps. Mark
some text first to hear only that part.

**Save as PDF** saves the summary, key points and transcript together as one PDF, in any folder. You can correct it later: open it in
Microsoft Edge, Chrome or another PDF reader, click in the text, type, and save.

**Edit** lets you correct the transcript or summary; press **Save** when done. **Undo edits** brings back the first version.
After correcting a transcript, press **Redo** and choose Yes to write the summary again from your corrections. In a
summary, points with a figure are the speaker's exact words in quotation marks; the others are written by a small model and can be
wrong.

Search looks through names, summaries and transcripts. Rename and Delete are under the list; deleted recordings go to the
Recycle Bin.

For calls, turn on **Also record my voice**, and tell the other people you are recording.

English only for now. See [FEATURES.md](FEATURES.md) for what is tested and what is not.

## Privacy
Recordings, transcripts and summaries are made and kept on your laptop, in `C:\Users\<you>\EarNotes`. EarNotes uses the internet
only for links you add, for the models during setup, and to ask GitHub for the newest version number when it opens.

If something goes wrong, look at `log.txt` in that folder.

## For developers
- `recorder.py` captures sound, `transcribe.py` makes text, `summarize.py` makes the notes and `facts.py` checks their figures,
  `reader.py` reads aloud, `pdf.py` writes the PDF, `library.py` names, searches and deletes,
  `importer.py` fetches captions, links and files and makes MP3s,
  `update.py` installs new versions, `app.py` is the window, `look.py` draws it and `motion.py` moves it.
- To run it without the installer: install [uv](https://docs.astral.sh/uv/), open `Setup (run once).cmd`, then `EarNotes.cmd`.
  If links stop working, open that setup again: it updates yt-dlp, which sites break now and then.
- Tests: `%LOCALAPPDATA%\EarNotes\venv\Scripts\python.exe -m pytest` (needs `pytest`).
- `installer\EarNotes.cs` is EarNotes.exe, which runs the app under its own name and logo instead of Python's.
- Installer: `...\python.exe installer\build.py <work folder>`. New version for everyone: `installer\publish.py`.

## Licence
EarNotes is free software under the [GNU General Public License, version 3](LICENSE). The parts it is built from are listed in
[THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
