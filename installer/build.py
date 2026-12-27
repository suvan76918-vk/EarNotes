"""Makes EarNotes-Setup.exe. Run with the project's own Python: python installer/build.py <work folder>

It gathers Python, only the packages EarNotes needs and the program itself, checks that no Windows file is missing on a fresh
laptop, and wraps it all with the C# compiler that is part of Windows.
"""

import hashlib
import re
import shutil
import struct
import subprocess
import sys
import zipfile
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
ICON = PROJECT / "logo/app-icon/earnotes.ico"
PICTURES = (ICON, PROJECT / "logo/logo/earnotes-logo-on-dark.png")  # the logo files that look.py opens
PROGRAM = ("app", "facts", "importer", "library", "look", "motion", "pdf", "reader", "recorder", "summarize", "transcribe", "update", "version")
COMPILER = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
SKIP_LIB = {"site-packages", "test", "idlelib", "ensurepip", "turtledemo", "venv", "__pycache__"}
SYSTEM = Path(r"C:\Windows\System32")


def needed():
    """The packages in requirements.txt and everything they need."""
    from packaging.requirements import Requirement
    found, todo = {}, []
    for line in (PROJECT / "requirements.txt").read_text("utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            todo.append(Requirement(line))
    seen = set()
    while todo:
        wanted = todo.pop()
        name = re.sub(r"[-_.]+", "-", wanted.name).lower()
        for extra in {"", *wanted.extras}:
            if (name, extra) in seen:
                continue
            seen.add((name, extra))
            found[name] = part = metadata.distribution(wanted.name)
            for line in part.requires or ():
                more = Requirement(line)
                if more.marker is None or more.marker.evaluate({"extra": extra}):
                    todo.append(more)
    return found


def copy_python(target):
    base = Path(sys.base_prefix)
    for name in ("python.exe", "pythonw.exe", "python3.dll", "python313.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
        shutil.copy2(base / name, target / name)
    shutil.copytree(base / "DLLs", target / "DLLs")
    shutil.copytree(base / "tcl", target / "tcl", ignore=shutil.ignore_patterns("*.lib", "demos", "nmake", "tzdata"))
    shutil.copytree(base / "Lib", target / "Lib", ignore=lambda folder, names: [
        n for n in names if n == "__pycache__" or (Path(folder) == base / "Lib" and n in SKIP_LIB)])
    root = Path(sys.prefix)
    for name, part in sorted(needed().items()):
        for file in part.files:
            source = Path(part.locate_file(file)).resolve()
            if source.suffix == ".pyc" or not source.is_file():
                continue
            inside = source.relative_to(root.resolve())
            if inside.parts[0] == "Scripts" and inside.name != "deno.exe":
                continue  # small starters that only work in this laptop's folders
            place = target / inside
            place.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, place)
        print(f"  {name} {part.version}")


def imports(path):
    """The names of the DLLs a Windows program file asks for."""
    data = path.read_bytes()
    if data[:2] != b"MZ":
        return set()
    pe = struct.unpack_from("<I", data, 60)[0]
    count, optional = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    head = pe + 24
    if struct.unpack_from("<H", data, head)[0] != 0x20B:
        return set()
    table = struct.unpack_from("<I", data, head + 112 + 8)[0]
    sections = [struct.unpack_from("<IIII", data, head + optional + 40 * i + 8) for i in range(count)]

    def at(address):
        for size, start, raw_size, raw in sections:
            if start <= address < start + max(size, raw_size):
                return address - start + raw
        return None
    names, place = set(), at(table) if table else None
    while place is not None:
        name = struct.unpack_from("<I", data, place + 12)[0]
        if not name:
            break
        spot = at(name)
        names.add(data[spot:data.index(b"\0", spot)].decode("ascii").lower())
        place += 20
    return names


def add_runtime(target):
    """Microsoft's C++ files are missing on some fresh laptops: put the ones used beside python.exe."""
    while True:
        files = [p for p in target.rglob("*") if p.suffix.lower() in (".dll", ".pyd", ".exe")]
        have = {p.name.lower() for p in files}
        asked = set().union(*map(imports, files))
        missing = sorted(n for n in asked - have if re.match(r"(msvcp|vcruntime|vcomp|concrt)\d", n))
        if not missing:
            strange = sorted(n for n in asked - have if not n.startswith(("api-ms-", "ext-ms-")) and not (SYSTEM / n).exists())
            assert not strange, f"nobody provides {strange}"
            return
        for name in missing:
            shutil.copy2(SYSTEM / name, target / name)
            print("  added", name)


def version_file(work):
    """The version from version.py, for Windows' file details and list of apps."""
    number = re.search(r'VERSION = "(\d+\.\d+\.\d+)"', (PROJECT / "version.py").read_text("utf-8"))[1]
    path = work / "Version.cs"
    path.write_text(f'[assembly: System.Reflection.AssemblyVersion("{number}.0")]\n', "utf-8")
    return path


def compile_(out, source, *more):
    subprocess.run([COMPILER, "/nologo", "/target:winexe", "/platform:x64", "/optimize", "/codepage:65001", f"/out:{out}",
                    "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll", *more, str(HERE / source)], check=True)


def pack(path, mode, stage, *places):
    with zipfile.ZipFile(path, mode, zipfile.ZIP_DEFLATED, compresslevel=5) as packed:
        for place in places:
            for file in sorted(p for p in (place.rglob("*") if place.is_dir() else [place]) if p.is_file()):
                packed.write(file, file.relative_to(stage).as_posix())


def main():
    work = Path(sys.argv[1]).resolve()
    stage, packed_python = work / "stage", work / "python.zip"
    marker, key_file = work / "earnotes-build.txt", work / "python-key.txt"
    assert not stage.exists() or marker.exists(), "this folder was not made by build.py"
    work.mkdir(parents=True, exist_ok=True)
    marker.write_text("made by EarNotes' installer/build.py")
    # Python and the packages rarely change: they are packed once and used again until something in them does.
    key = hashlib.sha256((sys.version + HERE.joinpath("build.py").read_text("utf-8")
                          + str(sorted((name, part.version) for name, part in needed().items()))).encode()).hexdigest()
    if not (packed_python.exists() and key_file.exists() and key_file.read_text() == key):
        key_file.unlink(missing_ok=True)
        if stage.exists():
            shutil.rmtree(stage)
        (stage / "python").mkdir(parents=True)
        print("packages")
        copy_python(stage / "python")
        add_runtime(stage / "python")
        pack(packed_python, "w", stage, stage / "python")
        key_file.write_text(key)
    for old in (stage / "app", stage / "EarNotes.exe", stage / "Uninstall.exe"):
        if old.is_dir():
            shutil.rmtree(old)
        else:
            old.unlink(missing_ok=True)
    (stage / "app").mkdir()
    for name in PROGRAM:
        shutil.copy2(PROJECT / f"{name}.py", stage / "app")
    for file in (HERE / "launch.pyw", HERE / "get_models.py", PROJECT / "THIRD-PARTY-NOTICES.md", PROJECT / "LICENSE"):
        shutil.copy2(file, stage / "app")
    for file in PICTURES:
        place = stage / "app" / file.relative_to(PROJECT)
        place.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(file, place)
    shutil.copy2(ICON, stage / "app/EarNotes.ico")  # for the shortcuts and Windows' list of apps
    look = [f"/win32icon:{ICON}", str(version_file(work))]
    compile_(stage / "EarNotes.exe", "EarNotes.cs", *look, f"/win32manifest:{HERE / 'program.manifest'}")
    look.append(f"/win32manifest:{HERE / 'setup.manifest'}")
    compile_(stage / "Uninstall.exe", "Setup.cs", *look)
    print("packing")
    shutil.copyfile(packed_python, work / "payload.zip")
    pack(work / "payload.zip", "a", stage, stage / "app", stage / "EarNotes.exe", stage / "Uninstall.exe")
    out = work / "EarNotes-Setup.exe"
    compile_(out, "Setup.cs", *look, f"/resource:{work / 'payload.zip'},payload.zip")
    print(out, round(out.stat().st_size / 2 ** 20), "MB; unpacked",
          round(sum(p.stat().st_size for p in stage.rglob("*") if p.is_file()) / 2 ** 20), "MB")


if __name__ == "__main__":
    main()
