"""Turn Commvault's API library page into backend/app/catalog/commvault-operations.json.

    python -I scripts/extract_commvault.py <library.html>

Only method, path and resource are kept.
"""

import json
import sys
from html.parser import HTMLParser
from pathlib import Path

SOURCE = "https://docs.commvault.com/11.40/software/rest_api_api_library.html"


class Table(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows, self.cell = [], None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.rows.append([])
        elif tag in ("td", "th") and self.rows:
            self.cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.rows[-1].append(" ".join("".join(self.cell).split()))
            self.cell = None

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def main(path):
    table = Table()
    table.feed(Path(path).read_text(encoding="utf-8"))
    operations = [{"method": r[0], "path": r[1].replace(" + request body", "").replace(" +request body", ""),
                   "resource": r[2]} for r in table.rows if len(r) >= 4 and r[0] in ("GET", "POST", "PUT", "DELETE")]
    out = Path(__file__).resolve().parents[1] / "backend/app/catalog/commvault-operations.json"
    head = {"vendor": "commvault", "revision": "11.40", "source": SOURCE, "retrieved": "2026-12-27", "complete": False}
    lines = ",\n  ".join(json.dumps(o, ensure_ascii=False) for o in operations)
    out.write_text(json.dumps(head)[:-1] + ',\n "operations": [\n  ' + lines + "\n ]}\n", encoding="utf-8")
    print(len(operations), "operations")


main(sys.argv[1])
