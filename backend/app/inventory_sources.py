"""Independent lists of what should be protected, used to find machines no backup server knows.

A source turns its input into rows of {name, kind, site, criticality, owner, expected_vendor}. CSV is the only
one implemented; a directory, hypervisor, cloud or CMDB source would be another class with the same `parse`.
"""

import csv
import io

CRITICALITY = ("critical", "high", "standard", "low")
MAX_ROWS = 5000


class CsvSource:
    name = "csv"
    columns = ("name", "type", "site", "criticality", "owner", "vendor")

    def parse(self, content):
        """(rows, problems). Only `name` is required."""
        reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
        fields = [f.strip().lower() for f in reader.fieldnames or []]
        if "name" not in fields:
            raise ValueError("The first row must be column headings and include “name”.")
        reader.fieldnames = fields
        rows, problems, seen = [], [], set()
        for line, raw in enumerate(reader, start=2):
            if len(rows) >= MAX_ROWS:
                problems.append(f"Only the first {MAX_ROWS} rows were read.")
                break
            row = {k: (raw.get(k) or "").strip()[:200] for k in self.columns}
            if not row["name"]:
                problems.append(f"Line {line}: no name.")
                continue
            row["criticality"] = row["criticality"].lower() or "standard"
            row["vendor"] = row["vendor"].lower()
            if row["criticality"] not in CRITICALITY:
                problems.append(f"Line {line}: criticality must be one of {', '.join(CRITICALITY)}.")
                continue
            if row["vendor"] not in ("", "veeam", "commvault"):
                problems.append(f"Line {line}: vendor must be veeam, commvault or empty.")
                continue
            identity = (row["name"].lower(), row["site"].lower())
            if identity in seen:
                problems.append(f"Line {line}: {row['name']} is listed twice for this site.")
                continue
            seen.add(identity)
            rows.append({"name": row["name"], "kind": row["type"], "site": row["site"], "owner": row["owner"],
                         "criticality": row["criticality"], "expected_vendor": row["vendor"] or None})
        return rows, problems


SOURCES = {source.name: source for source in (CsvSource(),)}
