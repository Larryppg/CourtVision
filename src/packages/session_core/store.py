import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4


def new_id():
    return uuid4().hex


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True)


def read_frames(store, record):
    if "frames" in record:
        return record["frames"]
    path = store.directory / "media" / record["public"]["id"] / "frames.json"
    return json.loads(path.read_text(encoding="utf-8"))


class Fault(Exception):
    def __init__(self, status, code, message, op_id=None):
        super().__init__(message)
        self.status = status
        self.data = dict(code=code, message=message, op_id=op_id)


def invalid(message):
    return Fault(422, "INVALID_DATA", message)


def absent():
    return Fault(404, "NOT_FOUND", "找不到该资源")


def forbidden(message="角色没有该操作权限"):
    return Fault(403, "FORBIDDEN", message)


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    def __init__(self, directory: Path):
        self.directory = directory
        self.database = directory / "rooms.sqlite3"
        self.notify = None

    def initialize(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        journal = sqlite3.connect(self.database, timeout=10, isolation_level=None)
        try:
            journal.execute("PRAGMA journal_mode = WAL")
        finally:
            journal.close()
        with self.connection(write=True) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS rooms (
                    id TEXT PRIMARY KEY, match_id TEXT NOT NULL UNIQUE, state TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS members (
                    digest TEXT PRIMARY KEY, room_id TEXT NOT NULL REFERENCES rooms(id),
                    actor_id TEXT NOT NULL, role TEXT NOT NULL,
                    media_access INTEGER NOT NULL, expires REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS operations (
                    room_id TEXT NOT NULL REFERENCES rooms(id), actor_id TEXT NOT NULL,
                    op_id TEXT NOT NULL, request TEXT NOT NULL, event TEXT NOT NULL,
                    PRIMARY KEY (room_id, actor_id, op_id)
                );
                CREATE TABLE IF NOT EXISTS media (
                    id TEXT PRIMARY KEY, room_id TEXT NOT NULL UNIQUE REFERENCES rooms(id)
                );
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY, room_id TEXT NOT NULL REFERENCES rooms(id),
                    result TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ball_imports (
                    id TEXT PRIMARY KEY, room_id TEXT NOT NULL REFERENCES rooms(id),
                    actor_id TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ball_segments (
                    track_id TEXT NOT NULL REFERENCES ball_imports(id),
                    first_index INTEGER NOT NULL, actor_id TEXT NOT NULL,
                    digest TEXT NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY(track_id,first_index)
                );
                CREATE TABLE IF NOT EXISTS ball_reviews (
                    room_id TEXT NOT NULL REFERENCES rooms(id), frame_index INTEGER NOT NULL,
                    rev INTEGER NOT NULL, track_id TEXT NOT NULL REFERENCES ball_imports(id),
                    actor_id TEXT NOT NULL, mode TEXT NOT NULL, pixel TEXT,
                    PRIMARY KEY(room_id,frame_index,rev)
                );
                PRAGMA user_version = 1;
            """)
            for row in db.execute("SELECT id, state FROM rooms"):
                state = json.loads(row["state"])
                state["playback"]["playing"] = False
                state["playback_started"] = None
                self.save(db, state)
            for row in db.execute("SELECT id, result FROM jobs"):
                result = json.loads(row["result"])
                if result["job"]["status"] in {"QUEUED", "RUNNING"}:
                    result["job"].update(status="FAILED", error="服务重启中断推理任务，请重新运行")
                    db.execute("UPDATE jobs SET result = ? WHERE id = ?", (encode(result), row["id"]))

    @contextmanager
    def connection(self, write=False, room_changed=None):
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
        if room_changed is not None and self.notify:
            self.notify(room_changed)

    @staticmethod
    def state(db, *, room_id=None, match_id=None, media_id=None):
        if room_id:
            row = db.execute("SELECT state FROM rooms WHERE id = ?", (room_id,)).fetchone()
        elif match_id:
            row = db.execute("SELECT state FROM rooms WHERE match_id = ?", (match_id,)).fetchone()
        else:
            row = db.execute(
                "SELECT state FROM rooms JOIN media ON rooms.id = media.room_id WHERE media.id = ?",
                (media_id,),
            ).fetchone()
        if not row:
            raise absent()
        return json.loads(row["state"])

    @staticmethod
    def save(db, state):
        state["change"] = state.get("change", 0) + 1
        db.execute("UPDATE rooms SET state = ? WHERE id = ?", (encode(state), state["room_id"]))

    @staticmethod
    def member(db, token, room_id):
        if not token or len(token) > 256:
            raise Fault(401, "UNAUTHORIZED", "缺少有效会话")
        row = db.execute(
            "SELECT actor_id, role, media_access, expires FROM members WHERE digest = ? AND room_id = ?",
            (token_digest(token), room_id),
        ).fetchone()
        if not row or row["expires"] <= time.time():
            raise Fault(401, "UNAUTHORIZED", "会话已过期或被撤销")
        return row

    @staticmethod
    def grant(db, state, role, media_access):
        token = secrets.token_urlsafe(32)
        actor = new_id()
        days = 30 if role == "host" else 1
        db.execute("INSERT INTO members VALUES (?, ?, ?, ?, ?, ?)", (
            token_digest(token), state["room_id"], actor, role, media_access, time.time() + 86400 * days,
        ))
        return dict(match_id=state["match"]["id"], room_id=state["room_id"],
                    actor_id=actor, role=role, token=token)

    @staticmethod
    def new_room(name, players, sport):
        match = dict(id=new_id(), name=name, players=players, sport=sport)
        state = dict(
            room_id=new_id(), match=match, seq=0, media=None, rallies=[], annotations={}, branches={},
            calibrations=[], observations=[], revisions=[], playback_started=None,
            playback=dict(position_ms=0, rate=1, playing=False, rev=0),
        )
        return state

    def insert_room(self, db, state):
        db.execute("INSERT INTO rooms VALUES (?, ?, ?)", (state["room_id"], state["match"]["id"], encode(state)))
        return self.grant(db, state, "host", True)

    def create(self, name, players, sport):
        with self.connection(write=True) as db:
            return self.insert_room(db, self.new_room(name, players, sport))
