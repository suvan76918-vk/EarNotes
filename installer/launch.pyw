"""Starts the installed EarNotes. Its models live in its own folder, so removing EarNotes removes them too."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.environ["HF_HOME"] = str(HERE.parent / "models")
os.environ["HF_HUB_DISABLE_XET"] = "1"  # plain downloads carry on where they stopped
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
sys.path.insert(0, str(HERE))
sys.executable = str(HERE.parent / "python" / "pythonw.exe")  # EarNotes.exe runs this, but it is not a Python for others to start

if __name__ == "__main__":
    import app
    app.main(own_program=sys.orig_argv[0] == "EarNotes")  # EarNotes.exe gives this name; an old shortcut starts Python
