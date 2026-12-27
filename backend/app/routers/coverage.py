"""Feature coverage, read from the audited inventory in catalog/features.json. Nothing here is estimated."""

import json
from pathlib import Path

from fastapi import APIRouter, Depends

from ..deps import tenant
from .connections import listing

router = APIRouter(prefix="/api")
FEATURES = json.loads((Path(__file__).parent.parent / "catalog" / "features.json").read_text(encoding="utf-8"))
SHOWN = ("id", "domain", "vendor", "name", "classification", "documented", "built", "implemented", "operations",
         "real_server", "risk", "fallback", "source")


@router.get("/coverage")
def coverage(t=Depends(tenant)):
    return {
        "features": [{key: feature[key] for key in SHOWN} for feature in FEATURES],
        "connections": [{key: c.get(key) for key in ("id", "name", "vendor", "simulator")} for c in listing(t["org_id"])],
    }
