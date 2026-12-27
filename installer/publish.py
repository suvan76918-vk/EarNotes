"""Publishes a new EarNotes for everyone: python installer/publish.py 1.2.0 "What is new, in a sentence or two"

Needs all work committed, and GitHub's own sign-in (gh auth login). It runs the tests, sets the version, builds the installer, puts
the program's files on GitHub and makes the release that installed copies find by themselves. Use --check to stop before anything
leaves this laptop.

GitHub gets its own history, one entry per version, without private paths or an email address.
"""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
sys.path.insert(0, str(PROJECT))
WORK = Path(r"E:\earnotes-build")
PUBLIC = WORK / "github"
PRIVATE = ("before-motion/", "android-test/", "android/")  # Android joins when it is finished
SECRET = re.compile(rb"C:[\\/]+Users[\\/]+(?!<you>)\w+|[\w.]+@gmail\.com|gh[pousr]_\w{20}|github_pat_\w+|hf_\w{30}|BEGIN [A-Z ]*PRIVATE KEY",
                    re.I)


def run(*command, cwd=PROJECT, **more):
    return subprocess.run([str(part) for part in command], cwd=cwd, check=True, text=True, encoding="utf-8",
                          stdout=subprocess.PIPE, **more).stdout.strip()


def test():
    """The groups do not depend on each other, so they run side by side. Each opens one window at most, as Tk prefers."""
    groups = (("test_earnotes.py", "test_facts.py"), ("test_motion.py",), ("test_update.py",), ("test_pdf.py",))
    running = [subprocess.Popen([sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", *files], cwd=PROJECT) for files in groups]
    assert not any([one.wait() for one in running]), "a test failed: nothing was published"


def export():
    """The committed files, without the private folders, checked for anything personal."""
    for old in PUBLIC.iterdir():
        if old.name != ".git":
            shutil.rmtree(old) if old.is_dir() else old.unlink()
    packed = WORK / "source.tar"
    run("git", "archive", "--format=tar", "-o", packed, "HEAD")
    with tarfile.open(packed) as files:
        for one in files.getmembers():
            if one.isfile() and not one.name.startswith(PRIVATE):
                files.extract(one, PUBLIC, filter="data")
    found = [f"{path.relative_to(PUBLIC)}: {match[0]!r}" for path in PUBLIC.rglob("*")
             if path.is_file() and ".git" not in path.relative_to(PUBLIC).parts for match in [SECRET.search(path.read_bytes())] if match]
    assert not found, f"private details, so nothing was published: {found}"


def main():
    check = "--check" in sys.argv
    version, notes = [part for part in sys.argv[1:] if part != "--check"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", version) and notes.strip()
    dirty = [line for line in run("git", "status", "--porcelain").splitlines() if not line[3:].strip('"').startswith(PRIVATE)]
    assert not dirty, f"commit these first: {dirty}"
    from version import REPO, VERSION
    assert tuple(map(int, version.split("."))) >= tuple(map(int, VERSION.split("."))), "the version must go up"
    test()
    if version != VERSION:
        path = PROJECT / "version.py"
        path.write_text(path.read_text("utf-8").replace(f'"{VERSION}"', f'"{version}"'), "utf-8")
        run("git", "commit", "-m", f"Version {version}", "--", "version.py")
    print(run(sys.executable, "-B", HERE / "build.py", WORK).splitlines()[-1])
    setup = WORK / "EarNotes-Setup.exe"
    with open(setup, "rb") as file:  # in pieces: a busy laptop may not have room for the whole file
        checksum = hashlib.file_digest(file, "sha256").hexdigest()
    try:
        shutil.copyfile(setup, HERE / setup.name)
    except PermissionError:
        print("the copy in the project folder is open, so it stays as it was")
    PUBLIC.mkdir(exist_ok=True)
    if check:
        export()
        print("ready to publish; nothing was sent")
        return

    person = json.loads(run("gh", "api", "user"))
    assert REPO.split("/")[0].casefold() == person["login"].casefold(), f"signed in as {person['login']}, but version.py says {REPO}"
    if subprocess.run(["gh", "repo", "view", REPO], capture_output=True).returncode:
        run("gh", "repo", "create", REPO, "--public", "--description",
            "Writes down what you listen to on your Windows laptop: transcript, summary and key points, made on the laptop itself.")
    # Git asks gh for the sign-in, for these commands only.
    git = ("git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
           "-c", f"user.name={person['login']}", "-c", f"user.email={person['id']}+{person['login']}@users.noreply.github.com")
    if not (PUBLIC / ".git").exists():
        run("git", "init", "-b", "main", cwd=PUBLIC)
        run("git", "remote", "add", "origin", f"https://github.com/{REPO}.git", cwd=PUBLIC)
    if run(*git, "ls-remote", "--heads", "origin", "main", cwd=PUBLIC):
        run(*git, "fetch", "origin", "main", cwd=PUBLIC)
        run("git", "reset", "--soft", "origin/main", cwd=PUBLIC)
    export()
    run("git", "add", "-A", cwd=PUBLIC)
    if run("git", "status", "--porcelain", cwd=PUBLIC):
        run(*git, "commit", "-m", f"EarNotes {version}\n\n{notes}", cwd=PUBLIC)
    run(*git, "push", "origin", "HEAD:main", cwd=PUBLIC)
    text = f"{notes}\n\nDownload **EarNotes-Setup.exe** below and open it. If you already have EarNotes, it updates itself; before version 1.4.0, press **Update** in it.\n\nSHA-256: `{checksum}`"
    run("gh", "release", "create", f"v{version}", setup, "--repo", REPO, "--target", "main", "--title", f"EarNotes {version}", "--notes", text)
    asset = json.loads(run("gh", "api", f"repos/{REPO}/releases/latest"))
    assert asset["tag_name"] == f"v{version}" and asset["assets"][0]["digest"] == f"sha256:{checksum}", "GitHub does not show the new file yet"
    print(f"published: https://github.com/{REPO}/releases/latest")


if __name__ == "__main__":
    main()
