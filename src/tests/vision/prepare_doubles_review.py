"""Assemble four local, same-match study clips and verify their presentation frames."""
import hashlib
import json
import tempfile
from fractions import Fraction
from pathlib import Path

from src.apps.server.media import DOUBLES_VIDEO, run, scan

SOURCES = {
    1: "52e45b704dc32cb049b879673087e7935e4b4172b43e06f734684de250f0e118",
    10: "cf32c8add78186078481653b0e50451589f7522fc2b658e058ed8abb942f42b1",
    12: "dbf710bb8c2595da614329ab48888045bf4f0ff2fef772d3c18256c46a50dab8",
    19: "5e43846bb1b7af567bf16b2adae2283926810cb9f7ce92821b3f05b6553121c6",
}


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def picture_hashes(path):
    lines = run("ffmpeg", "-v", "error", "-nostdin", "-threads", "4", "-i", path,
                "-map", "0:v:0", "-vsync", "0", "-f", "framemd5", "-").decode().splitlines()
    return [line.rsplit(",", 1)[-1].strip() for line in lines if line and not line.startswith("#")]


def browser_copy(master, output, segments, duration):
    inputs, filters = [], []
    for index, s in enumerate(segments):
        inputs.extend(("-i", DOUBLES_VIDEO.with_name(s["file"])))
        frames = s["original_pts"]
        seconds = float(Fraction(frames[-1]-frames[0]+(frames[-1]-frames[-2]), 600))
        filters.append(f"[{index+1}:a:0]asetpts=PTS-STARTPTS,apad,atrim=duration={seconds:.6f}[a{index}]")
    filters.append("".join(f"[a{i}]" for i in range(len(segments))) + "concat=n=4:v=0:a=1[a]")
    run("ffmpeg", "-v", "error", "-nostdin", "-threads", "4", "-i", master, *inputs,
        "-filter_complex", ";".join(filters), "-map", "0:v:0", "-map", "[a]",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-threads", "6", "-preset", "veryfast", "-crf", "18",
        "-vsync", "0", "-enc_time_base", "1:600", "-video_track_timescale", "600",
        "-c:a", "aac", "-b:a", "128k", "-t", str(duration/1000), "-movflags", "+faststart", output)


def main():
    sources = []
    for number, expected in SOURCES.items():
        path = DOUBLES_VIDEO.with_name(f"BD12-r{number:02d}-alt.mp4")
        if digest(path) != expected:
            raise ValueError(f"Source hash mismatch: {path.name}")
        sources.append(path)
    with tempfile.TemporaryDirectory(dir=DOUBLES_VIDEO.parent) as tmp:
        output = Path(tmp) / DOUBLES_VIDEO.name
        # Some originals have MP4 edit lists with hidden preroll frames. A packet
        # concat exposes those frames. Concatenate the decoded presentations.
        inputs = [arg for p in sources for arg in ("-threads", "2", "-i", p)]
        streams = "".join(f"[{i}:v:0]setpts=PTS-STARTPTS[v{i}];" for i in range(len(sources)))
        concat = "".join(f"[v{i}]" for i in range(len(sources))) + "concat=n=4:v=1:a=0[v]"
        run("ffmpeg", "-v", "error", "-nostdin", *inputs, "-filter_complex", streams + concat,
            "-map", "[v]", "-c:v", "libx264", "-threads", "6", "-preset", "veryfast", "-qp", "0",
            "-vsync", "0", "-enc_time_base", "1:600", "-an", "-video_track_timescale", "600",
            "-movflags", "+faststart", output)
        _, joined, duration, width, height, offset = scan(output, "joined")
        pictures = picture_hashes(output)
        segments, start = [], 0
        for number, path in zip(SOURCES, sources, strict=True):
            _, frames, _, w, h, _ = scan(path, "source")
            end = start + len(frames)
            segment = joined[start:end]
            def relative_times(rows):
                return [Fraction((r["pts"] - rows[0]["pts"]) * r["time_base_num"], r["time_base_den"]) for r in rows]
            drift = max(abs(a-b) for a,b in zip(relative_times(segment), relative_times(frames), strict=True))
            if (w, h) != (width, height) or drift > Fraction(2, 1000) or pictures[start:end] != picture_hashes(path):
                raise ValueError(f"Decoded frames or presentation timing changed in rally {number}")
            segments.append(dict(number=number, file=path.name, sha256=SOURCES[number],
                                 start_index=start, count=len(frames), original_first_pts=frames[0]["pts"],
                                 time_base=[frames[0]["time_base_num"], frames[0]["time_base_den"]],
                                 max_remux_error_ms=float(drift*1000), original_pts=[f["pts"] for f in frames]))
            start = end
        if start != len(joined):
            raise ValueError("Unexpected frames after final rally")
        proxy = Path(tmp) / "browser.mp4"
        browser_copy(output, proxy, segments, duration)
        _, replay, replay_duration, rw, rh, replay_offset = scan(proxy, "browser")
        if (rw, rh) != (width, height) or [f["pts"] for f in joined] != [f["pts"] for f in replay]:
            raise ValueError("Browser copy changed presentation timestamps, frames or dimensions")
        manifest = dict(sha256=digest(proxy), width=width, height=height, duration_ms=replay_duration,
                        offset=replay_offset, segments=segments, time_base=[replay[0]["time_base_num"],
                        replay[0]["time_base_den"]], pts=[f["pts"] for f in replay])
        sidecar = Path(tmp) / "manifest.json"
        sidecar.write_text(json.dumps(manifest, separators=(",", ":")), encoding="utf-8")
        proxy.replace(DOUBLES_VIDEO)
        sidecar.replace(DOUBLES_VIDEO.with_suffix(".json"))
        print(f"{len(joined)} frames; {duration} ms; {manifest['sha256']}")


if __name__ == "__main__":
    main()
