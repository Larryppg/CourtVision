"""Package a WFBARNet raw frame array with its inference-time source manifest."""
import argparse
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from src.apps.server.ball_track import Bundle


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
    try:
        temporary.write_text(json.dumps(data, separators=(",", ":"), allow_nan=False), encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def pack(raw_path, manifest_path, output):
    if output.resolve() in {raw_path.resolve(), manifest_path.resolve()}:
        raise ValueError("Choose a separate output path")
    raw = raw_path.read_bytes()
    manifest = json.loads(manifest_path.read_bytes())
    if (manifest.get("format") != "courtvision.wfbar-ball-manifest.v1"
            or manifest.get("observations") != "direct_heatmap"):
        raise ValueError("Provide an inference-time manifest for direct observations; filled tracks are unsupported")
    if hashlib.sha256(raw).hexdigest() != manifest.get("results_sha256"):
        raise ValueError("Raw export digest differs from the inference manifest")
    # Unified exports can also contain pose. Keep only the original ball fields.
    rows = [{k:v for k,v in row.items() if k != "pose"} for row in json.loads(raw)]
    bundle = dict(format="courtvision.wfbar-ball.v1", source=manifest["source"],
                  model=manifest["model"], results=rows)
    Bundle.model_validate(bundle)
    write_json(output, bundle)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("raw", "manifest", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    pack(args.raw, args.manifest, args.output)
