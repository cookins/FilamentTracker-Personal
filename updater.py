"""Stage verified public GitHub Release builds and replace the Windows exe."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import threading
from contextlib import closing
from urllib.request import Request, urlopen

from core import DATA_DIR
from version import VERSION

LATEST = "https://api.github.com/repos/cookins/FilamentTracker-Personal/releases/latest"
ASSET = "Filament-Tracker-Personal.exe"
SCRIPT = r'''param([string]$Target, [string]$Staged, [int]$OldPid)
$ErrorActionPreference = 'Stop'
foreach ($i in 1..150) {
    if (-not (Get-Process -Id $OldPid -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 200
}
if (Get-Process -Id $OldPid -ErrorAction SilentlyContinue) { exit 1 }
$Previous = "$Target.previous"
try {
    Move-Item -LiteralPath $Target -Destination $Previous -Force
    Move-Item -LiteralPath $Staged -Destination $Target -Force
    Start-Process -FilePath $Target -ArgumentList '--minimized'
    Remove-Item -LiteralPath $Previous -Force -ErrorAction SilentlyContinue
} catch {
    if (-not (Test-Path -LiteralPath $Target) -and (Test-Path -LiteralPath $Previous)) {
        Move-Item -LiteralPath $Previous -Destination $Target -Force
    }
    exit 1
}
'''


def version_parts(value):
    if not value.startswith("v"):
        return ()
    try:
        parts = tuple(int(x) for x in value[1:].split("."))
    except ValueError:
        return ()
    return parts if len(parts) == 3 else ()


def latest_build():
    req = Request(LATEST, headers={"Accept": "application/vnd.github+json",
                                    "User-Agent": "FilamentTracker-Personal"})
    with urlopen(req, timeout=15) as reply:
        release = json.load(reply)
    if release.get("draft") or release.get("prerelease"):
        return None
    if version_parts(release.get("tag_name", "")) <= version_parts("v" + VERSION):
        return None
    for item in release.get("assets", []):
        checksum = item.get("digest", "")
        if item.get("name") == ASSET and checksum.startswith("sha256:"):
            return item["browser_download_url"], checksum[7:]
    return None


def stage(url, expected_hash):
    folder = os.path.join(DATA_DIR, "updates")
    os.makedirs(folder, exist_ok=True)
    part = os.path.join(folder, ASSET + ".part")
    ready = os.path.join(folder, ASSET)
    req = Request(url, headers={"User-Agent": "FilamentTracker-Personal"})
    sha = hashlib.sha256()
    with urlopen(req, timeout=60) as reply, open(part, "wb") as out:
        while True:
            chunk = reply.read(1024 * 1024)
            if not chunk:
                break
            sha.update(chunk)
            out.write(chunk)
    if sha.hexdigest().lower() != expected_hash.lower():
        os.remove(part)
        raise ValueError("The downloaded update did not match the GitHub checksum")
    os.replace(part, ready)
    return ready


def replace_on_exit(staged):
    if not getattr(sys, "frozen", False) or sys.platform != "win32":
        return False
    script = os.path.join(DATA_DIR, "updates", "install.ps1")
    with open(script, "w", encoding="utf-8") as file:
        file.write(SCRIPT)
    subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                      "-File", script, "-Target", sys.executable,
                      "-Staged", staged, "-OldPid", str(os.getpid())],
                     creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS,
                     close_fds=True)
    return True


def check_in_background(api):
    """Installed builds update in the background; source checkouts never do."""
    if not getattr(sys, "frozen", False) or sys.platform != "win32":
        return

    def work():
        while True:
            try:
                release = latest_build()
                if release:
                    staged = stage(*release)
                    folder = os.path.join(DATA_DIR, "backups")
                    os.makedirs(folder, exist_ok=True)
                    with closing(sqlite3.connect(api._store.path)) as source, \
                         closing(sqlite3.connect(os.path.join(folder, "before-update.db"))) as dest:
                        source.backup(dest)
                    if replace_on_exit(staged) and api._quit_for_update:
                        api._quit_for_update()
                        return
            except Exception as exc:
                api._update_error = str(exc)
            if threading.Event().wait(6 * 3600):
                return

    threading.Thread(target=work, daemon=True, name="release-updater").start()
