"""EarNotes: press Start, listen through earphones, press Stop, read the summary and transcript."""

import ctypes
import json
import os
import queue
import sys
import threading
import traceback
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

import importer
import library
import look
import motion
import pdf
import reader
import summarize
import transcribe
import update
from recorder import Recorder, RecorderError, finalize

HOME = Path(os.environ.get("EARNOTES_HOME", Path.home() / "EarNotes"))  # outside OneDrive: recordings stay private
SETTINGS = HOME / "settings.json"
ALONE = 180  # seconds without anyone at the laptop before an update may close and open the window
LANGUAGE = "en"  # Telugu, then Hindi, come next, one at a time
READY, HINT = "Ready when you are", "Records what plays in your earphones or speakers."


def load_settings():
    try:
        settings = json.loads(SETTINGS.read_text("utf-8"))
    except (OSError, ValueError):
        settings = {}
    settings = settings if isinstance(settings, dict) else {}
    settings.pop("engine", None)  # older versions could also work online
    settings["mic"] = settings.get("mic") is True
    settings["keep_audio"] = settings.get("keep_audio") is True
    if settings.get("speed") not in reader.SPEEDS:
        settings["speed"] = "1x"
    for name in ("voice", "save_to", "save_audio_to"):
        if not isinstance(settings.get(name), str):
            settings[name] = ""
    return settings


def keep_awake(on):
    """Stop Windows from sleeping while recording or writing notes. The screen may still turn off."""
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)


class LastInput(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]


def untouched():
    """Seconds since anyone used the mouse or keyboard of this laptop."""
    last = LastInput(ctypes.sizeof(LastInput))
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
        return 0
    return ctypes.c_uint(ctypes.windll.kernel32.GetTickCount() - last.time).value / 1000


