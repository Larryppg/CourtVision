"""Compare rear-camera predictions with independent shoe and shirt readings on BD12.

Run python -m src.tests.vision.occlusion_audit {10,19} prediction.json [--output report.json].
Frames without two readable shoes do not have a reference foot coordinate.
"""
import argparse
import hashlib
import json
from collections import Counter
from math import ceil, dist
from pathlib import Path
from statistics import median


REFERENCE = Path(__file__).with_name("occlusion_reference.json")


def contains(box, point):
    return box[0] <= point[0] <= box[2] and box[1] <= point[1] <= box[3]


def summarize(rows):
    errors = sorted(r["error_px"] for r in rows if "error_px" in r)
    paired = [r for r in rows if r["shoes"] == "both"]
    visible_ms = sum(r["dt_ms"] for r in paired)
    return {
        "player_frames": len(rows), "reference_shoes": dict(Counter(r["shoes"] for r in rows)),
        "visible_pair_reported": sum(r["reported"] for r in paired),
        "visible_pair_missing": sum(not r["reported"] for r in paired),
        "visible_pair_ms": visible_ms,
        "visible_pair_reported_ms": sum(r["dt_ms"] for r in paired if r["reported"]),
        "observed_on_hidden_pair": sum(r["reported"] and r["shoes"] == "hidden" for r in rows),
        "head_membership": dict(Counter(r["box_heads"] for r in rows if "box_heads" in r)),
        "closer_to_other_pair": sum(r.get("closer_to_other_pair", False) for r in rows),
        "foot_error_n": len(errors), "foot_error_median_px": median(errors) if errors else None,
        "foot_error_p95_px": errors[ceil(.95 * len(errors)) - 1] if errors else None,
    }


def evaluate(clip, path):
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))["clips"][clip]
    raw = path.read_bytes()
    run = json.loads(raw)
    frames = {f["frame_index"]: f for f in run["tracking"]["frames"]}
    candidates = {c["id"]: c for c in run["candidates"]}
    if {c["media_id"] for c in candidates.values()} != {reference["sha256"]}:
        raise ValueError("Predictions must use the original source SHA-256 as media_id")
    rows = []
    for ref in reference["frames"]:
        index = ref["frame_index"]
        frame = frames[index]
        if (frame["frame_id"] != f"{reference['sha256']}:{index}" or
                [frame["time_base_num"], frame["time_base_den"]] != reference["time_base"] or
                frame["pts"] != ref["pts"] or frame["t_ms"] != ref["t_ms"]):
            raise ValueError("Frame identity or source PTS does not match the reference")
        assignments = {p["player_id"]: p for p in frame["players"]}
        for shirt, slot in reference["slot_by_shirt"].items():
            own = ref[shirt]
            other = ref["gray" if shirt == "green" else "green"]
            assigned = assignments[slot]
            item = candidates.get(assigned.get("candidate_id"))
            foot = assigned.get("foot_px") or (item and item.get("foot_px"))
            reported = assigned["state"] == "observed" and foot is not None
            row = dict(frame_index=index, t_ms=ref["t_ms"], dt_ms=ref["dt_ms"],
                       shirt=shirt, shoes=own["shoes"], state=assigned["state"], reported=reported)
            if reported:
                row["foot_px"] = foot
                if own.get("foot_px"):
                    error = dist(foot, own["foot_px"])
                    row["error_px"] = round(error, 2)
                    if other.get("foot_px"):
                        row["closer_to_other_pair"] = dist(foot, other["foot_px"]) < error
                if item and item.get("bbox") and own.get("head_px") and other.get("head_px"):
                    hits = [label for label, pt in (("own", own["head_px"]), ("other", other["head_px"]))
                            if contains(item["bbox"], pt)]
                    row["box_heads"] = "+".join(hits) or "neither"
            rows.append(row)
    return dict(clip=clip, prediction_sha256=hashlib.sha256(raw).hexdigest(),
                video_sha256=reference["sha256"], reference_sha256=hashlib.sha256(REFERENCE.read_bytes()).hexdigest(),
                model=next(iter(candidates.values())).get("model_version"), tracker=run["tracking"]["version"],
                summary=summarize(rows), by_shirt={s:summarize([r for r in rows if r["shirt"] == s])
                                                  for s in reference["slot_by_shirt"]}, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip", choices=["10", "19"])
    parser.add_argument("prediction", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = evaluate(args.clip, args.prediction)
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k != "rows"}, indent=2))
