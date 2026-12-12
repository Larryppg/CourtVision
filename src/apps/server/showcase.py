"""Read-only replay of the four reviewed local court-line examples.

Only the checked-in viewer and vetted JSON/media pairs may be served. These
precomputed overlays have no link to uploaded media, matches or live analysis.
"""

import hashlib
import json
import os
import shutil
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

DATA = Path(__file__).resolve().parents[3] / "local-data"
TEMPLATE = Path(__file__).with_name("showcase.html")

# Keys and video hashes follow GENERALIZATION.md. The second digest pins the
# matching reviewed GEN-2 overlay (canonical UTF-8 JSON without its old path).
STUDY = {
    "B": ("mewturn-679930610.406636.mp4",
          "415aa8734388037ca86c2f67082581b0d1a17995a36214cc816dd867b1eea0df",
          "b4a819f59619867cf54628bf13fc8beac104d1b1fbab4d830cedd297e3428cc5"),
    "C3": ("C-fuzhou-F560-679.mp4",
           "978e4ebc4c7f5eef935bcc55e9647ae5080009f3d2762010658df269e63fe353",
           "518f7dec926c8a62bbc67819cb4f618d1e827b8084b4b0bdef3e833dd1f09358"),
    "D": ("bandung-preview.mp4",
          "5bad4446172ad6ca0ceb965efaa0f92660a7718dec53b62d05d43154360d5349",
          "218623dbb1f2156f60db43f61eb6e3edcf9faf2bdd07826c9f62ca91116af03d"),
    "A": ("A-BD40-17.mp4",
          "3e6e59aedb841fe7a675d9c13d4f8e37bf5636b327ec71edd2ccbe88578455bf",
          "e5ae7ea7ac005cf65b00ddcc6c9c9033fd5de546ec38996e21d1092435f0744f"),
}


def _encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


@lru_cache(maxsize=4)
def _reviewed(path, _mtime, _size):
    content = path.read_text(encoding="utf-8-sig")
    if path.suffix == ".html":
        # Migrate the original local snapshot as data. Never serve its markup,
        # evaluate JavaScript, or follow a media path from the snapshot.
        content = content.partition("const clips=")[2]
    rows, _ = json.JSONDecoder().raw_decode(content.lstrip())
    clips = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("key") not in STUDY:
            continue
        key = row["key"]
        row.pop("video", None)
        if hashlib.sha256(_encode(row).encode()).hexdigest() == STUDY[key][2]:
            clips[key] = row
    return clips


@lru_cache(maxsize=16)
def _digest(path, _mtime, _size):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _assets():
    folder = DATA / "showcase"
    index = folder / "clips.json"
    if not index.is_file():
        index = DATA / "gen-2/replay.html"
        folder = DATA / "gen-1/sources"
    try:
        info = index.stat()
        clips = _reviewed(index, info.st_mtime_ns, info.st_size)
    except (OSError, ValueError, TypeError, RecursionError):
        return {}
    verified = {}
    for key, (name, expected, _) in STUDY.items():
        path = folder / name
        if key not in clips or not path.is_file() or path.is_symlink():
            continue
        try:
            info = path.stat()
            if _digest(path, info.st_mtime_ns, info.st_size) == expected:
                verified[key] = (clips[key], path)
        except OSError:
            continue
    return verified


def package_showcase(destination_project_root: Path) -> list[Path]:
    """Snapshot verified examples for the same machine. Never publish them."""
    assets = _assets()
    if set(assets) != set(STUDY):
        raise ValueError("实拍划线示例未齐或与已核对的原片不一致")
    folder = Path(destination_project_root).resolve() / "local-data/showcase"
    folder.mkdir(exist_ok=True, parents=True)
    written = []
    for key, (_, source) in assets.items():
        target = folder / source.name
        if target.is_file():
            info = target.stat()
            if target.is_symlink() or _digest(target, info.st_mtime_ns, info.st_size) != STUDY[key][1]:
                raise FileExistsError(f"目标文件与已核对的原片不一致，已保留 {source.name}")
        else:
            with source.open("rb") as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)
        written.append(target)
    manifest = folder / "clips.json"
    encoded = _encode([c for c, _ in assets.values()])
    if manifest.is_file():
        if manifest.is_symlink() or manifest.read_text(encoding="utf-8") != encoded:
            raise FileExistsError("目标目录含不同的 clips.json，已保留原文件")
    else:
        with manifest.open("x", encoding="utf-8") as stream:
            stream.write(encoded)
    return written + [manifest]


def _local(request: Request):
    # The local dev proxy connects from loopback even in LAN mode.
    loopback = {"127.0.0.1", "localhost", "::1"}
    if (os.getenv("CLEAN_ANALYSIS", "").lower() in {"1", "true"}
            or os.getenv("HOST", "127.0.0.1").lower() not in loopback
            or not request.client or request.client.host not in loopback
            or request.url.hostname not in loopback
            or "forwarded" in request.headers or "x-forwarded-for" in request.headers
            or request.headers.get("sec-fetch-site") in {"cross-site", "same-site"}):
        raise HTTPException(403, "仅限本机普通模式查看实拍示例")


router = APIRouter(dependencies=[Depends(_local)])
PRIVATE = {"Cache-Control": "private, no-store", "Cross-Origin-Resource-Policy": "same-origin",
           "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY"}


@router.get("/status")
def status():
    assets = _assets()
    return {"ready": bool(assets), "clips": list(assets)}


@router.get("/", response_class=HTMLResponse)
def gallery():
    data = [clip for clip, _ in _assets().values()]
    if not data:
        raise HTTPException(404, "本机暂无可用的实拍划线素材")
    html = TEMPLATE.read_text(encoding="utf-8").replace("__CLIPS__", _encode(data).replace("<", "\\u003c"))
    return HTMLResponse(html, headers=PRIVATE)


@router.get("/media/{key}")
def movie(key: str):
    entry = _assets().get(key) if key in STUDY else None
    if not entry:
        raise HTTPException(404, "无此示例")
    return FileResponse(entry[1], media_type="video/mp4", headers=PRIVATE)
