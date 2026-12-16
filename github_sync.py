"""Two-way snapshot sync. The private GitHub repo is a transport, not a server.

Only inventory and print tables cross devices. Local settings, slicer files,
AMS mappings and GitHub credentials stay on the Windows machine.
"""

import base64
import hashlib
import json
import os
import sqlite3
import threading
import time
from contextlib import closing
from datetime import datetime
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from core import DATA_DIR, DB_PATH

TABLES = ("filaments", "rolls", "spares", "groups", "prints", "print_items")
DELETE_ORDER = tuple(reversed(TABLES))
FILE = "tracker/snapshot.json"
SERVICE = "Filament Tracker Personal GitHub sync"
CONFIG = os.path.join(DATA_DIR, "github-sync.json")
STATE = os.path.join(DATA_DIR, "github-sync-state.json")


def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def write_json(path, data):
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def validate_snapshot(data):
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError("Unsupported tracker snapshot format")
    if set(data.get("tables", {})) != set(TABLES):
        raise ValueError("Incomplete tracker snapshot")
    for name in TABLES:
        if not isinstance(data["tables"][name], list):
            raise ValueError("Invalid table: " + name)
        if any(not isinstance(row, dict) or not isinstance(row.get("id"), int)
               for row in data["tables"][name]):
            raise ValueError("Invalid rows: " + name)


def read_tables(db):
    return {name: [dict(row) for row in db.execute(
        f"SELECT * FROM {name} ORDER BY id")] for name in TABLES}


def local_snapshot(path=DB_PATH):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        db.execute("BEGIN")
        return {"schema": 1, "tables": read_tables(db)}
    finally:
        db.close()


def digest(data):
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def install_snapshot(data, expected_digest, path=DB_PATH):
    """Only replace an unchanged database; never erase an in-flight GUI edit."""
    validate_snapshot(data)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    try:
        backup_dir = os.path.join(os.path.dirname(path), "backups")
        os.makedirs(backup_dir, exist_ok=True)
        backup_path = os.path.join(backup_dir, "before-sync-" +
                                   datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".db")
        with closing(sqlite3.connect(backup_path)) as destination:
            db.backup(destination)
        db.execute("PRAGMA foreign_keys = OFF")
        db.execute("BEGIN IMMEDIATE")
        current = {"schema": 1, "tables": read_tables(db)}
        if digest(current) != expected_digest:
            raise RuntimeError("Local changes occurred during sync; retry")
        for name in DELETE_ORDER:
            db.execute(f"DELETE FROM {name}")
        for name in TABLES:
            columns = {r["name"] for r in db.execute(f"PRAGMA table_info({name})")}
            for row in data["tables"][name]:
                if not set(row).issubset(columns):
                    raise ValueError("The remote data requires a newer app")
                keys = list(row)
                db.execute(f"INSERT INTO {name} ({','.join(keys)}) "
                           f"VALUES ({','.join('?' for _ in keys)})",
                           [row[k] for k in keys])
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Remote data has invalid references")
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def request(repo, branch, token, method="GET", data=None, sha=None):
    owner, name = repo.split("/")
    url = ("https://api.github.com/repos/" + quote(owner, safe="") + "/" +
           quote(name, safe="") + "/contents/" + FILE + "?ref=" +
           quote(branch, safe=""))
    headers = {"Accept": "application/vnd.github+json",
               "Authorization": "Bearer " + token,
               "User-Agent": "FilamentTracker-Personal"}
    if method == "PUT":
        url = url.split("?ref=")[0]
        body = {"message": "Update filament tracker data", "branch": branch,
                "content": base64.b64encode(json.dumps(data, ensure_ascii=False,
                     separators=(",", ":")).encode("utf-8")).decode("ascii")}
        if sha:
            body["sha"] = sha
        headers["Content-Type"] = "application/json"
        payload = json.dumps(body).encode("utf-8")
    else:
        payload = None
    req = Request(url, payload, headers, method=method)
    try:
        with urlopen(req, timeout=25) as reply:
            result = json.load(reply)
    except HTTPError as exc:
        if method == "GET" and exc.code == 404:
            return None, None
        if exc.code in (409, 422):
            raise RuntimeError("GitHub data changed; retry sync") from exc
        raise RuntimeError(f"GitHub HTTP {exc.code}") from exc
    if method == "GET":
        remote = json.loads(base64.b64decode(result["content"]).decode("utf-8"))
        validate_snapshot(remote)
        return remote, result["sha"]
    return data, result["content"]["sha"]


