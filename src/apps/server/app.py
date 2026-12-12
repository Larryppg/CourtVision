import asyncio
import csv
import io
import json
import os
import secrets
import time
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, Header, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt
from starlette.concurrency import run_in_threadpool

from src.apps.server import ball_track
from src.apps.server.example import open_rally19, recovered_seed
from src.apps.server.example_status import example_status
from src.apps.server.invite_qr import lan_qr
from src.apps.server.jobs import DEFAULT_MODEL_PATH, InferenceJobs
from src.apps.server.video_analysis import LocalAnalysis, register_analysis
from src.apps.server.tracking_review import reviewed_job
from src.apps.server.shots import read_shots, similar_shots
from src.apps.server.reporting import branch_rally, in_interval, near_team_for, report_annotations, scoped_shots, selected_pair
from src.apps.server.review_card import render_report
from src.apps.server.media import MAX_BYTES, read_frames, read_upload, video_path
from src.packages.analytics.replay import analytics, tactics
from src.packages.analytics.tracking import tracking_analytics
from src.packages.contracts import check
from src.packages.geometry.court import COURT, build_calibration
from src.packages.session_core.commands import (action_id, assemble_revision, branch_samples, command, host,
                                                require_time, resolve_frame, snapshot, source_media)
from src.packages.session_core.store import Fault, Store, absent, forbidden, invalid, new_id

Auth = Annotated[str | None, Header(alias="Authorization")]
FEATURES = dict(vision=False, fusion=False, live=False, studio=False)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Create(Input):
    name: str = Field(min_length=1, max_length=120)
    players: list[str] = Field(min_length=4, max_length=4)


class Invite(Input):
    role: Literal["editor", "viewer"]
    media_access: bool = False


class Join(Input):
    token: str


class Rally(Input):
    id: str | None = Field(default=None, min_length=1, max_length=100)
    start_ms: StrictInt
    end_ms: StrictInt


class ResourceEdit(Input):
    base_rev: StrictInt = Field(ge=0)
    op_id: str = Field(min_length=1, max_length=100)


class BallMark(Input):
    frame_id: str = Field(min_length=1)
    pixel: tuple[float, float]


class ShotEdit(ResourceEdit):
    rally_id: str = Field(min_length=1, max_length=100)
    frame_id: str = Field(min_length=1)
    hitter_id: str | None = None
    hitter_confirmed: bool = False
    hitting_team: Literal["A", "B"] | None = None
    stroke: str | None = Field(None, max_length=80)
    landing_zone: str | None = None
    outcome: Literal["won", "lost", "saved"] | None = None
    outcome_team: Literal["A", "B"] | None = None
    note: str = Field("", max_length=2000)
    adjustment: str = Field("", max_length=2000)
    zones: dict[str, str] = Field(default_factory=dict, max_length=4)
    ball_marks: list[BallMark] = Field(default_factory=list, max_length=64)


class SideEdit(ResourceEdit):
    near_team: Literal["A", "B"]


class ShotActionEdit(ResourceEdit):
    text: str = Field(min_length=1, max_length=2000)


class Calibrate(Input):
    start_ms: StrictInt
    end_ms: StrictInt
    fit_points: list[dict]
    check_points: list[dict]


class Point(Input):
    player_id: str
    foot_px: tuple[float, float] | None = None
    state: Literal["observed", "missing", "ambiguous"]
    candidate_job_id: str | None = Field(default=None, min_length=1, max_length=100)
    candidate_id: str | None = Field(default=None, min_length=1, max_length=100)
    replace_binding: bool = False


class Observations(Input):
    frame_id: str
    points: list[Point] = Field(min_length=1, max_length=4)


class RevisionBase(Input):
    base_rev: StrictInt = Field(ge=0)


class Publish(RevisionBase):
    op_id: str | None = Field(default=None, min_length=1, max_length=100)


class JobRequest(Input):
    orientation: Literal["rear", "court", "near", "left", "right", "net"] = "rear"
    divider: float = Field(default=.5, gt=0, lt=1)
    net: tuple[tuple[float, float], tuple[float, float]] | None = None
    interval_ms: StrictInt = Field(default=0, ge=0, le=2000)
    start_ms: StrictInt = Field(default=0, ge=0)
    end_ms: StrictInt | None = Field(default=None, ge=0)


def bearer(header):
    scheme, _, value = (header or "").partition(" ")
    return value if scheme.lower() == "bearer" else ""


