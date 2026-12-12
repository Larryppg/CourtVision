"""CourtVision v1 runtime contract boundary."""

import json
import math
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

VERSION = "1.0.0"
SCHEMA = json.loads(Path(__file__).with_name("schema.json").read_text(encoding="utf-8"))


def _finite(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("数值必须有限")
    if isinstance(value, list):
        for item in value:
            _finite(item)
    if isinstance(value, dict):
        for item in value.values():
            _finite(item)


@lru_cache
def validator(kind):
    if kind not in SCHEMA["$defs"]:
        raise KeyError(kind)
    return Draft202012Validator({**SCHEMA, "$ref": f"#/$defs/{kind}"})


def check(kind, value):
    _finite(value)
    error = next(validator(kind).iter_errors(value), None)
    if error:
        path = ".".join(map(str, error.absolute_path))
        raise ValueError(f"{kind}{'.' + path if path else ''}: {error.validator}")
    return value
