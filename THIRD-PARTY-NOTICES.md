# Notype

The invented-phrase filter in `transcribe.py` is adapted from
https://github.com/nishant-Tiwari24/notype

MIT License

Copyright (c) 2026 Nishant Tiwari
Copyright (c) 2026 Zach Latta

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

# Inside the Windows installer

The installer carries unchanged copies of Python and the packages below. Each package's own licence text is in its `.dist-info`
folder, in `python\Lib\site-packages` of the installed app.

| Part | Licence | Source |
|---|---|---|
| Python 3.13 | PSF | https://github.com/python/cpython |
| PyAV, with FFmpeg (LGPL 3), x264 and x265 (GPL 2 or later) and others | BSD, LGPL, GPL | https://github.com/PyAV-Org/PyAV, https://github.com/PyAV-Org/pyav-ffmpeg |
| mutagen | GPL 2 or later | https://github.com/quodlibet/mutagen |
| yt-dlp, yt-dlp-ejs | Unlicense and others | https://github.com/yt-dlp |
| Deno | MIT | https://github.com/denoland/deno |
| faster-whisper, CTranslate2 | MIT | https://github.com/SYSTRAN/faster-whisper, https://github.com/OpenNMT/CTranslate2 |
| ONNX Runtime | MIT | https://github.com/microsoft/onnxruntime |
| PyAudioWPatch, pycaw, comtypes | MIT | https://github.com/s0d3s/PyAudioWPatch, https://github.com/AndreMiras/pycaw, https://github.com/enthought/comtypes |
| NumPy, Pillow, tokenizers, huggingface_hub, requests and their parts | BSD, MIT-CMU, Apache 2.0 | https://pypi.org |
| Microsoft Visual C++ runtime files | Microsoft's redistribution terms | https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist |

Because some of these parts are under the GPL, EarNotes as a whole is under the GPL, version 3.

# Downloaded during setup

- Speech model: Systran/faster-whisper-base (MIT), from OpenAI's Whisper: https://huggingface.co/Systran/faster-whisper-base
- Summary model: jncraton/Qwen2.5-1.5B-Instruct-ct2-int8 (Apache 2.0), from Alibaba's Qwen2.5: https://huggingface.co/jncraton/Qwen2.5-1.5B-Instruct-ct2-int8