def create_app(data_dir=None):
    store = Store(Path(data_dir or os.getenv("DATA_DIR", "local-data")).resolve())
    tickets = {}
    listeners: dict[str, set[asyncio.Event]] = {}
    model = os.getenv("MODEL_PATH") or DEFAULT_MODEL_PATH
    enabled = os.getenv("VISION_ENABLED")
    features = {**FEATURES, "vision": Path(model).is_file() if enabled is None else enabled.lower() in {"true", "1"}}
    features["ball_track"] = os.getenv("BALL_TRACK_ENABLED", "true").lower() in {"true", "1"}
    features["flight"] = os.getenv("FLIGHT_ENABLED", "true").lower() in {"true", "1"}
    clean = os.getenv("CLEAN_ANALYSIS", "false").lower() in {"true","1"}
    features["clean_analysis"] = clean
    jobs = InferenceJobs(store, features["vision"], model)
    analysis = LocalAnalysis(store, features)

    def wake_room(room_id):
        for listener in listeners.get(room_id, ()):
            listener.set()

    @asynccontextmanager
    async def lifespan(_app):
        store.initialize()
        loop = asyncio.get_running_loop()
        store.notify = lambda room_id: loop.call_soon_threadsafe(wake_room, room_id)
        try:
            yield
        finally:
            store.notify = None
            tickets.clear()
            await run_in_threadpool(jobs.close)
            await run_in_threadpool(analysis.close)

    api = FastAPI(title="CourtVision", version="0.1.0", lifespan=lifespan)

    @api.exception_handler(Fault)
    async def fault_response(_request, exc):
        return JSONResponse(exc.data, status_code=exc.status)

    @api.exception_handler(RequestValidationError)
    async def request_error(_request, _exc):
        err = invalid("请求字段无效或缺失")
        return JSONResponse(err.data, status_code=err.status)

    @api.exception_handler(ValueError)
    async def value_error(_request, exc):
        err = invalid(str(exc))
        return JSONResponse(err.data, status_code=err.status)

    @api.middleware("http")
    async def limit_upload(request: Request, call_next):
        if clean and request.method == "POST" and (
                request.url.path.startswith("/api/v1/examples/") or
                request.url.path.rstrip("/").endswith(("/ball-track", "/ball-track/example"))):
            return JSONResponse(Fault(403, "FORBIDDEN", "纯原片模式禁用示例及预计算包").data, status_code=403)
        if request.method == "POST" and request.url.path.endswith(("/media", "/ball-track")):
            maximum = 32 * 1024**2 if request.url.path.endswith("/ball-track") else MAX_BYTES + 1024 * 1024
            length = request.headers.get("content-length", "")
            if not length.isdecimal():
                return JSONResponse(invalid("上传需要有效 Content-Length").data, status_code=422)
            if int(length) > maximum:
                err = Fault(413, "MEDIA_TOO_LARGE", "文件超过上传上限")
                return JSONResponse(err.data, status_code=err.status)
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "private, no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
        return response

    def lookup(db, authorization, **key):
        state = store.state(db, **key)
        if clean and state["media"] and not state["media"].get("clean_analysis"):
            raise Fault(403, "FORBIDDEN", "纯原片模式请新建比赛并导入原片")
        return state, store.member(db, bearer(authorization), state["room_id"])

    register_analysis(api, analysis, lookup)
    if not clean:
        from src.apps.server.showcase import router as showcase
        api.include_router(showcase, prefix="/api/v1/showcase")

    @api.get("/api/v1/health")
    def health():
        return dict(status="ok", features=features, vision=jobs.readiness())

    @api.get("/api/v1/examples/status")
    def available_examples():
        if clean:
            return {k: dict(ready=False, missing=[], error="纯原片模式已禁用示例")
                    for k in ("doubles-review", "rally-19")}
        return example_status()

    @api.post("/api/v1/examples/rally-19", status_code=201)
    def open_example():
        return open_rally19(store)

    @api.post("/api/v1/examples/doubles-review", status_code=201)
    def open_doubles_example():
        from src.apps.server.doubles_example import open_doubles_review
        return open_doubles_review(store)

    @api.post("/api/v1/matches", status_code=201)
    def create(body: Create):
        names = [value.strip() for value in body.players]
        name = body.name.strip()
        if not name or any(not n or len(n) > 60 for n in names):
            raise invalid("请输入比赛名和四个有效球员名称")
        players = [check("Player", dict(id=new_id(), name=n, team="A" if i < 2 else "B"))
                   for i, n in enumerate(names)]
        return store.create(name, players, check("SportConfig", COURT))

    @api.post("/api/v1/rooms/{room_id}/invites")
    def invite(room_id: str, body: Invite, request: Request, authorization: Auth = None):
        with store.connection(write=True) as db:
            state, member = lookup(db, authorization, room_id=room_id)
            host(member)
            grant = store.grant(db, state, body.role, body.media_access)
        qr = lan_qr(request.headers.get("origin", ""), request.headers.get("host", ""), room_id, grant["token"])
        if qr:
            grant["qr"] = qr
        return grant

    @api.post("/api/v1/rooms/{room_id}/join")
    def join(room_id: str, body: Join):
        with store.connection() as db:
            state = store.state(db, room_id=room_id)
            member = store.member(db, body.token, room_id)
            return dict(room_id=room_id, match_id=state["match"]["id"], token=body.token,
                        actor_id=member["actor_id"], role=member["role"])

    @api.delete("/api/v1/rooms/{room_id}/members/{actor_id}", status_code=204)
    def revoke(room_id: str, actor_id: str, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            _, member = lookup(db, authorization, room_id=room_id)
            host(member)
            if actor_id == member["actor_id"]:
                raise invalid("不能撤销房主自身会话")
            db.execute("DELETE FROM members WHERE room_id = ? AND actor_id = ?", (room_id, actor_id))

    @api.get("/api/v1/rooms/{room_id}/snapshot")
    def read_snapshot(room_id: str, authorization: Auth = None):
        with store.connection() as db:
            return snapshot(*lookup(db, authorization, room_id=room_id))

    @api.post("/api/v1/matches/{match_id}/media", status_code=201)
    async def upload(match_id: str, file: UploadFile = File(), source: str = Form(), rights: str = Form(),
                     confirm: bool = Form(), synthetic: bool = Form(False), authorization: Auth = None):
        def accept_upload():
            with store.connection() as db:
                state, member = lookup(db, authorization, match_id=match_id)
                host(member)
                if state["media"]:
                    raise Fault(409, "STALE_REV", "比赛已有参考视频")
            if not confirm or not source.strip() or not rights.strip() or max(len(source), len(rights)) > 1000:
                raise invalid("请填写视频来源、授权范围并确认")
            media_id = new_id()
            directory = store.directory / "media" / media_id
            entered = False
            try:
                record = read_upload(file.file, directory, media_id, match_id,
                                     dict(source=source.strip(), rights=rights.strip(), synthetic=synthetic),
                                     synthetic)
                with store.connection(write=True, room_changed=state["room_id"]) as db:
                    state, member = lookup(db, authorization, match_id=match_id)
                    host(member)
                    if state["media"]:
                        raise Fault(409, "STALE_REV", "比赛已有参考视频")
                    record["clean_analysis"] = clean
                    record["provenance"]["clean_analysis"] = clean
                    state["media"] = record
                    db.execute("INSERT INTO media VALUES (?, ?)", (media_id, state["room_id"]))
                    store.save(db, state)
                entered = True
                return record["public"]
            finally:
                if not entered and directory.is_dir():
                    for name in ("original", "original.mp4", "original.webm", "proxy.mp4", "frames.json"):
                        (directory / name).unlink(missing_ok=True)
                    directory.rmdir()

        return await run_in_threadpool(accept_upload)

    @api.get("/api/v1/media/{media_id}/pts")
    def pts(media_id: str, authorization: Auth = None,
            start_ms: int = Query(0, ge=0), end_ms: int | None = Query(None, ge=0)):
        with store.connection() as db:
            state, member = lookup(db, authorization, media_id=media_id)
            source_media(state, member)
            record = state["media"]
        if end_ms is not None and end_ms < start_ms:
            raise invalid("时间范围倒序")
        return dict(frames=[f for f in read_frames(store, record)
                            if start_ms <= f["t_ms"] and (end_ms is None or f["t_ms"] <= end_ms)],
                    browser_offset_ms=record["offset"])

    @api.post("/api/v1/media/{media_id}/ticket")
    async def media_ticket(media_id: str, authorization: Auth = None):
        with store.connection() as db:
            state, member = lookup(db, authorization, media_id=media_id)
            source_media(state, member)
        now = time.time()
        for key in [key for key, value in tickets.items() if value[2] <= now]:
            tickets.pop(key, None)
        ticket = secrets.token_urlsafe(24)
        tickets[ticket] = (media_id, bearer(authorization), min(member["expires"], now + 43200))
        return dict(ticket=ticket)

    @api.get("/api/v1/media/{media_id}/stream")
    async def stream(media_id: str, ticket: str | None = None, authorization: Auth = None):
        if ticket:
            binding = tickets.get(ticket)
            if not binding or binding[0] != media_id or binding[2] <= time.time():
                raise Fault(401, "UNAUTHORIZED", "视频访问令牌已失效")
            authorization = "Bearer " + binding[1]
        with store.connection() as db:
            state, member = lookup(db, authorization, media_id=media_id)
            source_media(state, member)
            record = state["media"]
        return FileResponse(video_path(store, record, "playback"),
                            media_type=record["mime"])

    @api.post("/api/v1/rooms/{room_id}/rallies")
    def upsert_rally(room_id: str, body: Rally, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = lookup(db, authorization, room_id=room_id)
            host(member)
            media = source_media(state, member)
            require_time(body.start_ms, media)
            require_time(body.end_ms, media)
            if body.start_ms >= body.end_ms:
                raise invalid("回合结束必须晚于开始")
            item = check("Rally", dict(id=body.id or new_id(), media_id=media["id"],
                                       start_ms=body.start_ms, end_ms=body.end_ms))
            if any(branch_rally(b["value"], state) == item["id"] and not in_interval(b["value"], item)
                   for b in state["branches"].values()):
                raise invalid("回合范围必须包含已关联方案的原始帧")
            if any(a.get("shot", {}).get("rally_id") == item["id"]
                   and not item["start_ms"] <= a["t_ms"] <= item["end_ms"] for a in state["annotations"].values()):
                raise invalid("回合范围必须包含已记录的击球帧")
            marks = [m for a in state["annotations"].values() if a.get("shot", {}).get("rally_id") == item["id"]
                     for m in a["shot"].get("ball_marks", [])]
            if marks:
                frames = read_frames(store, state["media"])
                if any(not item["start_ms"] <= resolve_frame(frames, m["frame_id"])["t_ms"] <= item["end_ms"]
                       for m in marks):
                    raise invalid("回合范围必须包含已记录的羽球观测帧")
            state["rallies"] = sorted([p for p in state["rallies"] if p["id"] != item["id"]] + [item],
                                      key=lambda p: p["start_ms"])
            store.save(db, state)
            return item

    @api.delete("/api/v1/rooms/{room_id}/rallies/{rally_id}", status_code=204)
    def delete_rally(room_id: str, rally_id: str, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = lookup(db, authorization, room_id=room_id)
            host(member)
            if not any(p["id"] == rally_id for p in state["rallies"]):
                raise absent()
            if any(b["value"].get("rally_id") == rally_id for b in state["branches"].values()):
                raise invalid("该回合仍有关联的战术方案")
            if any(a.get("shot", {}).get("rally_id") == rally_id for a in state["annotations"].values()):
                raise invalid("该回合仍有逐拍记录，请先把记录移至其他回合")
            state["rallies"] = [p for p in state["rallies"] if p["id"] != rally_id]
            state.get("rally_sides", {}).pop(rally_id, None)
            store.save(db, state)

    def ball_access(db, room_id, authorization, *, edit=False):
        state, member = lookup(db, authorization, room_id=room_id)
        source_media(state, member)
        if edit and not features["ball_track"]:
            raise Fault(503, "PROVIDER_UNAVAILABLE", "本机已关闭球路导入与纠错")
        if edit and member["role"] == "viewer":
            raise forbidden()
        return state, member

    @api.get("/api/v1/rooms/{room_id}/flight")
    def get_flight(room_id: str, authorization: Auth = None):
        with store.connection() as db:
            state, _ = ball_access(db, room_id, authorization)
            if not features["flight"]:
                return dict(enabled=False)
            from src.apps.server.flight import read_flight
            return read_flight(store, db, state, features["ball_track"])

    @api.get("/api/v1/rooms/{room_id}/ball-track")
    def get_ball_track(room_id: str, authorization: Auth = None):
        with store.connection() as db:
            state, _ = ball_access(db, room_id, authorization)
            track = None
            if features["ball_track"] and state.get("ball_track"):
                track = ball_track.read_track(db, state, read_frames(store, state["media"]))
            return dict(enabled=features["ball_track"], track=track,
                        example_available=features["ball_track"] and ball_track.has_example(state["media"]))

    @api.post("/api/v1/rooms/{room_id}/ball-track/example")
    def import_ball_example(room_id: str, body: RevisionBase, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = ball_access(db, room_id, authorization, edit=True)
            host(member)
            if not ball_track.has_example(state["media"]):
                raise Fault(404, "NOT_FOUND", "未找到适用于本片的已准备球路")
            try:
                prepared = ball_track.Bundle.model_validate_json(ball_track.R10_BUNDLE.read_bytes())
            except (OSError, ValueError) as exc:
                raise invalid("本地离线球路文件不完整，请重新生成") from exc
            if prepared.source.sha256 != ball_track.R10_SHA:
                raise invalid("已准备的离线结果与 Rally 10 后场原片哈希不符")
            frames = read_frames(store, state["media"])
            ball_track.import_bundle(store, db, state, member["actor_id"],
                                     ball_track.ImportRequest(bundle=prepared, base_rev=body.base_rev), frames)
            return dict(enabled=True, track=ball_track.read_track(db, state, frames), example_available=True)

    @api.post("/api/v1/rooms/{room_id}/ball-track")
    def put_ball_track(room_id: str, body: ball_track.ImportRequest, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = ball_access(db, room_id, authorization, edit=True)
            if state["media"].get("clean_analysis"):
                raise forbidden("纯原片房间不接受外部候选包")
            host(member)
            frames = read_frames(store, state["media"])
            ball_track.import_bundle(store, db, state, member["actor_id"], body, frames)
            return dict(enabled=True, track=ball_track.read_track(db, state, frames))

    @api.put("/api/v1/rooms/{room_id}/ball-track/frames/{frame_index}")
    def update_ball_frame(room_id: str, frame_index: int, body: ball_track.Correction, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = ball_access(db, room_id, authorization, edit=True)
            ball_track.review_frame(store, db, state, member["actor_id"], frame_index, body)
            return dict(enabled=True, track=ball_track.read_track(db, state, read_frames(store, state["media"])))

    @api.get("/api/v1/rooms/{room_id}/shots")
    def list_shots(room_id: str, authorization: Auth = None):
        with store.connection() as db:
            state, member = lookup(db, authorization, room_id=room_id)
            source_media(state, member)
            return dict(shots=read_shots(store, db, state), sides=state.get("rally_sides", {}))

    @api.put("/api/v1/rooms/{room_id}/shots/{shot_id}")
    def save_shot(room_id: str, shot_id: str, body: ShotEdit, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = lookup(db, authorization, room_id=room_id)
            media = source_media(state, member)
            frame = resolve_frame(read_frames(store, state["media"]), body.frame_id)
            shot = body.model_dump(mode="json", exclude={"op_id", "base_rev"})
            hitter = next((p for p in state["match"]["players"] if p["id"] == body.hitter_id), None)
            if hitter and shot["hitter_confirmed"] and shot["hitting_team"] is None:
                shot["hitting_team"] = hitter["team"]
            if shot["outcome"] and "outcome_team" not in body.model_fields_set:
                shot["outcome_team"] = shot["hitting_team"]
            old = state["annotations"].get(shot_id)
            payload = dict(id=shot_id, media_id=media["id"], t_ms=frame["t_ms"], pixel_norm=None,
                           actor_id=old["actor_id"] if old else member["actor_id"], rev=body.base_rev,
                           text=body.note.strip() or body.stroke or "击球标记", shot=shot)
            command(store, db, state, member, dict(op_id=body.op_id, resource_id=shot_id, room_id=room_id,
                    actor_id=member["actor_id"], base_rev=body.base_rev, type="annotation.upsert", payload=payload))
            return next(s for s in read_shots(store, db, state) if s["id"] == shot_id)

    @api.put("/api/v1/rooms/{room_id}/rallies/{rally_id}/side")
    def save_rally_side(room_id: str, rally_id: str, body: SideEdit, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = lookup(db, authorization, room_id=room_id)
            command(store, db, state, member, dict(op_id=body.op_id, resource_id=rally_id, room_id=room_id,
                    actor_id=member["actor_id"], base_rev=body.base_rev, type="rally.side",
                    payload=dict(rally_id=rally_id, near_team=body.near_team, rev=body.base_rev)))
            return state["rally_sides"][rally_id]

    @api.put("/api/v1/rooms/{room_id}/shots/{shot_id}/action")
    def save_action(room_id: str, shot_id: str, body: ShotActionEdit, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = lookup(db, authorization, room_id=room_id)
            media = source_media(state, member)
            parent = state["annotations"].get(shot_id, {})
            if not parent.get("shot"):
                raise absent()
            actor = member["actor_id"]
            rid = action_id(room_id, shot_id, actor)
            command(store, db, state, member, dict(op_id=body.op_id, room_id=room_id, actor_id=actor,
                    resource_id=rid, base_rev=body.base_rev, type="annotation.upsert", payload=dict(
                    id=rid, media_id=media["id"], actor_id=actor, t_ms=parent["t_ms"], pixel_norm=None,
                    shot_ref=shot_id, rev=body.base_rev, text=body.text.strip())))
            a = state["annotations"][rid]
            return dict(id=rid, actor_id=actor, shot_id=shot_id, rev=a["rev"], text=a["text"],
                        frame_id=parent["shot"]["frame_id"], t_ms=parent["t_ms"])

    @api.get("/api/v1/rooms/{room_id}/shots/{shot_id}/similar")
    def similar(room_id: str, shot_id: str, authorization: Auth = None, criteria: str = "team,hitter_depth,pair_zones"):
        with store.connection() as db:
            state, member = lookup(db, authorization, room_id=room_id)
            source_media(state, member)
            return similar_shots(read_shots(store, db, state), shot_id, criteria)

    @api.get("/api/v1/rooms/{room_id}/shots/{shot_id}/export")
    def export_shot(room_id: str, shot_id: str, authorization: Auth = None):
        with store.connection() as db:
            state, member = lookup(db, authorization, room_id=room_id)
            source_media(state, member)
            shot = next((s for s in read_shots(store, db, state) if s["id"] == shot_id), None)
            if not shot:
                raise absent()
            if features["ball_track"] and state.get("ball_track"):
                trajectory = ball_track.read_track(db, state, read_frames(store, state["media"]))
                evidence = next((r for r in trajectory["rows"] if r["frame_id"] == shot["frame_id"]), None)
                if evidence:
                    shot["ball_track_evidence"] = {**{k:v for k,v in trajectory.items() if k != "rows"},
                                                   "frame": evidence}
            return JSONResponse(dict(match_id=state["match"]["id"], room_id=room_id, shot=shot,
                                provenance=state["media"]["provenance"], players=state["match"]["players"]),
                                headers={"Content-Disposition": "attachment; filename=courtvision-shot.json"})

    @api.post("/api/v1/rooms/{room_id}/commands")
    def submit(room_id: str, body: dict, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = lookup(db, authorization, room_id=room_id)
            if not features["flight"] and body.get("type") in ("flight.anchor", "flight.color"):
                raise Fault(503, "PROVIDER_UNAVAILABLE", "本机已关闭虚拟球路")
            return command(store, db, state, member, body)

    @api.websocket("/api/v1/rooms/{room_id}/ws")
    async def room_socket(ws: WebSocket, room_id: str):
        origin = ws.headers.get("origin")
        allowed = {o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()}
        if origin and origin not in allowed and urlsplit(origin).netloc != ws.headers.get("host"):
            await ws.close(code=1008)
            return
        await ws.accept()
        receive = wakeup = None
        changed = asyncio.Event()
        try:
            payload = await asyncio.wait_for(ws.receive_json(), timeout=8)
            token = payload.get("token", "") if isinstance(payload, dict) else ""
            if not isinstance(token, str):
                raise forbidden()
            with store.connection() as db:
                state = store.state(db, room_id=room_id)
                member = store.member(db, token, room_id)
                initial = snapshot(state, member)
            seq, change = state["seq"], state.get("change", 0)
            listeners.setdefault(room_id, set()).add(changed)
            await ws.send_json(dict(type="snapshot", data=initial))
            receive = asyncio.create_task(ws.receive_json())
            wakeup = asyncio.create_task(changed.wait())
            while True:
                done, _ = await asyncio.wait({receive, wakeup}, timeout=.75, return_when=asyncio.FIRST_COMPLETED)
                # A reload may close the socket at the same time a flight edit
                # wakes the room. Observe disconnects before attempting a send.
                if receive in done:
                    inbound = receive.result()
                if wakeup in done:
                    changed.clear()
                    wakeup = asyncio.create_task(changed.wait())
                with store.connection() as db:
                    member = store.member(db, token, room_id)
                    state = store.state(db, room_id=room_id)
                    latest_change = state.get("change", 0)
                    latest_seq = state["seq"]
                    events = []
                    if latest_seq == seq + 1:
                        rows = db.execute("SELECT event FROM operations WHERE room_id = ? ORDER BY rowid DESC LIMIT 1",
                                          (room_id,)).fetchall()
                        events = [json.loads(row["event"]) for row in rows]
                if latest_change != change:
                    if (latest_change == change + 1 and len(events) == 1 and member["media_access"]):
                        await ws.send_json(dict(type="event", data=events[0]))
                    else:
                        await ws.send_json(dict(type="refresh"))
                    change, seq = latest_change, latest_seq
                if receive in done:
                    receive = asyncio.create_task(ws.receive_json())
                    if isinstance(inbound, dict) and inbound.get("type") == "ping":
                        await ws.send_json(dict(type="pong"))
                        continue
                    data = inbound.get("data", inbound) if isinstance(inbound, dict) else inbound
                    try:
                        ack = submit(room_id, data, "Bearer " + token)
                    except ValueError as exc:
                        await ws.send_json(dict(type="error", data=invalid(str(exc)).data))
                    except Fault as exc:
                        await ws.send_json(dict(type="error", data=exc.data))
                    else:
                        await ws.send_json(dict(type="ack", data=ack))
        except (WebSocketDisconnect, asyncio.TimeoutError):
            return
        except (Fault, ValueError):
            await ws.close(code=1008)
        finally:
            if connected := listeners.get(room_id):
                connected.discard(changed)
                if not connected:
                    listeners.pop(room_id, None)
            for task in (receive, wakeup):
                if task:
                    task.cancel()
                    with suppress(asyncio.CancelledError, WebSocketDisconnect, ValueError):
                        await task

    @api.post("/api/v1/rooms/{room_id}/calibration")
    def calibrate(room_id: str, body: Calibrate, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = lookup(db, authorization, room_id=room_id)
            host(member)
            media = source_media(state, member)
            require_time(body.start_ms, media)
            require_time(body.end_ms, media)
            if body.end_ms <= body.start_ms:
                raise invalid("固定机位片段结束必须晚于开始")
            previous = state["calibrations"][-1] if state["calibrations"] else None
            entry = build_calibration(dict(**body.model_dump(), id=new_id(), media_id=media["id"],
                                           H=None, p95_m=None, state="DRAFT",
                                           rev=(previous["rev"] + 1 if previous else 1)), media)
            state["calibrations"].append(check("Calibration", entry))
            store.save(db, state)
            return entry

    @api.delete("/api/v1/rooms/{room_id}/calibration", status_code=204)
    def invalidate(room_id: str, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = lookup(db, authorization, room_id=room_id)
            host(member)
            entries = state["calibrations"]
            if not entries:
                raise absent()
            last = entries[-1]
            for item in entries:
                if item["state"] == "ACCEPTED" and item["start_ms"] <= last["end_ms"] and item["end_ms"] >= last["start_ms"]:
                    item["state"] = "INVALID"
            last["state"] = "INVALID"
            store.save(db, state)

    @api.post("/api/v1/rooms/{room_id}/observations")
    def add_observations(room_id: str, body: Observations, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = lookup(db, authorization, room_id=room_id)
            if member["role"] == "viewer":
                raise forbidden()
            media = source_media(state, member)
            frames = read_frames(store, state["media"])
            suffix = body.frame_id.rsplit(":", 1)[-1]
            if not suffix.isdecimal() or len(suffix) > 8:
                raise invalid("无效的原视频帧")
            index = int(suffix)
            if index >= len(frames) or frames[index]["frame_id"] != body.frame_id:
                raise invalid("无效的原视频帧")
            frame = frames[index]
            current = next((item for item in reversed(state["calibrations"]) if item["state"] == "ACCEPTED"
                            and item["start_ms"] <= frame["t_ms"] <= item["end_ms"]), None)
            calibration_id = current["id"] if current else None
            players = {p["id"] for p in state["match"]["players"]}
            if len({p.player_id for p in body.points}) != len(body.points):
                raise invalid("同一帧不能重复提交同一球员")
            candidate_ids = [point.candidate_id for point in body.points if point.candidate_id]
            if len(set(candidate_ids)) != len(candidate_ids):
                raise invalid("同一候选不能同时分配给多个球员")
            links = state.setdefault("review_links", {})
            latest = {entry["player_id"]: entry for entry in state["observations"] if entry["frame_id"] == body.frame_id}
            changed_players = {point.player_id for point in body.points}
            assigned = {links[entry["id"]]["candidate_id"]: player for player, entry in latest.items()
                        if player not in changed_players and entry["id"] in links}
            entries = []
            for point in body.points:
                pixel = list(point.foot_px) if point.foot_px else None
                source = "simulated" if media["license_state"] == "synthetic" else "manual"
                extra = dict(bbox=None, score=None, model_version=None)
                if point.candidate_id or point.candidate_job_id:
                    if not point.candidate_id or not point.candidate_job_id or pixel is not None or point.state != "observed":
                        raise invalid("候选脚点必须绑定唯一任务及候选")
                    if point.candidate_id in assigned:
                        if not point.replace_binding:
                            raise invalid("该模型候选已经绑定到同帧的另一名球员")
                        entries.append(check("Observation", dict(
                            id=new_id(), media_id=media["id"], frame_id=body.frame_id, t_ms=frame["t_ms"],
                            player_id=assigned[point.candidate_id], foot_px=None, state="ambiguous",
                            source=source, calibration_id=calibration_id, **extra)))
                    candidate_room, output = jobs.get(db, point.candidate_job_id)
                    job = output["job"]
                    if (candidate_room != room_id or job["media_id"] != media["id"]
                            or job["status"] != "SUCCEEDED"
                            or job["calibration_id"] not in {None, calibration_id}):
                        raise invalid("候选任务不属于当前素材或已经失效")
                    if not state["media"].get("clean_analysis"):
                        output = recovered_seed(output, state)
                    candidate = next((c for c in output["candidates"]
                                      if c["id"] == point.candidate_id and c["frame_id"] == body.frame_id), None)
                    if not candidate or not candidate["foot_px"]:
                        raise invalid("此帧没有可审查的候选脚点")
                    pixel = candidate["foot_px"]
                    source = candidate["source"]
                    extra = {key: candidate[key] for key in extra}
                if (point.player_id not in players or (point.state == "observed") != (pixel is not None)
                        or pixel and not (0 <= pixel[0] < media["width_px"] and 0 <= pixel[1] < media["height_px"])):
                    raise invalid("球员、状态或脚点与帧不匹配")
                entry = check("Observation", dict(
                    id=new_id(), media_id=media["id"], frame_id=body.frame_id, t_ms=frame["t_ms"],
                    player_id=point.player_id, foot_px=pixel, state=point.state, source=source,
                    calibration_id=calibration_id, **extra,
                ))
                entries.append(entry)
                if point.candidate_id:
                    links[entry["id"]] = dict(
                        job_id=point.candidate_job_id, candidate_id=point.candidate_id, actor_id=member["actor_id"],
                        tracking_version=(output.get("tracking") or {}).get("version"),
                    )
            state["observations"].extend(entries)
            state.setdefault("review_batches", []).append([entry["id"] for entry in entries])
            store.save(db, state)
            return entries

    @api.post("/api/v1/rooms/{room_id}/revisions")
    def publish(room_id: str, body: Publish, authorization: Auth = None):
        with store.connection(write=True, room_changed=room_id) as db:
            state, member = lookup(db, authorization, room_id=room_id)
            host(member)
            source_media(state, member)
            if body.op_id:
                prior = db.execute("SELECT request, event FROM operations WHERE room_id=? AND actor_id=? AND op_id=?",
                                   (room_id, member["actor_id"], body.op_id)).fetchone()
                if prior:
                    old = json.loads(prior["request"])
                    if old["type"] != "revision.publish" or old["base_rev"] != body.base_rev:
                        raise Fault(409, "OP_CONFLICT", "相同操作 ID 已用于不同请求", body.op_id)
                    return json.loads(prior["event"])["payload"]
            item = assemble_revision(state)
            command(store, db, state, member, dict(op_id=body.op_id or new_id(), room_id=room_id,
                    actor_id=member["actor_id"], type="revision.publish", resource_id=item["id"],
                    base_rev=body.base_rev, payload=item))
            return state["revisions"][-1]

    def report_payload(db, state, member, rally_id, branch_id, shot_id, compare_id, criteria):
        media = source_media(state, member)
        rally = next((r for r in state["rallies"] if r["id"] == rally_id), None)
        if rally_id and not rally:
            raise absent()
        branch = state["branches"].get(branch_id, {}).get("value")
        if branch_id and not branch:
            raise absent()
        shots = scoped_shots(read_shots(store, db, state), rally)
        card = selected_pair(shots, shot_id, compare_id, criteria)
        if card:
            source = card["source"]
            choices = [b for b in source["branches"] if b["state"] == "SAVED" and b.get("shot_ref") == shot_id
                       and b.get("shot_frame_id") == source["frame_id"]]
            if branch and not any(b["id"] == branch_id for b in choices):
                raise invalid("请选择同一争议拍、同一原始帧的方案")
            if not branch and len(choices) == 1:
                branch = state["branches"][choices[0]["id"]]["value"]
            source["branches"] = [branch] if branch else []
            shots = [source]
            if card["comparison"]:
                card["comparison"]["branches"] = []
                shots.append(card["comparison"])
        near_team = near_team_for(branch, state, rally) if branch else None
        revision = state["revisions"][-1] if state["revisions"] else None
        active = {c["id"]: c for c in state["calibrations"] if c["state"] == "ACCEPTED"}

        def valid_samples(version):
            return [p for p in version["samples"] if p["calibration_id"] in active
                    and in_interval(p, active[p["calibration_id"]])] if version else []

        samples = valid_samples(revision)
        interval = rally or dict(start_ms=0, end_ms=media["duration_ms"])
        players = state["match"]["players"]
        mode = revision["mode"] if revision else None
        run = None
        if not card and state["media"].get("example_id") == "rally-19":
            row = db.execute("SELECT result FROM jobs WHERE room_id=? ORDER BY rowid DESC LIMIT 1",
                             (state["room_id"],)).fetchone()
            run = reviewed_job(json.loads(row["result"]), state) if row else None
        if run and run.get("tracking") and run["tracking"].get("frames"):
            mode = "tracked"
            metrics = tracking_analytics(run, state["media"]["frames"], media["duration_ms"],
                                         state["calibrations"], players, interval["start_ms"], interval["end_ms"])
            metrics.update(job_id=run["job"]["id"], review_rev=run["tracking"]["review_rev"])
        else:
            metrics = {} if card else analytics(samples, players, interval["start_ms"], interval["end_ms"])
        reference = next((r for r in state["revisions"] if branch and r["id"] == branch["reference_revision"]), None)
        reference_points = branch_samples(state, branch, valid_samples(reference)) if branch else []
        provenance = state["media"]["provenance"]
        if card:
            provenance = {k: v for k, v in provenance.items() if k != "segments"}
        return dict(match_id=state["match"]["id"], media_id=media["id"], revision_id=revision["id"] if revision else None,
                    mode=mode, rally=rally, media=media,
                    generated_at=datetime.now(UTC).isoformat(), **metrics,
                    tactics=tactics(branch, players, reference_points, near_team=near_team) if branch else None, branch=branch,
                    provenance=provenance, player_names={p["id"]: p["name"] for p in players},
                    match_name=state["match"]["name"], shots=shots, card=card,
                    annotations=[] if card else report_annotations(store, state, interval))

    @api.get("/api/v1/matches/{match_id}/report")
    def report(match_id: str, authorization: Auth = None, format: Literal["json", "csv", "html"] = "json",
               rally_id: str | None = None, branch_id: str | None = None, shot_id: str | None = None,
               compare_id: str | None = None, criteria: str = "team,hitter_depth"):
        if format == "csv" and shot_id:
            raise invalid("逐拍卡请选择 HTML 或 JSON，CSV 仅提供统计摘要")
        with store.connection() as db:
            data = report_payload(db, *lookup(db, authorization, match_id=match_id), rally_id, branch_id,
                                  shot_id, compare_id, criteria)
        if format == "json":
            return data
        if format == "html":
            return Response(render_report(data),
                            media_type="text/html", headers={"Content-Disposition": "attachment; filename=report.html"})
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(("player_id", "measured", "estimated", "missing", "coverage", "distance_m",
                         "estimated_distance_m", "revision", "source", "generated_at"))
        for row in data["players"]:
            writer.writerow([row[key] for key in ("player_id", "measured", "estimated", "missing", "coverage",
                                                   "distance_m", "estimated_distance_m")]
                            + [data["revision_id"], data["mode"], data["generated_at"]])
        return Response("\ufeff" + output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=report.csv"})

    @api.get("/api/v1/matches/{match_id}/tracks")
    def tracks(match_id: str, authorization: Auth = None, revision_id: str | None = None,
               start_ms: int = Query(0, ge=0), end_ms: int | None = Query(None, ge=0)):
        with store.connection() as db:
            state, member = lookup(db, authorization, match_id=match_id)
            source_media(state, member)
            revision = next((r for r in reversed(state["revisions"]) if not revision_id or r["id"] == revision_id), None)
            if revision_id and not revision:
                raise absent()
            active = {c["id"] for c in state["calibrations"] if c["state"] == "ACCEPTED"}
            return {"revision": {**revision, "samples": [p for p in revision["samples"]
                     if p["calibration_id"] in active and start_ms <= p["t_ms"]
                     and (end_ms is None or p["t_ms"] <= end_ms)]} if revision else None}

    @api.post("/api/v1/matches/{match_id}/jobs", status_code=202)
    def start_job(match_id: str, body: JobRequest, authorization: Auth = None):
        with store.connection() as db:
            state, member = lookup(db, authorization, match_id=match_id)
            host(member)
            media = source_media(state, member)
        end = body.end_ms if body.end_ms is not None else min(body.start_ms + 60000, media["duration_ms"])
        require_time(body.start_ms, media)
        require_time(end, media)
        if not 0 <= end - body.start_ms <= 60000:
            raise invalid("单次离线任务最多分析 60 秒")
        if body.orientation == "net" and (not body.net or body.net[0] == body.net[1]
                or any(not 0 <= n <= 1 for p in body.net for n in p)):
            raise invalid("需提供画面内两个不同的球网落地点")
        return jobs.queue(state, dict(start_ms=body.start_ms, end_ms=end, interval_ms=body.interval_ms,
            orientation=body.orientation, divider=body.divider, net=body.net if body.orientation=="net" else None,
            lines=state.get("line_analysis", {}) if body.orientation=="court" else {}))

    @api.get("/api/v1/matches/{match_id}/jobs/latest")
    def latest_job(match_id: str, authorization: Auth = None):
        with store.connection() as db:
            state, member = lookup(db, authorization, match_id=match_id)
            source_media(state, member)
            row = db.execute("SELECT result FROM jobs WHERE room_id=? ORDER BY rowid DESC LIMIT 1",
                             (state["room_id"],)).fetchone()
            return reviewed_job(json.loads(row["result"]), state) if row else None

    @api.get("/api/v1/jobs/{job_id}")
    def job_status(job_id: str, authorization: Auth = None, review_rev: int | None = Query(None, ge=0)):
        with store.connection() as db:
            room_id, output = jobs.get(db, job_id)
            state, member = lookup(db, authorization, room_id=room_id)
            source_media(state, member)
            return reviewed_job(output, state, review_rev)

    @api.post("/api/v1/jobs/{job_id}/cancel")
    def cancel_job(job_id: str, authorization: Auth = None):
        with store.connection() as db:
            room_id, _ = jobs.get(db, job_id)
            _, member = lookup(db, authorization, room_id=room_id)
            host(member)
        return jobs.cancel(job_id)

    return api


app = create_app()
