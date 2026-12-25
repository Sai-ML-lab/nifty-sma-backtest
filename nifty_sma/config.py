"""Configuration loading, overriding and fingerprinting."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def load(path: str | Path = ROOT / "config" / "base.yaml") -> dict:
    with open(path) as f:
        cfg = yaml.safe_load(f)
    for key in ("start", "end"):
        cfg["data"][key] = str(cfg["data"][key])
    return cfg


def override(cfg: dict, changes: dict) -> dict:
    """Return a copy of cfg with nested changes applied. Unknown keys are an error."""
    out = copy.deepcopy(cfg)

    def merge(base: dict, new: dict, where: str) -> None:
        for k, v in new.items():
            if k not in base:
                raise KeyError(f"unknown setting: {where}{k}")
            if isinstance(v, dict):
                merge(base[k], v, f"{where}{k}.")
            else:
                base[k] = v

    merge(out, changes, "")
    return out


def fingerprint(cfg: dict) -> str:
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:12]
