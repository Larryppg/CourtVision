"""Rebuild the local, preanalysed Rally 19 recovery seed using original video PTS."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import perf_counter
from uuid import NAMESPACE_URL, uuid5

from src.apps.server.example import RECOVERED_FILE, RECOVERED_SHA, VIDEO_SHA, load_example
from src.apps.server.jobs import DEFAULT_MODEL_PATH
from src.apps.server.media import RALLY19_VIDEO
from src.tests.vision.recover_occlusions import replay


def stable_candidates(frames, candidates, appearance, original, elapsed_seconds, association_ids):
    """Keep old review links and give additional crop detections repeatable UUIDs."""
    old_ids = {(c["frame_id"], tuple(round(v, 2) for v in c["bbox"])): c["id"]
               for c in original["candidates"]}
    ids = {}
    for candidate in candidates:
        key = candidate["frame_id"], tuple(round(v, 2) for v in candidate["bbox"])
        previous_id = candidate["id"]
        candidate["id"] = old_ids.get(key) or str(uuid5(NAMESPACE_URL, repr(key)))
        ids[previous_id] = candidate["id"]
    if len(set(ids.values())) != len(candidates):
        raise ValueError("Duplicate candidate in reanalysis")
    if not set(old_ids.values()).issubset(ids.values()):
        raise ValueError("Reanalysis lost original review candidates")
    candidates.sort(key=lambda c: c["t_ms"])
    return replay(dict(frames=frames, candidates=candidates,
                       appearance={ids[cid]: hist for cid, hist in appearance.items()},
                       association_ids={fid: [ids[cid] for cid in selected]
                                        for fid, selected in association_ids.items()},
                       elapsed_seconds=elapsed_seconds))


def write_seed(result, path=RECOVERED_FILE):
    encoded = json.dumps({k: result[k] for k in ("tracking", "candidates")}, separators=(",", ":"))
    signature = hashlib.sha256(encoded.encode()).hexdigest()
    if path.resolve() == RECOVERED_FILE.resolve() and signature != RECOVERED_SHA:
        raise ValueError(f"Expected {RECOVERED_SHA}; rebuilt {signature}. Choose --output to inspect.")
    with NamedTemporaryFile(mode="w", dir=path.parent, delete=False, encoding="utf-8") as temp:
        json.dump(result, temp, separators=(",", ":"))
    Path(temp.name).replace(path)
    print("Recovery seed", signature)


if __name__ == "__main__":
    import cv2
    from src.plugins.vision.detection import NanoDetPersonDetector
    from src.plugins.vision.provider import OpenCVVisionProvider
    from src.apps.server.media import scan

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=RECOVERED_FILE)
    args = parser.parse_args()
    base, _ = load_example()
    _, frames, _, w, h, _ = scan(RALLY19_VIDEO, VIDEO_SHA)
    media = dict(id=VIDEO_SHA, width_px=w, height_px=h, state="READY", license_state="authorized")
    cv2.setNumThreads(3)
    provider = OpenCVVisionProvider(NanoDetPersonDetector(DEFAULT_MODEL_PATH))
    start = perf_counter()
    candidates, appearance = [], {}
    association_ids = {}
    for frame, values, histograms, selected in provider.analyze_tracking_frames(path=RALLY19_VIDEO, media=media, frames=frames,
            config=dict(interval_ms=0, appearance=True, recover_detections=True), cancelled=lambda: False):
        association_ids[frame["frame_id"]] = {c["id"] for c in selected}
        candidates.extend(values)
        appearance.update(histograms)
    write_seed(stable_candidates(frames, candidates, appearance, base, perf_counter() - start, association_ids), args.output)
