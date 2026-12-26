"""Records what the laptop is playing (even into earphones), and optionally the microphone.

Windows lets a program read a copy of the sound going to the speakers/earphones ("WASAPI loopback").
Everything is written to disk as it arrives, so a crash or flat battery loses almost nothing.
"""

import queue
import threading
import time
import wave
from itertools import zip_longest
from pathlib import Path

import av
import numpy as np
import pyaudiowpatch as pyaudio

RATE = 16000  # what the speech model wants
BYTES_PER_SECOND = RATE * 2


class RecorderError(Exception):
    pass


def default_output_id():
    """Windows' id of the current speakers/earphones, so we notice when they change. None if unknown."""
    try:
        from pycaw.pycaw import AudioUtilities
        return AudioUtilities.GetSpeakers().id
    except Exception:
        return None


class Track:
    """One sound source, turned into 16 kHz mono and kept in step with the clock.

    Loopback delivers nothing at all while the laptop is silent, so the gaps are filled with
    silence. That keeps timestamps right and the two tracks lined up.
    """

    def __init__(self, path):
        self.file = open(path, "ab")
        self.written = 0
        self.level = 0.0
        self.stream = None
        self.queue = queue.Queue()
        self.use(RATE, 1)

    def use(self, rate, channels):
        self.rate, self.channels = rate, channels
        self.resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)

    def callback(self, data, _frames, _time, _status):
        self.queue.put(data)
        return None, pyaudio.paContinue

    def drain(self, elapsed):
        peak, got = 0, False
        while True:
            try:
                data = self.queue.get_nowait()
            except queue.Empty:
                break
            samples = np.frombuffer(data, np.int16)
            samples = samples[:len(samples) // self.channels * self.channels]
            if not len(samples):
                continue
            got = True
            mono = samples.reshape(-1, self.channels).mean(axis=1).astype(np.int16)
            peak = max(peak, int(np.abs(mono.astype(np.int32)).max()))
            frame = av.AudioFrame.from_ndarray(mono.reshape(1, -1), format="s16", layout="mono")
            frame.sample_rate = self.rate
            for out in self.resampler.resample(frame):
                self._write(out.to_ndarray().tobytes())
        self.level = peak / 32768
        # Behind the clock with nothing waiting: the laptop was silent, so write silence.
        missing = int(elapsed * RATE) - self.written
        if missing > RATE * (0.5 if got else 0.3):
            self._write(bytes(missing * 2))
        self.file.flush()

    def _write(self, data):
        self.file.write(data)
        self.written += len(data) // 2

    def close_stream(self):
        if self.stream:
            try:
                self.stream.close()
            except OSError:
                pass
            self.stream = None


class Recorder:
    def __init__(self, folder, microphone=False):
        self.folder = Path(folder)
        self.microphone = microphone
        self.device = ""
        self.warning = ""
        self.seconds = 0.0
        self.heard = False
        self.tracks = {}
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._error = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    @property
    def level(self):
        return max((track.level for track in self.tracks.values()), default=0.0)

    def start(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        self._thread.start()
        self._ready.wait(15)
        if self._error:
            self._thread.join(5)
            for path in self.folder.glob("*.pcm"):
                path.unlink()
            self.folder.rmdir()
            raise RecorderError(self._error)

    @property
    def failed(self):
        """Why recording ended by itself (a full disk, for example), or an empty string."""
        return self._error or "" if not self._thread.is_alive() else ""

    def stop(self):
        self._stop.set()
        self._thread.join()
        return finalize(self.folder)

    def _open(self):
        """Open the current default devices. A new PyAudio is needed to see a changed device."""
        self.audio = pyaudio.PyAudio()
        wanted = [("sound", self.audio.get_default_wasapi_loopback)]
        if self.microphone:
            wanted.append(("mic", self.audio.get_default_wasapi_device))
        for name, find in wanted:
            track = self.tracks[name]
            try:
                info = find() if name == "sound" else find(d_in=True)
                rate, channels = int(info["defaultSampleRate"]), info["maxInputChannels"]
                track.use(rate, channels)
                track.stream = self.audio.open(
                    format=pyaudio.paInt16, channels=channels, rate=rate, input=True,
                    input_device_index=info["index"], frames_per_buffer=rate // 10,
                    stream_callback=track.callback)
            except (OSError, LookupError) as error:
                if name == "sound":
                    raise RecorderError("Windows did not give access to the laptop's sound. "
                                        "Check that speakers or earphones are connected.") from error
                self.warning = "The microphone could not be opened, so only the laptop's sound is recorded."
            else:
                if name == "sound":
                    self.device = info["name"].replace(" [Loopback]", "")

    def _close(self):
        for track in self.tracks.values():
            track.close_stream()
        self.audio.terminate()

    def _run(self):
        import comtypes
        comtypes.CoInitialize()
        try:
            self.tracks["sound"] = Track(self.folder / "sound.pcm")
            if self.microphone:
                self.tracks["mic"] = Track(self.folder / "mic.pcm")
            output = default_output_id()
            try:
                self._open()
            except RecorderError as error:
                self._error = str(error)
                self._close()
                return
            started = checked = time.monotonic()
            self._ready.set()
            while not self._stop.wait(0.1):
                now = time.monotonic()
                self._drain(now - started)
                if now - checked > 1.5:
                    checked = now
                    current = default_output_id()
                    if (current and current != output) or not self._alive():
                        # Earphones were plugged in or removed: follow the sound to the new device.
                        self._close()
                        self._drain(now - started)  # finish the old device's sound before its format changes
                        try:
                            self._open()
                            output = current
                            self.warning = ""
                        except RecorderError as error:
                            self.warning = str(error)
            for track in self.tracks.values():
                track.close_stream()
            self._drain(time.monotonic() - started)
            self._close()
        except Exception as error:
            full = isinstance(error, OSError) and error.errno == 28
            self._error = "Recording stopped: " + ("the disk is full." if full else str(error))
        finally:
            for track in self.tracks.values():
                track.close_stream()
                try:
                    track.file.close()
                except OSError:
                    pass  # a full disk can fail again here; what was written is kept
            self._ready.set()
            comtypes.CoUninitialize()

    def _alive(self):
        stream = self.tracks["sound"].stream
        try:
            return bool(stream and stream.is_active())
        except OSError:
            return False

    def _drain(self, elapsed):
        for track in self.tracks.values():
            track.drain(elapsed)
        self.seconds = elapsed
        self.heard = self.heard or self.tracks["sound"].level > 0.003


def finalize(folder):
    """Mix the raw tracks into audio.wav. Also rescues a recording cut short by a crash."""
    folder = Path(folder)
    paths = [path for path in (folder / "sound.pcm", folder / "mic.pcm") if path.exists()]
    target = folder / "audio.wav"
    if not any(path.stat().st_size >= 2 for path in paths):
        for path in paths:
            path.unlink()
        return target
    block = RATE * 30

    def blocks(path):
        with open(path, "rb") as file:
            while data := file.read(block * 2):
                yield np.frombuffer(data[:len(data) // 2 * 2], np.int16)
    # Quiet earphone volume can mean a quiet recording: lift each track to a normal level.
    gains = []
    for path in paths:
        peak = max((int(np.abs(part.astype(np.int32)).max(initial=0)) for part in blocks(path)), default=0)
        gains.append(min(20.0, 26000 / peak) if 60 < peak < 26000 else 1.0)
    temporary = folder / "audio.tmp"
    with wave.open(str(temporary), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        for parts in zip_longest(*map(blocks, paths), fillvalue=np.zeros(0, np.int16)):
            mix = np.zeros(block, np.float32)
            size = 0
            for part, gain in zip(parts, gains):
                mix[:len(part)] += part * gain
                size = max(size, len(part))
            out.writeframes(np.clip(mix[:size], -32768, 32767).astype(np.int16).tobytes())
    temporary.replace(target)
    for path in paths:
        path.unlink()
    return target
