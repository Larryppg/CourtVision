"""Check the same local assets as the open routes, without creating trial rooms."""
from src.apps.server import doubles_example, example
from src.packages.session_core.store import Fault


def _status(paths, verify):
    missing = [p.name for p in paths if not p.is_file()]
    if missing:
        return dict(ready=False, missing=missing)
    try:
        verify()
    except (OSError, ValueError, KeyError, TypeError, IndexError, Fault):
        return dict(ready=False, missing=[], error="校验失败，请恢复与原片匹配的分析文件")
    return dict(ready=True, missing=[])


def example_status():
    video = doubles_example.DOUBLES_VIDEO
    index = video.with_suffix(".json")

    def verify_doubles():
        doubles_example._verified_manifest(video.stat().st_mtime_ns, index.stat().st_mtime_ns)

    def verify_single():
        example.load_example()
        example.recovered_prediction()
        example._reviewed_feet()

    return {
        "doubles-review": _status([video, index], verify_doubles),
        "rally-19": _status([example.RALLY19_VIDEO, example.TRACK_FILE, example.CALIBRATION_FILE,
                             example.RECOVERED_FILE, example.FOOT_REVIEW_FILE], verify_single),
    }
