"""Labels from the terminology registry (terminology.json), which the frontend reads too."""

import json
from pathlib import Path

REGISTRY = json.loads((Path(__file__).parent / "terminology.json").read_text(encoding="utf-8"))


def term(key, vendor=None):
    """The vendor's own word, else the unified one."""
    entry = REGISTRY["entities"][key]
    return entry.get(vendor) or entry["unified"] or entry["commvault"] or entry["veeam"]


def component_name(kind, vendor=None):
    key = REGISTRY["components"].get(kind)
    return term(key, vendor) if key else kind


def action_label(action, vendor=None):
    entry = REGISTRY["actions"][action]
    native = entry.get(vendor)
    return native["label"] if native else entry["unified"]
