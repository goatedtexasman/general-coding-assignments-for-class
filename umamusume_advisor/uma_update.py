#!/usr/bin/env python3
"""
Auto update
===========

Checks GitHub for a newer version of the advisor and, if there is one,
downloads it and replaces this folder's program files. Your own files
(regions.json, your settings, debug crops) are never touched.

The window app runs this every time it opens. You can also run it yourself:

    python uma_update.py          # update now if there's something new
    python uma_update.py --check  # only say whether there is

Only the Python standard library is used.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import urllib.request
import zipfile

OWNER = "goatedtexasman"
REPO = "general-coding-assignments-for-class"
BRANCH = "claude/vibrant-pasteur-c3k2vf"
FOLDER = "umamusume_advisor/"          # the advisor's folder inside the repository

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION_FILE = os.path.join(HERE, ".uma_version")
# Never overwritten even if the repository had them.
KEEP = {"regions.json", ".uma_gui.json", ".uma_last.json", ".uma_version"}


def _get(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "uma-advisor-updater",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def installed_version() -> str:
    try:
        with open(VERSION_FILE) as f:
            return f.read().strip()
    except OSError:
        return ""


def is_git_checkout() -> bool:
    """A developer's clone: leave it to git, don't overwrite files."""
    return os.path.isdir(os.path.join(HERE, "..", ".git")) or os.path.isdir(os.path.join(HERE, ".git"))


def latest_version(timeout: float = 5) -> tuple[str, str]:
    """(commit id, first line of its message) of the newest version on GitHub."""
    data = json.loads(_get(f"https://api.github.com/repos/{OWNER}/{REPO}/commits/{BRANCH}", timeout))
    return data["sha"], data["commit"]["message"].splitlines()[0]


def check(timeout: float = 5) -> dict:
    """What an update would do, without doing it."""
    if is_git_checkout():
        return {"status": "git", "message": "This folder is a git clone: update it with 'git pull'."}
    try:
        sha, msg = latest_version(timeout)
    except Exception as e:
        return {"status": "offline", "message": f"Couldn't check for updates ({e.__class__.__name__})."}
    if sha == installed_version():
        return {"status": "current", "sha": sha, "message": f"Up to date ({sha[:7]})."}
    return {"status": "available", "sha": sha, "message": f"Update available: {msg}"}


def apply(sha: str, timeout: float = 30) -> list[str]:
    """Download that version and write its files here. Returns the files that changed."""
    data = _get(f"https://codeload.github.com/{OWNER}/{REPO}/zip/{sha}", timeout)
    zf = zipfile.ZipFile(io.BytesIO(data))
    root = zf.namelist()[0].split("/")[0] + "/"            # e.g. "repo-<sha>/"
    prefix = root + FOLDER
    files = [n for n in zf.namelist() if n.startswith(prefix) and not n.endswith("/")]
    if not any(n.endswith("/uma_gui.py") for n in files):
        raise RuntimeError("the download doesn't look like the advisor; nothing changed")
    changed = []
    for name in files:
        rel = name[len(prefix):]
        if os.path.basename(rel) in KEEP:
            continue
        dest = os.path.join(HERE, *rel.split("/"))
        new = zf.read(name)
        try:
            with open(dest, "rb") as f:
                if f.read() == new:
                    continue
        except OSError:
            pass
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + ".new"
        with open(tmp, "wb") as f:
            f.write(new)
        os.replace(tmp, dest)                                # never leaves a half-written file
        info = zf.getinfo(name)
        if (info.external_attr >> 16) & 0o111:              # keep launchers runnable on Mac
            os.chmod(dest, 0o755)
        changed.append(rel)
    with open(VERSION_FILE, "w") as f:
        f.write(sha)
    if "requirements.txt" in changed:
        subprocess.call([sys.executable, "-m", "pip", "install", "-q", "-r",
                         os.path.join(HERE, "requirements.txt")])
    return changed


def update(timeout: float = 5) -> dict:
    """Check, and apply if there's something new."""
    info = check(timeout)
    if info["status"] != "available":
        return info
    try:
        changed = apply(info["sha"])
    except Exception as e:
        return {"status": "failed", "message": f"Update failed: {e}"}
    return {"status": "updated", "sha": info["sha"], "changed": changed,
            "message": f"Updated to {info['sha'][:7]}: " + (", ".join(changed) or "no file changes")}


if __name__ == "__main__":
    print((check() if "--check" in sys.argv else update())["message"])
