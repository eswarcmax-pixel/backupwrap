"""Turn the data file of Veeam's REST reference into backend/app/catalog/veeam-operations.json.

    python -I scripts/extract_veeam.py <redocly-state.js>

Only facts are kept: method, path, operation id, summary, section, roles and schema names.
"""

import json
import re
import sys
from pathlib import Path

SOURCE = "https://helpcenter.veeam.com/references/vbr/13/rest/1.3-rev3"


def schema(node):
    """The name of the schema a request or response body refers to."""
    content = (node or {}).get("content") or {}
    body = next(iter(content.values()), {}).get("schema") or {}
    ref = body.get("$ref") or (body.get("items") or {}).get("$ref")
    return ref.rsplit("/", 1)[-1] if ref else (body.get("type") or "")


def main(path):
    text = Path(path).read_text(encoding="utf-8")
    start = text.index("JSON.parse(") + len("JSON.parse(")
    literal, _ = json.JSONDecoder().raw_decode(text, start)
    state, _ = json.JSONDecoder().raw_decode(literal)
    version = state["definition"]["data"]["versions"][0]
    spec = version["spec"]
    operations = []
    for url, item in spec["paths"].items():
        for method, op in item.items():
            if method not in ("get", "post", "put", "delete", "patch"):
                continue
            roles = re.search(r"Available to\*\*(?:&#58;|:)\s*(.*?)(?:<|$)", op.get("description") or "", re.M)
            operations.append({
                "method": method.upper(), "path": url, "id": op.get("operationId", ""),
                "summary": op.get("summary", ""), "section": (op.get("tags") or [""])[0],
                "roles": roles[1].rstrip(". ") if roles else "",
                "request": schema(op.get("requestBody")),
                "response": schema((op.get("responses") or {}).get("200") or (op.get("responses") or {}).get("201")),
                "deprecated": bool(op.get("deprecated")),
            })
    operations.sort(key=lambda o: (o["section"], o["path"], o["method"]))
    out = Path(__file__).resolve().parents[1] / "backend/app/catalog/veeam-operations.json"
    head = {"vendor": "veeam", "revision": version["title"], "source": SOURCE, "retrieved": "2026-12-27",
            "complete": True}
    lines = ",\n  ".join(json.dumps(o, ensure_ascii=False) for o in operations)
    out.write_text(json.dumps(head)[:-1] + ',\n "operations": [\n  ' + lines + "\n ]}\n", encoding="utf-8")
    print(len(operations), "operations,", sum(not o["roles"] for o in operations), "without stated roles")


main(sys.argv[1])