class Synchronizer:
    def __init__(self, path=DB_PATH):
        self.path = path
        self.lock = threading.Lock()
        self.status = "Not configured"
        self.last_check = 0
        self.last_attempt = 0
        self.running = False

    def configure(self, repo, branch, token):
        import keyring
        repo = repo.strip()
        branch = branch.strip()
        if len(repo.split("/")) != 2 or not all(repo.split("/")):
            raise ValueError("Enter repository as owner/name")
        if not branch or "/" in branch or ".." in branch:
            raise ValueError("Enter a valid branch name")
        if token:
            keyring.set_password(SERVICE, repo, token.strip())
        elif not keyring.get_password(SERVICE, repo):
            raise ValueError("Enter a GitHub token")
        old = read_json(CONFIG)
        write_json(CONFIG, {"repo": repo, "branch": branch})
        if old != {"repo": repo, "branch": branch}:
            write_json(STATE, {})
        self.status = "Configured; checking GitHub"
        self.last_check = 0

    def info(self):
        config = read_json(CONFIG)
        return {"repo": config.get("repo", ""), "branch": config.get("branch", ""),
                "status": self.status}

    def sync_once(self):
        import keyring
        with self.lock:
            config = read_json(CONFIG)
            if not config.get("repo"):
                return self.info()
            repo, branch = config["repo"], config["branch"]
            token = keyring.get_password(SERVICE, repo)
            if not token:
                raise RuntimeError("GitHub token missing from Windows Credential Manager")
            local = local_snapshot(self.path)
            local_hash = digest(local)
            remote, remote_sha = request(repo, branch, token)
            state = read_json(STATE)
            if remote is None:
                if state.get("sha"):
                    raise RuntimeError("Remote snapshot was deleted; nothing was overwritten")
                _, remote_sha = request(repo, branch, token, "PUT", local)
                write_json(STATE, {"sha": remote_sha, "digest": local_hash})
                self.status = "Uploaded to GitHub"
            elif state.get("sha") is None:
                # An existing remote must never silently replace a populated database.
                if local["tables"]["filaments"] or local["tables"]["prints"]:
                    raise RuntimeError("Remote data exists: choose which copy to keep")
                install_snapshot(remote, local_hash, self.path)
                write_json(STATE, {"sha": remote_sha, "digest": digest(remote)})
                self.status = "Downloaded from GitHub"
            elif remote_sha == state["sha"]:
                if local_hash != state["digest"]:
                    _, new_sha = request(repo, branch, token, "PUT", local, remote_sha)
                    write_json(STATE, {"sha": new_sha, "digest": local_hash})
                    self.status = "Uploaded to GitHub"
                else:
                    self.status = "Up to date"
            elif local_hash == state["digest"]:
                install_snapshot(remote, local_hash, self.path)
                write_json(STATE, {"sha": remote_sha, "digest": digest(remote)})
                self.status = "Downloaded from GitHub"
            elif digest(remote) == local_hash:
                write_json(STATE, {"sha": remote_sha, "digest": local_hash})
                self.status = "Up to date"
            else:
                raise RuntimeError("Sync conflict: local and GitHub data both changed")
            self.last_check = time.monotonic()
            return self.info()

    def choose(self, source):
        import keyring
        if source not in ("local", "remote"):
            raise ValueError("Choose local or remote")
        with self.lock:
            config = read_json(CONFIG)
            token = keyring.get_password(SERVICE, config["repo"])
            local = local_snapshot(self.path)
            remote, sha = request(config["repo"], config["branch"], token)
            if remote is None:
                raise RuntimeError("No remote snapshot")
            if source == "local":
                _, sha = request(config["repo"], config["branch"], token,
                                 "PUT", local, sha)
                write_json(STATE, {"sha": sha, "digest": digest(local)})
            else:
                install_snapshot(remote, digest(local), self.path)
                write_json(STATE, {"sha": sha, "digest": digest(remote)})
            self.status = "Resolved; up to date"
            return self.info()

    def run(self):
        self.running = True
        while self.running:
            try:
                if read_json(CONFIG).get("repo"):
                    now = time.monotonic()
                    # Push local changes quickly; otherwise check the remote hourly.
                    changed = (read_json(STATE).get("digest") !=
                               digest(local_snapshot(self.path)))
                    if (now - self.last_check >= 3600 or changed) and now - self.last_attempt >= 60:
                        self.last_attempt = now
                        self.sync_once()
                        self.last_attempt = 0
            except Exception as exc:
                self.status = str(exc)
            time.sleep(5)
