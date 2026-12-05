"""Load config.toml and fill in defaults."""
import os
import tomllib
from pathlib import Path

from .icons import DOMAIN_ICONS

VIEW_TYPES = ("graph", "camera")

SEARCH = [Path("config.toml"), Path("~/.config/hpui/config.toml").expanduser()]

DEFAULTS = {
    "homeassistant": {
        "url": "http://homeassistant.local:8123",
        "token_file": "~/.config/hpui/token",
        "poll_seconds": 5,
    },
    "display": {
        "background": [0, 0, 60],
        "button": [25, 35, 100],
        "accent": [255, 170, 40],
        "text": [255, 255, 255],
        "dim": [140, 150, 200],
        "screen_off_after": 120,
    },
    "centre": {"weather": None, "sensors": []},
}

MAX_BUTTONS = 12


def find(path=None):
    if path:
        return Path(path)
    for p in SEARCH:
        if p.exists():
            return p
    return None


def load(path=None):
    p = find(path)
    raw = tomllib.loads(p.read_text()) if p else {}
    cfg = {k: {**v, **raw.get(k, {})} for k, v in DEFAULTS.items()}

    buttons = []
    for n, b in enumerate(raw.get("button", [])[:MAX_BUTTONS], 1):
        views = b.get("views", [])
        for v in views:
            if v.get("type") not in VIEW_TYPES or "entity" not in v:
                raise ValueError(f"button {n}: each view needs type ({'/'.join(VIEW_TYPES)}) and entity")
        if not views and "entity" not in b:
            raise ValueError(f"button {n}: needs an entity or views")
        entity = b.get("entity")
        domain, _, obj = (entity or "").partition(".")
        buttons.append({
            "entity": entity,
            "name": b.get("name"),  # falls back to HA's friendly_name
            "fallback_name": obj.replace("_", " ").capitalize() or "View",
            "icon": b.get("icon") or DOMAIN_ICONS.get(domain, "mdi:circle"),
            "service": b.get("service"),  # e.g. "light.turn_on"; default by domain
            "data": b.get("data", {}),
            "views": views,  # tapping cycles through these, then back to the clock
        })
    cfg["buttons"] = buttons

    # Centre sensors: plain entity ids or tables with entity/name/decimals.
    sensors = []
    for s in cfg["centre"]["sensors"][:2]:
        s = {"entity": s} if isinstance(s, str) else dict(s)
        s.setdefault("name", None)
        s.setdefault("decimals", 1)
        sensors.append(s)
    cfg["centre"]["sensors"] = sensors
    cfg["path"] = p
    return cfg


def entities(cfg):
    """Every entity the UI needs states for."""
    ids = [b["entity"] for b in cfg["buttons"] if b["entity"]]
    ids += [v["entity"] for b in cfg["buttons"] for v in b["views"]]
    ids += [s["entity"] for s in cfg["centre"]["sensors"]]
    if cfg["centre"]["weather"]:
        ids.append(cfg["centre"]["weather"])
    return ids


def token(cfg):
    if os.environ.get("HA_TOKEN"):
        return os.environ["HA_TOKEN"].strip()
    f = Path(cfg["homeassistant"]["token_file"]).expanduser()
    return f.read_text().strip() if f.exists() else None