def already_open():
    """True if EarNotes is running; brings its window forward. A second copy could disturb a recording."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW(None, False, "EarNotes-" + str(HOME).casefold().replace("\\", "/"))
    if ctypes.get_last_error() != 183:
        return False
    user = ctypes.windll.user32
    user.FindWindowW.restype = ctypes.c_void_p
    window = ctypes.c_void_p(user.FindWindowW(None, "EarNotes"))
    if window:
        user.ShowWindow(window, 9)
        user.SetForegroundWindow(window)
    return True


def new_folder():
    """A folder named after the time. Several added in one second move to the next free one."""
    when = datetime.now()
    while (folder := HOME / when.strftime("%Y-%m-%d %H-%M-%S")).exists():
        when += timedelta(seconds=1)
    return folder


class App:
    def __init__(self, root):
        self.root = root
        self.recorder = None
        self.storing = False      # a stopped recording is being finished
        self.busy = None          # folder whose notes are being written
        self.waiting = []         # recordings finished meanwhile
        self.problems = {}        # folder -> why its notes failed
        self.awake = False
        self.reader = None
        self.read_from = None     # (folder, summary or transcript, where the read text starts)
        self.editing = None       # (folder, summary or transcript) being corrected
        self.cancel = threading.Event()
        self.saving = None        # set this event to stop the MP3 being saved
        self.saver = None
        self.events = queue.Queue()
        self.folders = []
        self.settings = load_settings()
        HOME.mkdir(parents=True, exist_ok=True)
        root.title("EarNotes")
        root.configure(bg=look.BLACK)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.build()
        root.update_idletasks()
        root.minsize(self.glass.px(940), self.glass.px(580))
        look.dark_title(root)
        self.rescue()
        self.refresh()
        self.tick()

    def build(self):
        look.styles(self.root)
        glass = self.glass = look.Glass(self.root, 196, self.arrange, still=lambda: bool(self.busy or self.saving))
        glass.pack(fill="both", expand=True)

        self.name = look.Logo(glass, 124)
        self.clock = look.Words(glass, READY, ("Segoe UI Light", 28))
        self.hint = look.Words(glass, HINT, colour=look.SOFT)
        self.meter = look.Meter(glass)
        self.button = look.Button(glass, "Start listening", self.toggle, "white", ("Segoe UI Semibold", 13), 52, 28)
        self.add_button = look.Button(glass, "Add link or file", self.open_add, "solid", ("Segoe UI Semibold", 11), 52, 22)
        self.mic = tk.BooleanVar(value=self.settings["mic"])
        self.mic_box = look.Switch(glass, "Also record my voice (for calls)", self.mic, self.save)
        self.keep = tk.BooleanVar(value=self.settings["keep_audio"])
        self.keep_box = look.Switch(glass, "Keep audio after the notes", self.keep, self.save)

        self.heading = look.Words(glass, "Recordings", ("Segoe UI Semibold", 11))
        self.search_label = look.Words(glass, "Search", colour=look.MUTED)
        self.search = tk.StringVar()
        self.search_box = look.entry(glass, textvariable=self.search)
        self.search_box.bind("<Escape>", lambda _event: self.search.set(""))
        self.search_timer = None
        self.search.trace_add("write", lambda *_: self.search_soon())
        self.list = look.Rows(glass)
        self.list.bind("<<ListboxSelect>>", lambda _event: self.show())
        self.list.bind("<Double-Button-1>", lambda event: self.list.identify_row(event.y) and self.rename())
        self.list.bind("<F2>", lambda _event: self.rename())
        self.list.bind("<Delete>", lambda _event: self.delete())
        self.list_scroll = ttk.Scrollbar(glass, command=self.list.yview)
        self.list.configure(yscrollcommand=self.list_scroll.set)
        self.rename_button = look.Button(glass, "Rename", self.rename)
        self.delete_button = look.Button(glass, "Delete", self.delete)
        self.sound_button = look.Button(glass, "Save audio (MP3)", self.save_sound, "glass")

        self.view = tk.StringVar(value="summary")
        self.views = [look.Pick(glass, label, self.view, value, self.show)
                      for value, label in (("summary", "Summary"), ("transcript", "Transcript"))]
        self.edit_button = look.Button(glass, "Edit", self.edit_or_save)
        self.undo_button = look.Button(glass, "Undo edits", self.undo_or_cancel)
        self.action = look.Button(glass, "Make notes", self.notes_or_cancel, "glass")
        self.save_button = look.Button(glass, "Save as PDF…", self.save_as)
        self.copy_button = look.Button(glass, "Copy", self.copy)
        self.speed = tk.StringVar(value=self.settings["speed"])
        self.voice = tk.StringVar(value=self.settings["voice"])
        try:
            voices = reader.voice_names()
        except Exception:
            traceback.print_exc()
            voices = []
        if self.voice.get() not in voices:
            self.voice.set("Zira" if "Zira" in voices else voices[0] if voices else "")
        self.details = look.Words(glass, colour=look.MUTED, fit=True)
        self.read_button = look.Button(glass, "Read aloud", self.read_or_stop, "glass")
        self.pause_button = look.Button(glass, "Pause", self.pause_reading)
        self.pause_button.configure(state="disabled")
        self.voice_box = look.Choice(glass, self.voice, voices, self.reading_changed)
        self.speed_box = look.Choice(glass, self.speed, list(reader.SPEEDS), self.reading_changed)

        self.scroll = ttk.Scrollbar(glass)
        self.text = tk.Text(glass, wrap="word", relief="flat", bd=0, bg=look.WELL, fg=look.INK, font=("Segoe UI", 11),
                            padx=glass.px(14), pady=glass.px(8), spacing2=4, highlightthickness=0, insertbackground=look.INK,
                            selectbackground="#5B3AA8", selectforeground="white", inactiveselectbackground="#46307A",
                            yscrollcommand=self.scroll.set, state="disabled", width=10, height=5)
        self.scroll.configure(command=self.text.yview)
        motion.Wheel(self.text, 40, "pixels")  # as far as Windows' own scrolling
        motion.Wheel(self.list, 3, "units")
        self.text.tag_configure("title", font=("Segoe UI Semibold", 9), foreground=look.CORAL, spacing3=glass.px(4))
        self.text.tag_configure("time", foreground=look.MUTED)
        self.text.tag_configure("found", background="#FF9E6B", foreground=look.DARK)
        self.text.tag_configure("reading", background="#4A2F86", foreground="white")
        self.text.tag_raise("sel")
        self.text.bind("<Control-s>", lambda _event: self.editing and self.finish_edit())
        self.status = look.Words(glass, colour=look.SOFT, fit=True)
        self.open_button = look.Button(glass, "Open folder", self.open_folder)
        self.update_button = look.Button(glass, "Update EarNotes", self.get_update, "glass")
        self.update_button.show(False)
        self.newer = None         # the version that can be installed
        self.setup = None         # its setup file, when it has arrived
        self.fetching = False
        self.asked = False        # the person pressed Update and is waiting for it
        if update.installed():
            update.tidy()
            threading.Thread(target=lambda: self.events.put(("newer", None, update.look_for())), daemon=True).start()

    def arrange(self, width, height):
        """Where everything goes, for this window size."""
        px = self.glass.px
        side, gap = px(28), px(16)
        end = width - side
        # The top: what is happening now, and the main button.
        x = self.add_button.at(end - self.add_button.needs(), px(38)) - self.add_button.needs() - px(10)
        x -= self.button.needs()
        self.button.at(x, px(38))
        room = x - side - gap
        self.name.at(side + px(2), px(18))
        self.clock.at(side, px(40))
        self.hint.at(side + px(2), px(94), room)
        self.meter.at(side + px(2), px(136), min(room, px(380)))
        x = self.mic_box.at(side, px(152)) + px(28)
        self.keep_box.at(x, px(152))
        # Two glass cards.
        top, bottom, inner = px(196), height - px(44), px(14)
        left = (side, top, px(248), bottom - top)
        right = (side + left[2] + gap, top, end - side - left[2] - gap, bottom - top)
        self.heading.at(left[0] + px(18), top + px(16))
        find = (left[0] + inner, top + px(46), left[2] - 2 * inner, px(34))
        self.search_label.at(find[0] + px(12), find[1] + px(17), anchor="w")
        self.search_box.place(x=find[0] + px(64), y=find[1] + px(5), width=find[2] - px(76), height=px(24))
        y = bottom - inner - self.sound_button.height
        self.sound_button.at(left[0] + inner, y, find[2])
        y -= self.rename_button.height + px(6)
        half = find[2] // 2
        self.rename_button.at(left[0] + inner, y, half)
        self.delete_button.at(left[0] + inner + half, y, find[2] - half)
        rows = (find[0], find[1] + find[3] + px(8), find[2], max(px(40), y - px(8) - find[1] - find[3] - px(8)))
        self.list.place(x=rows[0] + px(6), y=rows[1] + px(6), width=rows[2] - px(22), height=rows[3] - px(12))
        self.list_scroll.place(x=rows[0] + rows[2] - px(13), y=rows[1] + px(8), width=px(8), height=rows[3] - px(16))
        # The notes.
        x, y = right[0] + inner, top + inner
        for button in self.views:
            x = button.at(x, y) + px(2)
        x += px(10)
        for button in (self.edit_button, self.undo_button):
            x = button.at(x, y) + px(2) if button.shown else x
        x = right[0] + right[2] - inner
        for button in (self.copy_button, self.save_button, self.action):
            x -= button.needs()
            button.at(x, y)
            x -= px(2)
        y += px(40)
        x = right[0] + right[2] - inner
        for button in (self.speed_box, self.voice_box, self.pause_button, self.read_button):
            x -= button.needs()
            button.at(x, y)
            x -= px(6)
        self.details.at(right[0] + inner + px(4), y + px(16), x - right[0] - inner - px(8), "w")
        y += px(42)
        page = (right[0] + inner, y, right[2] - 2 * inner, max(px(60), bottom - inner - y))
        self.text.place(x=page[0] + px(8), y=page[1] + px(8), width=page[2] - px(28), height=page[3] - px(16))
        self.scroll.place(x=page[0] + page[2] - px(15), y=page[1] + px(10), width=px(8), height=page[3] - px(20))
        x = end - self.open_button.needs()
        self.open_button.at(x, bottom + px(6))
        if self.update_button.shown:
            x -= self.update_button.needs() + px(6)
            self.update_button.at(x, bottom + px(6))
        self.status.at(side + px(2), bottom + px(22), x - side - gap, "w")
        return [left, right], [find, rows, page]

    # ---- recording -------------------------------------------------------

    def toggle(self):
        if self.recorder:
            self.stop()
            return
        self.stop_reading()  # or the recording would contain the reading voice
        folder = new_folder()
        recorder = Recorder(folder, self.mic.get())
        try:
            recorder.start()
        except RecorderError as error:
            messagebox.showerror("EarNotes", str(error))
            return
        self.recorder = recorder
        self.button.configure(text="Stop", kind="red")
        self.mic_box.state(["disabled"])

    def stop(self):
        recorder, self.recorder, self.storing = self.recorder, None, True
        heard = recorder.heard or recorder.microphone
        self.button.configure(text="Saving…", state="disabled")

        def work():
            try:
                recorder.stop()
                self.events.put(("recorded", recorder.folder, heard))
            except Exception as error:
                self.events.put(("save_failed", recorder.folder, str(error)))
        threading.Thread(target=work, daemon=True).start()

    def rescue(self):
        """Finish recordings that were cut short by a crash or shutdown, and clear links that failed."""
        for path in HOME.glob("*/failed"):
            if (path.parent / "transcript.txt").exists():
                path.unlink(missing_ok=True)  # only fetching it again failed: its notes are still good
            elif not (path.parent / "audio.wav").exists():
                for name in ("failed", "source.json", "name.txt"):
                    (path.parent / name).unlink(missing_ok=True)
                try:
                    path.parent.rmdir()
                except OSError:
                    pass  # something else is in there: leave it alone
        for path in HOME.glob("*/sound.pcm"):
            try:
                finalize(path.parent)
            except (OSError, ValueError):
                traceback.print_exc()  # kept on disk; tried again next time

    # ---- notes -----------------------------------------------------------

    def notes_or_cancel(self):
        if self.busy:
            self.cancel.set()
            self.waiting.clear()
            self.status.configure(text="Stopping…")
        elif (folder := self.selected()) and self.finish_edit():
            if all((folder / name).exists() for name in ("transcript.txt", "summary.txt")):
                self.redo(folder)
            else:
                self.begin(folder)

    def redo(self, folder):
        """Both notes exist. Ask first when corrections would be lost, or when the transcript came from captions or its
        sound is gone."""
        listen = only_summary = False
        lost = "\n\nYour corrections to the summary will be replaced." if library.edited(folder, "summary") else ""
        if library.edited(folder, "transcript") and importer.can_save_audio(folder):
            answer = messagebox.askyesnocancel("Redo", "You corrected this transcript.\n\n"
                                               "Yes: keep your corrections and only write the summary again.\n"
                                               "No: listen again and replace the transcript, losing your corrections." + lost)
            if answer is None:
                return
            only_summary, listen = answer, not answer
        elif library.source(folder).get("captions"):
            answer = messagebox.askyesnocancel("Redo", "This transcript came from YouTube's captions.\n\n"
                                               "Yes: listen to the audio and write a new transcript and summary. This takes longer.\n"
                                               "No: keep the transcript and only write the summary again." + lost)
            if answer is None:
                return
            listen, only_summary = answer, not answer
        elif not importer.can_save_audio(folder):
            if not messagebox.askyesno("Redo", "The sound was removed after the notes were made, so the transcript cannot be "
                                               "made again.\n\nWrite only the summary again?" + lost):
                return
            only_summary = True
        elif lost and not messagebox.askokcancel("Redo", "Make the notes again?" + lost):
            return
        if not self.busy:  # the next one in line may have started while the question was open
            self.begin(folder, listen, only_summary)

    def begin(self, folder, listen=False, only_summary=False):
        """listen: use the audio even if there are captions."""
        self.busy = folder
        self.problems.pop(folder, None)
        self.cancel.clear()
        self.action.configure(text="Cancel")
        self.show()
        # Only the summary missing? Keep the transcript.
        only_summary = only_summary or (folder / "transcript.txt").exists() and not (folder / "summary.txt").exists()

        def report(text):
            self.events.put(("status", folder, text))

        def work():
            try:
                captions = False
                if not only_summary and not (folder / "audio.wav").exists():
                    (folder / "failed").unlink(missing_ok=True)
                    try:
                        captions = not listen and importer.captions(folder, LANGUAGE, report, self.cancel.is_set)
                        if not captions:
                            importer.fetch(folder, report, self.cancel.is_set)
                    except Exception:
                        (folder / "failed").touch()
                        raise
                    self.events.put(("fetched", folder, ""))
                if not only_summary:
                    if not captions:
                        transcribe.transcribe(folder, LANGUAGE, report, self.cancel.is_set)
                        library.mark_captions(folder, False)
                    (folder / "summary.txt").unlink(missing_ok=True)  # it described the old transcript
                    library.forget_edits(folder, "transcript")
                    self.events.put(("transcript", folder, ""))
                summarize.summarize(folder, report, self.cancel.is_set)
                library.forget_edits(folder, "summary")
                removed = not self.settings["keep_audio"] and library.remove_sound(folder)
                self.events.put(("done", folder, "Notes ready." + (" The sound was removed to save space." if removed else "")))
            except transcribe.Cancelled:
                self.events.put(("done", folder, "Cancelled. Finished parts are kept."))
            except transcribe.TranscribeError as error:
                self.events.put(("problem", folder, str(error)))
            except Exception as error:
                traceback.print_exc()
                hint = " Close some programs to free memory, then try again." if "alloc" in str(error).lower() else ""
                self.events.put(("problem", folder, f"Something went wrong: {error}.{hint}"))
        threading.Thread(target=work, daemon=True).start()

    # ---- screen ----------------------------------------------------------

    def tick(self):
        while True:
            try:
                kind, folder, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "status":
                if not self.saving:  # one message at a time
                    self.status.configure(text=value)
            elif kind == "saving":
                self.status.configure(text=value)
            elif kind in ("saved", "not_saved"):
                self.saving = None
                self.sound_button.configure(text="Save audio (MP3)")
                self.status.configure(text=value if kind == "saved" else "The audio was not saved.")
                if kind == "not_saved":
                    problem = value  # shown after this round, so the window keeps working behind it
                    self.root.after_idle(lambda: messagebox.showerror("EarNotes", problem))
            elif kind == "newer":
                self.newer = value
                if value:
                    self.update_button.configure(text=f"Update to {value[0]}")
                    self.update_button.show(True)
                    if self.settings.get("tried") != value[0]:
                        self.fetch_update()
            elif kind == "update_ready":
                self.setup, self.fetching = value, False
                self.update_button.configure(state="normal")
                if self.asked:
                    self.root.after_idle(self.install_update)
            elif kind == "update_failed":
                self.fetching = False
                self.update_button.configure(state="normal")
                if self.asked:  # otherwise it is tried again the next time EarNotes opens
                    self.asked = False
                    self.status.configure(text=value)
            elif kind == "transcript":
                self.show()
            elif kind == "fetched":
                self.refresh(self.selected())  # the real title is known now
            elif kind in ("done", "problem"):
                self.busy = None
                if kind == "problem":
                    self.problems[folder] = value
                    value = "The notes were not finished."
                self.status.configure(text=value)
                self.show()
                if self.waiting:
                    self.begin(self.waiting.pop(0))
            else:
                self.storing = False
                self.button.configure(text="Start listening", state="normal", kind="white")
                self.mic_box.state(["!disabled"])
                self.meter.set(0)
                self.clock.configure(text=READY)
                self.hint.configure(text=HINT)
                self.search.set("")
                self.refresh(folder)
                if kind == "save_failed":
                    messagebox.showerror("EarNotes", f"The recording could not be finished: {value}\n\n"
                                                     "It is kept, and EarNotes will try again next time it opens.")
                elif not value:
                    self.status.configure(text="No sound was playing during this recording, so there is nothing to write down.")
                elif self.busy:
                    self.waiting.append(folder)
                    self.show()
                else:
                    self.begin(folder)
        self.follow_reading()
        if self.may_update() and untouched() > ALONE:
            self.root.after_idle(self.install_update)
        if self.recorder and self.recorder.failed:
            reason = self.recorder.failed
            self.stop()
            self.root.after_idle(lambda: messagebox.showerror("EarNotes", f"{reason}\n\nEverything recorded before this is kept."))
        if self.awake != bool(self.recorder or self.busy or self.saving):
            self.awake = not self.awake
            keep_awake(self.awake)
        if self.recorder:
            recorder = self.recorder
            self.clock.configure(text="Listening  " + transcribe.stamp(recorder.seconds))
            if recorder.warning:
                hint = recorder.warning
            elif recorder.heard:
                hint = "Recording: " + recorder.device
            else:
                hint = "No sound yet. Play your podcast or join your call."
            self.hint.configure(text=hint)
            self.meter.set(recorder.level ** 0.5)
        self.root.after(100, self.tick)

    def refresh(self, select=None):
        found = {path.parent for name in ("audio.wav", "source.json", "transcript.txt") for path in HOME.glob("*/" + name)}
        self.folders = sorted((folder for folder in found if library.matches(folder, self.search.get())), reverse=True)
        self.list.fill(library.title(folder) for folder in self.folders)
        if self.folders:
            self.list.choose(self.folders.index(select) if select in self.folders else 0)
        self.show()

    def search_soon(self):
        """Wait for a short pause in typing, then filter."""
        if self.search_timer:
            self.root.after_cancel(self.search_timer)
        self.search_timer = self.root.after(200, self.search_now)

    def search_now(self):
        self.search_timer = None
        self.refresh(self.selected())

    def rename(self):
        folder = self.selected()
        if not folder:
            return
        name = look.ask_text(self.root, "Rename", "Name for this recording:", library.title(folder))
        if name is None:
            return
        try:
            library.rename(folder, "" if name.strip() == library.when(folder) else name)
        except OSError as error:
            messagebox.showerror("EarNotes", f"The name could not be saved: {error}")
        self.refresh(folder)

    def delete(self):
        folder = self.selected()
        if not folder or not self.finish_edit():
            return
        if folder == self.busy:
            messagebox.showinfo("EarNotes", "Its notes are being written. Press Cancel first, then delete it.")
            return
        if not messagebox.askyesno("Delete", f"Move \"{library.title(folder)}\" to the Recycle Bin?\n\n"
                                             "This includes its sound, transcript and summary."):
            return
        if folder == self.busy:  # its turn came while the question was open
            return
        if folder in self.waiting:
            self.waiting.remove(folder)
        if self.read_from and self.read_from[0] == folder:
            self.stop_reading()
        index = self.folders.index(folder)
        if not library.recycle(folder, HOME):
            messagebox.showerror("EarNotes", "It could not be deleted. Close any program that is using its files, then try again.")
            return
        self.problems.pop(folder, None)
        rest = self.folders[:index] + self.folders[index + 1:]
        self.refresh(rest[min(index, len(rest) - 1)] if rest else None)
        self.status.configure(text="Moved to the Recycle Bin.")

    def selected(self):
        chosen = self.list.curselection()
        return self.folders[chosen[0]] if chosen else None

    def show(self):
        folder = self.selected()
        path = folder / f"{self.view.get()}.txt" if folder else None
        if not self.busy:
            complete = folder and all((folder / name).exists() for name in ("transcript.txt", "summary.txt"))
            self.action.configure(text="Redo" if complete else "Make notes")
        if self.editing:
            if self.editing == (folder, self.view.get()):
                return  # never write over what is being typed
            self.finish_edit(leaving=True)
        can_edit = path and folder != self.busy and folder not in self.waiting and library.read(path).strip()
        self.edit_button.state(["!disabled" if can_edit else "disabled"])
        if can_edit and library.edited(folder, self.view.get()):
            self.undo_button.show(True)
        else:
            self.undo_button.show(False)
        if path and path.exists():
            content = path.read_text("utf-8") or "No speech was found in this recording."
        elif folder and folder == self.busy:
            ready = self.view.get() == "summary" and (folder / "transcript.txt").exists()
            content = "Writing the summary… The transcript is ready to read." if ready else "Working on it…"
        elif folder in self.waiting:
            content = "Waiting for the recording before this one to finish."
        elif folder in self.problems:
            safe = "Your recording is safe. " if (folder / "audio.wav").exists() else ""
            content = f"{self.problems[folder]}\n\n{safe}Press Make notes to try again."
        elif folder:
            content = "Nothing here yet. Press Make notes."
        elif self.search.get().strip():
            content = f"Nothing found for \"{self.search.get().strip()}\"."
        else:
            content = ("Press Start listening, then play a podcast, video or call. Press Stop when you are done.\n\n"
                       "Or press Add link or file.\n\nThe summary and transcript appear here.")
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", content)
        self.details.configure(text=library.details(folder) if folder else "")
        for tag, pattern in (("title", r"^(SUMMARY|KEY POINTS)$"), ("time", r"^(\[[0-9:]+\]|From [0-9:]+$)")):
            length, at = tk.IntVar(self.root), "1.0"
            while at := self.text.search(pattern, at, "end", regexp=True, count=length):
                self.text.tag_add(tag, at, f"{at}+{length.get()}c")
                at = f"{at} lineend"
        first = None
        for word in library.words(self.search.get()):
            at = "1.0"
            while at := self.text.search(word, at, "end", nocase=True):
                end = f"{at}+{len(word)}c"
                self.text.tag_add("found", at, end)
                first = at if first is None or self.text.compare(at, "<", first) else first
                at = end
        if first:
            self.text.see(first)
        self.text.configure(state="disabled")

    # ---- correcting ------------------------------------------------------

    def edit_or_save(self):
        if self.editing:
            self.finish_edit()
            return
        self.stop_reading()
        self.editing = (self.selected(), self.view.get())
        self.text.configure(state="normal", undo=True)
        self.text.edit_reset()
        self.text.focus_set()
        self.edit_button.configure(text="Save", kind="white")
        self.undo_button.configure(text="Cancel")
        self.undo_button.show(True)
        self.status.configure(text="Click in the text and correct it. Ctrl+Z takes back the last change. Press Save when you are done.")

    def end_edit(self, message):
        self.editing = None
        self.text.configure(state="disabled", undo=False)
        self.edit_button.configure(text="Edit", kind="quiet")
        self.undo_button.configure(text="Undo edits")
        self.status.configure(text=message)

    def finish_edit(self, leaving=False):
        """Save what was typed. True if nothing is being edited any more. leaving: another text is about to be shown, so
        what cannot be saved goes to the clipboard instead."""
        if not self.editing:
            return True
        (folder, kind), text, place = self.editing, self.text.get("1.0", "end-1c"), self.text.yview()[0]
        problem = ""
        if not text.strip():
            problem = "The text is empty, so it was not saved."
        else:
            try:
                library.save_edit(folder, kind, text)
            except (OSError, ValueError) as error:
                problem = f"Your corrections could not be saved: {error}"
        if problem and not leaving:
            messagebox.showerror("EarNotes", f"{problem}\n\nPress Cancel to go back to the saved text.")
            return False
        if problem and text.strip():
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            problem += "\n\nThey were copied. Paste them somewhere safe, such as Notepad."
        self.end_edit("Not saved." if problem else "Saved.")
        if problem:
            self.root.after_idle(lambda: messagebox.showerror("EarNotes", problem))
        if not leaving:
            self.show()
            self.text.yview_moveto(place)
        return True

    def undo_or_cancel(self):
        if self.editing:
            folder, kind = self.editing
            changed = self.text.get("1.0", "end-1c") != library.read(folder / f"{kind}.txt")
            if changed and not messagebox.askyesno("Cancel", "Throw away the changes you just typed?"):
                return
            self.end_edit("Nothing was changed.")
        else:
            folder, kind = self.selected(), self.view.get()
            if not messagebox.askyesno("Undo edits", f"Go back to the first version of this {kind}?\n\n"
                                                     "All your corrections to it will be lost."):
                return
            self.stop_reading()
            try:
                library.undo_edits(folder, kind)
            except OSError as error:
                messagebox.showerror("EarNotes", f"The first version could not be brought back: {error}")
                return
            self.status.configure(text="The first version is back.")
        self.show()

    # ---- reading aloud ---------------------------------------------------

    def shown_text(self):
        """The saved summary or transcript on screen, or an empty string."""
        folder = self.selected()
        return library.read(folder / f"{self.view.get()}.txt") if folder else ""

    def read_or_stop(self):
        if self.reader:
            self.stop_reading()
            return
        if self.recorder:
            self.status.configure(text="Stop listening first, or the reading voice would be recorded too.")
            return
        if self.editing:  # saving shows the text again, which would drop a marked part
            marked = [self.text.index(mark) for mark in self.text.tag_ranges("sel")]
            if not self.finish_edit():
                return
            if marked:
                self.text.tag_add("sel", *marked)
        text, start = self.shown_text(), 0
        if self.text.tag_ranges("sel") and text:  # part of the text is marked: read only that
            start = len(self.text.get("1.0", "sel.first"))
            text = self.text.get("sel.first", "sel.last")
        reading = reader.Reader(text, self.voice.get(), self.speed.get())
        if not reading.parts:
            self.status.configure(text="There is nothing to read here yet.")
            return
        self.reader, self.read_from = reading, (self.selected(), self.view.get(), start)
        self.text.tag_remove("sel", "1.0", "end")
        self.read_button.configure(text="Stop reading")
        self.pause_button.configure(text="Pause", state="normal")
        self.status.configure(text="Reading aloud.")
        reading.start()

    def pause_reading(self):
        if self.reader:
            self.reader.paused = not self.reader.paused
            self.pause_button.configure(text="Resume" if self.reader.paused else "Pause")

    def reading_changed(self):
        self.save()
        if self.reader:  # heard from the next sentence on
            self.reader.voice, self.reader.speed = self.voice.get(), self.speed.get()

    def stop_reading(self):
        if not self.reader:
            return
        self.reader.stop()
        self.reader.wait(2)
        self.end_reading("Reading stopped.")

    def end_reading(self, message):
        self.reader = self.read_from = None
        self.text.tag_remove("reading", "1.0", "end")
        self.read_button.configure(text="Read aloud")
        self.pause_button.configure(text="Pause", state="disabled")
        self.status.configure(text=message)

    def follow_reading(self):
        """Highlight the sentence being read, if its text is the one on screen."""
        if not self.reader:
            return
        if not self.reader.active:
            self.end_reading(self.reader.error or "Finished reading.")
            return
        position = self.reader.position
        folder, view, offset = self.read_from
        if not position or folder != self.selected() or view != self.view.get():
            return
        start, end = (f"1.0+{offset + place}c" for place in position)
        shown = self.text.tag_ranges("reading")
        if shown and self.text.compare(shown[0], "==", start):
            return
        self.text.tag_remove("reading", "1.0", "end")
        self.text.tag_add("reading", start, end)
        self.text.see(end)
        self.text.see(start)

    # ---- saving ---------------------------------------------------------

    def save_as(self):
        if not self.finish_edit():
            return
        folder = self.selected()
        summary, transcript = (library.read(folder / f"{kind}.txt") if folder else "" for kind in ("summary", "transcript"))
        if not summary.strip() and not transcript.strip():
            self.status.configure(text="There is nothing to save here yet.")
            return
        documents = Path.home() / "Documents"
        start = next((place for place in (self.settings["save_to"], documents) if place and Path(place).is_dir()), Path.home())
        chosen = filedialog.asksaveasfilename(
            parent=self.root, title="Save the notes as a PDF", initialdir=start, defaultextension=".pdf",
            initialfile=library.file_name(library.title(folder)), filetypes=[("PDF", "*.pdf")])
        if not chosen:
            return
        if not chosen.lower().endswith(".pdf"):  # another ending was typed, and Windows did not ask about this name
            chosen += ".pdf"
            if Path(chosen).exists() and not messagebox.askyesno("EarNotes", f"Replace {Path(chosen).name}?"):
                return
        try:
            pdf.save(chosen, library.title(folder), library.details(folder), summary, transcript)
        except PermissionError:
            messagebox.showerror("EarNotes", "It could not be saved there. If that PDF is open, close it and try again, "
                                             "or choose another folder.")
            return
        except OSError as error:
            messagebox.showerror("EarNotes", f"It could not be saved there: {error}")
            return
        self.settings["save_to"] = str(Path(chosen).parent)
        self.save()
        note = "" if summary.strip() and transcript.strip() else f" It has only the {'summary' if summary.strip() else 'transcript'}."
        if not pdf.fits("\n".join((library.title(folder), summary, transcript))):
            note += " Letters the PDF cannot show became question marks."
        self.status.configure(text=f"Saved as {Path(chosen).name}.{note}")

    def save_sound(self):
        """Save the sound as an MP3 on its own thread, so notes can be written meanwhile."""
        if self.saving:
            self.saving.set()
            self.status.configure(text="Stopping…")
            return
        folder = self.selected()
        if not folder:
            self.status.configure(text="Choose a recording first.")
            return
        if not importer.can_save_audio(folder):
            messagebox.showinfo("EarNotes", "The sound of this recording was removed after its notes were made.\n\n"
                                            "To keep the sound of new recordings, tick \"Keep audio after the notes\".")
            return
        music = Path.home() / "Music"
        start = next((place for place in (self.settings["save_audio_to"], music) if place and Path(place).is_dir()), Path.home())
        chosen = filedialog.asksaveasfilename(
            parent=self.root, title="Save audio", initialdir=start, defaultextension=".mp3",
            initialfile=library.file_name(library.title(folder)), filetypes=[("MP3 audio", "*.mp3")])
        if not chosen:
            return
        self.settings["save_audio_to"] = str(Path(chosen).parent)
        self.save()
        self.saving = stop = threading.Event()
        self.sound_button.configure(text="Cancel saving")
        self.status.configure(text="Getting the audio…")

        def work():
            try:
                importer.save_audio(folder, chosen, lambda text: self.events.put(("saving", folder, text)), stop.is_set)
                self.events.put(("saved", folder, f"Saved as {Path(chosen).name}."))
            except transcribe.Cancelled:
                self.events.put(("saved", folder, "Saving was cancelled."))
            except transcribe.TranscribeError as error:
                self.events.put(("not_saved", folder, str(error)))
            except Exception as error:
                traceback.print_exc()
                self.events.put(("not_saved", folder, f"The audio could not be saved: {error}"))
        self.saver = threading.Thread(target=work, daemon=True)
        self.saver.start()

    def copy(self):
        if not self.finish_edit():
            return
        folder = self.selected()
        path = folder and folder / f"{self.view.get()}.txt"
        if path and path.exists():
            self.root.clipboard_clear()
            self.root.clipboard_append(path.read_text("utf-8"))
            self.status.configure(text="Copied.")

    def open_folder(self):
        os.startfile(self.selected() or HOME)

    def save(self):
        self.settings.update(mic=self.mic.get(), keep_audio=self.keep.get(), voice=self.voice.get(), speed=self.speed.get())
        try:
            SETTINGS.write_text(json.dumps(self.settings), "utf-8")
        except OSError:
            self.status.configure(text="Your choice could not be saved for next time.")

    def enqueue(self, folder):
        if self.busy:
            self.waiting.append(folder)
        self.search.set("")
        self.refresh(folder)
        if not self.busy:
            self.begin(folder)

    def open_add(self):
        def arrange(width, _height):
            px = glass.px
            heading.at(px(28), px(22))
            words.at(px(28), px(70), width - px(56))
            entry.place(x=px(42), y=px(140), width=width - px(84), height=px(24))
            problem.at(px(28), px(180), width - px(56))
            go.at(px(28), px(238))
            choose.at(width - px(28) - choose.needs(), px(238))
            return [], [(px(28), px(132), width - px(56), px(40))]
        window, glass = look.dialog(self.root, "Add link or file", 560, 300, arrange)
        heading = look.Words(glass, "Add link or file", ("Segoe UI Light", 20))
        words = look.Words(glass, "Paste the link of one episode from YouTube, Apple Podcasts or a podcast's website. "
                                  "YouTube's captions are used when there are any.", colour=look.SOFT)
        problem = look.Words(glass, colour=look.CORAL)
        entry = look.entry(glass)
        try:
            copied = self.root.clipboard_get().strip()
        except tk.TclError:
            copied = ""
        if copied.startswith(("http://", "https://")) and len(copied.split()) == 1:
            entry.insert(0, copied)

        def add_link(_event=None):
            try:
                link = importer.check_link(entry.get())
                folder = new_folder()
                importer.add(folder, link=link)
            except (transcribe.TranscribeError, OSError) as error:
                problem.configure(text=str(error))
                return
            window.destroy()
            self.enqueue(folder)

        def add_files():
            chosen = filedialog.askopenfilenames(parent=window, title="Choose audio or video", filetypes=[
                ("Audio and video", "*.mp3 *.m4a *.wav *.aac *.ogg *.opus *.flac *.wma *.amr *.mp4 *.mkv *.mov *.webm *.avi *.3gp"),
                ("All files", "*.*")])
            if not chosen:
                return
            window.destroy()
            for path in chosen:
                folder = new_folder()
                importer.add(folder, file=path)
                self.enqueue(folder)
        entry.bind("<Return>", add_link)
        go = look.Button(glass, "Make notes from link", add_link, "white", height=40, pad=20)
        choose = look.Button(glass, "Choose audio files…", add_files, "glass", height=40, pad=18)
        look.open_dialog(window, entry)

    # ---- a newer version ------------------------------------------------

    def working(self):
        return bool(self.recorder or self.storing or self.busy or self.waiting or self.saving)

    def may_update(self):
        """True if an update has arrived that can be installed without being asked, and nothing is going on here.
        Each version is tried once by itself: if that goes wrong, EarNotes still opens and the button is there."""
        return bool(self.setup and not self.asked and self.settings.get("tried") != self.newer[0]
                    and not self.working() and not self.editing and not self.reader
                    and not any(isinstance(one, tk.Toplevel) for one in self.root.winfo_children())
                    and ctypes.windll.user32.IsWindowEnabled(ctypes.windll.user32.GetParent(self.root.winfo_id())))  # no question is open

    def get_update(self):
        if self.working():
            self.status.configure(text="Let the recording or notes finish first, then press Update.")
            return
        self.asked = True
        if self.setup:
            self.install_update()
            return
        self.update_button.configure(state="disabled")
        self.fetch_update()

    def fetch_update(self):
        if self.fetching:
            return
        self.fetching = True

        def work():
            try:
                setup = update.download(self.newer, lambda text: self.asked and self.events.put(("status", None, text)), self.cancel.is_set)
                self.events.put(("update_ready", None, setup))
            except transcribe.Cancelled:
                pass  # EarNotes is closing
            except Exception as error:
                if not isinstance(error, update.UpdateError):
                    traceback.print_exc()
                self.events.put(("update_failed", None, str(error)))
        threading.Thread(target=work, daemon=True).start()

    def install_update(self, stay=False):
        if self.working():  # started while the update was arriving
            self.asked = False
            self.status.configure(text="The update is ready. Press Update when the recording or notes are finished.")
            return False
        if not self.finish_edit():
            self.asked = False
            return False
        self.settings["tried"] = self.newer[0]
        self.save()
        try:
            update.install(self.setup, stay)
        except OSError as error:
            self.asked, self.setup = False, None  # the button fetches it again
            self.status.configure(text=f"The update could not be started: {error}")
            return False
        if not stay:
            self.close()
        return True

    def close(self):
        if not self.finish_edit():
            return
        if self.recorder:
            if not messagebox.askyesno("EarNotes", "Stop recording and close? The recording will be saved."):
                return
            try:
                self.setup = None  # first the recording: the update can wait
                self.recorder.stop()
            except Exception:
                traceback.print_exc()  # the sound is on disk and is rescued next time
        self.stop_reading()
        if self.may_update():
            self.install_update(stay=True)
        self.cancel.set()
        if self.saving:
            self.saving.set()
            self.saver.join(3)  # lets it clear its temporary files
        self.root.destroy()


def main(own_program=False):
    """own_program: this runs inside EarNotes.exe, which Windows already knows by its own name and logo."""
    if already_open():
        return
    if sys.stderr is None:  # opened without a console: libraries still expect somewhere to print
        HOME.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(HOME / "log.txt", "w", encoding="utf-8", buffering=1)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except OSError:
        pass
    if not own_program:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("EarNotes")  # its own place on the taskbar, not Python's
    root = tk.Tk()
    root.iconbitmap(default=str(look.ICON))
    scale = root.winfo_fpixels("1i") / 96
    root.geometry(f"{int(1060 * scale)}x{min(int(690 * scale), root.winfo_screenheight() - 90)}")
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
