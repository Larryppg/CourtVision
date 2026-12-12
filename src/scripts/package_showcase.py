"""Build a local-only replay kit from reviewed recordings and a clean web build."""

import hashlib
import json
import re
import shutil
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

from src.apps.server import ball_track, example, flight, media
from src.apps.server.example_status import example_status
from src.apps.server.showcase import package_showcase

ROOT = Path(__file__).resolve().parents[2]
DELIVERY = ROOT / "local-data/delivery"
WEB = ROOT / "src/apps/web/dist"
SOURCES = (
    "src/apps/server", "src/packages/analytics", "src/packages/contracts",
    "src/packages/geometry", "src/packages/session_core", "src/plugins/vision",
)


def inputs():
    if not all(status["ready"] for status in example_status().values()):
        raise ValueError("必须先准备并校验 Rally 19 与四回合实拍素材")
    yield ROOT / "DEMO.bat"
    yield ROOT / "src/scripts/showcase_server.py"
    yield ROOT / "docs/SHOWCASE.md"
    for folder in SOURCES:
        yield from (ROOT / folder).glob("*.py")
    for name in ("requirements.txt", "showcase.html", "rally19-calibration.json", "rally19-foot-review.json",
                 "rally1-flight.json", "rally10-flight.json", "rally12-flight.json", "rally19-flight.json"):
        yield ROOT / "src/apps/server" / name
    yield ROOT / "src/packages/contracts/schema.json"
    yield ROOT / "src/packages/contracts/wfbar-ball.v1.schema.json"
    yield WEB / "index.html"
    for asset in (WEB / "assets").iterdir():
        if re.fullmatch(r"(?:index-[\w-]+\.(?:css|js)|shuttle-[\w-]+\.(?:svg|webp))", asset.name):
            yield asset
    yield media.RALLY19_VIDEO
    yield example.TRACK_FILE
    yield example.RECOVERED_FILE
    yield media.DOUBLES_VIDEO
    yield media.DOUBLES_VIDEO.with_suffix(".json")
    for path, digest in ((ball_track.R10_BUNDLE, ball_track.R10_SHA), (flight.R19_BUNDLE, example.VIDEO_SHA)):
        if path.is_file():
            if ball_track.Bundle.model_validate_json(path.read_bytes()).source.sha256 != digest:
                raise ValueError(f"球点文件与录像不匹配 {path.name}")
            yield path


def build(destination: Path):
    # Build in a fresh staging tree. Never archive the live room store or an existing data directory.
    for path in inputs():
        if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
            raise ValueError(f"拒绝收录项目外文件 {path.name}")
        target = destination / path.relative_to(ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
    package_showcase(destination)
    shutil.copyfile(DELIVERY / "CourtVision-demo.html", destination / "CourtVision-demo.html")
    shutil.copyfile(ROOT / "node_modules/react/LICENSE", destination / "REACT-LICENSE.txt")
    shutil.copyfile(ROOT / "docs/SHOWCASE.md", destination / "README.md")
    checksums = {}
    for path in sorted(destination.rglob("*")):
        if path.is_file():
            with path.open("rb") as source:
                checksums[path.relative_to(destination).as_posix()] = hashlib.file_digest(source, "sha256").hexdigest()
    (destination / "SHA256.json").write_text(json.dumps(checksums, indent=2), encoding="utf-8")


def main():
    DELIVERY.mkdir(parents=True, exist_ok=True)
    name = "CourtVision-LOCAL-ONLY-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    output = DELIVERY / (name + ".zip")
    with TemporaryDirectory(dir=DELIVERY) as temp:
        staging = Path(temp) / name
        build(staging)
        with ZipFile(output, "x", compression=ZIP_DEFLATED, compresslevel=1) as archive:
            for path in sorted(staging.rglob("*")):
                if path.is_file():
                    archive.write(path, path.relative_to(temp))
    print(f"Local review only. Do not share or upload.\n{output}")


if __name__ == "__main__":
    main()
