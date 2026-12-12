import hashlib
import json
import os
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

from src.packages.contracts import check
from src.packages.session_core.store import Fault, invalid, read_frames

MAX_BYTES = int(os.getenv("MAX_UPLOAD_MB", "1024")) * 1024**2
MAX_FRAMES = 600_000
RALLY19_VIDEO = Path(__file__).resolve().parents[2] / "tests/vision/local-data/drone-study/BD12-r19-alt.mp4"
DOUBLES_VIDEO = RALLY19_VIDEO.with_name("BD12-four-rallies.mp4")


def binary(name):
    configured = os.getenv(name.upper() + "_PATH")
    executable = shutil.which(configured or name)
    if executable:
        return executable
    if os.name == "nt" and not configured:
        bundled = Path("local-data/tools/node_modules") / f"@{name}-installer/win32-x64/{name}.exe"
        if bundled.is_file():
            return str(bundled.resolve())
    raise Fault(503, "PROVIDER_UNAVAILABLE", f"找不到 {name}，请设置 {name.upper()}_PATH")


def run(name, *args):
    try:
        return subprocess.run([binary(name), *map(str, args)], capture_output=True,
                              check=True, timeout=360).stdout
    except (subprocess.SubprocessError, OSError):
        raise invalid(f"{name} 无法解析或转换这段视频") from None


def rotation_degrees(stream):
    value = next((item["rotation"] for item in stream.get("side_data_list", []) if "rotation" in item),
                 stream.get("tags", {}).get("rotate", 0))
    return int(value) % 360


def scan(path, media_id):
    raw = run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames",
              "-show_streams", "-show_format", "-show_entries",
              "frame=best_effort_timestamp,pts,pkt_pts,pkt_duration:stream=width,height,sample_aspect_ratio,codec_name,pix_fmt,time_base,duration_ts:stream_tags=rotate:stream_side_data=rotation:format=start_time",
              "-of", "json", path)
    result = json.loads(raw)
    streams = result.get("streams", [])
    decoded = result.get("frames", [])
    if not streams or not decoded or len(decoded) > MAX_FRAMES:
        raise invalid("视频没有可用展示帧，或超出帧数上限")
    stream = streams[0]
    base = Fraction(stream["time_base"])
    raw_pts = [f.get("pts", f.get("pkt_pts", f.get("best_effort_timestamp"))) for f in decoded]
    if any(pts is None for pts in raw_pts):
        raise invalid("视频包含缺少时间戳的展示帧")
    pts = list(map(int, raw_pts))
    if any(before > after for before, after in zip(pts, pts[1:])):
        raise invalid("视频展示时间倒序")
    frames = [dict(frame_id=f"{media_id}:{index}", media_id=media_id, frame_index=index, pts=value,
                   time_base_num=base.numerator, time_base_den=base.denominator,
                   t_ms=round((value - pts[0]) * base * 1000)) for index, value in enumerate(pts)]
    end = frames[-1]["t_ms"] + round(int(decoded[-1].get("pkt_duration", 0)) * base * 1000)
    duration = max(end, round(int(stream.get("duration_ts", 0)) * base * 1000), 1)
    width, height = stream["width"], stream["height"]
    if rotation_degrees(stream) % 180 == 90:
        width, height = height, width
    browser_offset = float((pts[0] * base - Fraction(result["format"].get("start_time") or "0")) * 1000)
    return stream, frames, duration, width, height, max(0, browser_offset)


def read_upload(source, directory, media_id, match_id, provenance, synthetic):
    directory.mkdir(parents=True, exist_ok=False)
    original = directory / "original"
    digest = hashlib.sha256()
    count = 0
    with original.open("wb") as out:
        while chunk := source.read(1024 * 1024):
            count += len(chunk)
            if count > MAX_BYTES:
                raise Fault(413, "MEDIA_TOO_LARGE", "文件超过上传上限")
            digest.update(chunk)
            out.write(chunk)
    with original.open("rb") as handle:
        header = handle.read(32)
    if len(header) >= 12 and header[4:8] == b"ftyp":
        ext, mime = "mp4", "video/mp4"
    elif header.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in header.lower():
        ext, mime = "webm", "video/webm"
    else:
        raise invalid("请选择有效的 MP4、MOV 或 WebM 视频")
    original = original.rename(directory / ("original." + ext))
    stream, frames, duration, width, height, offset = scan(original, media_id)
    playable = (ext == "mp4" and stream["codec_name"] == "h264" and stream.get("pix_fmt") in {"yuv420p", "yuvj420p"}
                or ext == "webm" and stream["codec_name"] in {"vp8", "vp9", "av1"})
    playback = original.name
    if not playable:
        proxy = directory / "proxy.mp4"
        run("ffmpeg", "-v", "error", "-nostdin", "-i", original, "-map", "0:v:0", "-map", "0:a?",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-vsync", "0", "-c:a", "aac",
            "-movflags", "+faststart", proxy)
        _, proxy_frames, _, proxy_width, proxy_height, offset = scan(proxy, media_id)
        if ((proxy_width, proxy_height) != (width, height) or len(frames) != len(proxy_frames)
                or any(abs(a["t_ms"] - b["t_ms"]) > 2 for a, b in zip(frames, proxy_frames))):
            raise invalid("播放代理与原视频的展示时间或尺寸不一致")
        playback, mime = proxy.name, "video/mp4"
    public = check("Media", dict(id=media_id, match_id=match_id, camera_id="reference",
                                duration_ms=duration, width_px=width, height_px=height,
                                pts_file=f"media:{media_id}:pts", state="READY",
                                license_state="synthetic" if synthetic else "authorized"))
    (directory / "frames.json").write_text(json.dumps(frames, separators=(",", ":")), encoding="utf-8")
    return dict(public=public, playback=playback, original=original.name, mime=mime, offset=offset,
                frames_count=len(frames), rotation=rotation_degrees(stream), sar=stream.get("sample_aspect_ratio","1:1"),
                encoded_size=[stream["width"], stream["height"]],
                provenance={**provenance, "sha256": digest.hexdigest()})


def video_path(store, record, field):
    if record.get("example_id") == "doubles-review":
        return DOUBLES_VIDEO
    if record.get("example_id") == "rally-19":
        return RALLY19_VIDEO
    return store.directory / "media" / record["public"]["id"] / record[field]
