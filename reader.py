"""Reads text aloud with the voices built into Windows. Offline, nothing to download."""

import re
import threading
import traceback

VOICE_LISTS = (r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices", r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices")
SPEEDS = {"0.75x": -3, "1x": 0, "1.25x": 2, "1.5x": 4, "2x": 6}
ASYNC, PURGE, PLAIN = 1, 2, 16  # PLAIN: read "<" as text, never as a command
LONGEST = 300

# Not read: "[1:02:05]" before a paragraph, and the summary's "From 02:15" lines.
TIMES = re.compile(r"^[ \t]*(?:\[\d{1,2}(?::\d{2}){1,2}\]|From \d{1,2}(?::\d{2}){1,2}[ \t]*$)", re.M)


def sentences(text):
    """[(start, end, words to say)]: positions are kept so the sentence can be highlighted."""
    silent = TIMES.sub(lambda match: " " * len(match.group()), text)
    found = []
    for line in re.finditer(r"[^\n]+", silent):
        for match in re.finditer(r"\S.*?(?:[.!?…।]+[\"'”’)]*(?=\s|$)|$)", line.group()):
            start, end = line.start() + match.start(), line.start() + match.end()
            while end - start > LONGEST:  # speech without full stops: pause at a space
                cut = silent.rfind(" ", start + 1, start + LONGEST)
                cut = cut if cut > start else start + LONGEST
                found.append((start, cut))
                start = cut + (silent[cut] == " ")
            found.append((start, end))
    spoken = []
    for start, end in found:
        words = silent[start:end].lstrip("•-* \t").strip()
        if any(c.isalnum() for c in words):
            spoken.append((start, end, words.capitalize() if words.isupper() and " " in words or words == "SUMMARY" else words))
    return spoken


def tokens():
    """{'Zira': voice token}. Must be called on the thread that uses them."""
    import comtypes.client
    voices = {}
    for path in VOICE_LISTS:
        try:
            category = comtypes.client.CreateObject("SAPI.SpObjectTokenCategory")
            category.SetId(path, False)
            listed = category.EnumerateTokens()
            for i in range(listed.Count):
                description = listed.Item(i).GetDescription()
                name = re.sub(r"^Microsoft | Desktop\b| - .*$", "", description).strip()
                voices.setdefault(name, listed.Item(i))
        except Exception:
            continue  # this Windows has no such list
    return voices


def voice_names():
    import comtypes
    comtypes.CoInitialize()
    try:
        return sorted(tokens())
    finally:
        comtypes.CoUninitialize()


class Reader:
    """Reads one text on its own thread. voice and speed may be changed while it reads."""

    def __init__(self, text, voice="", speed="1x"):
        self.parts = sentences(text)
        self.voice, self.speed = voice, speed
        self.paused = False
        self.position = None  # (start, end) of the sentence being read
        self.error = ""
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()

    def wait(self, seconds):
        self._thread.join(seconds)

    @property
    def active(self):
        return self._thread.is_alive()

    def _output(self, speaker):
        """Tests replace this to listen to a file instead of the earphones."""

    def _run(self):
        import comtypes
        import comtypes.client
        comtypes.CoInitialize()
        speaker = voices = None
        try:
            speaker = comtypes.client.CreateObject("SAPI.SpVoice")
            self._output(speaker)
            voices, current = tokens(), None
            for start, end, words in self.parts:
                if self.voice != current and self.voice in voices:
                    speaker.Voice, current = voices[self.voice], self.voice
                speaker.Rate = SPEEDS.get(self.speed, 0)
                self.position = (start, end)
                speaker.Speak(words, ASYNC | PLAIN)
                silent = False
                while not speaker.WaitUntilDone(50):
                    if self._stop.is_set():
                        break
                    if self.paused != silent:
                        silent = self.paused
                        speaker.Pause() if silent else speaker.Resume()
                while self.paused and not self._stop.wait(0.05):
                    pass  # paused in the gap between two sentences
                if silent:
                    speaker.Resume()
                if self._stop.is_set():
                    speaker.Speak("", ASYNC | PURGE)
                    break
        except Exception:
            traceback.print_exc()
            self.error = "Windows could not read this aloud. Check that speakers or earphones are connected."
        finally:
            self.position = None
            speaker = voices = None  # release the voice before closing COM on this thread
            comtypes.CoUninitialize()
