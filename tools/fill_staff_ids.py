# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
r"""Draft ``staff_ids.csv`` (name -> UA Employee Id) from the UA payroll exports (P68).

For ``staff_to_wbs.py``.

Reads the ``Employee Name`` and ``Employee Id`` columns of every payroll export given (the data
dump .xlsx, any sheet, or the Payroll Expenditure Listing .csv files) and matches each Assignee in
the staff allocation to one Employee Id. UA writes names "Last,First Middle"; the allocation may
write "First Last": both are reduced to (first name, last name), suffixes dropped, before matching.
finrep itself never reads names (plan §9); this tool does, locally, and writes only to a
git-ignored
place.

Usage
-----
python tools/fill_staff_ids.py StaffAllocation.xlsx data/staff_ids.csv \\
    "data/ua/2026-10/Data Dump.xlsx" [more payroll files ...]

Ids already in the output file are kept, so ids typed by hand are never overwritten. The ``match``
column says how each id was found: ``kept``, ``name``, ``initial (check)`` (same last name and
first
initial, e.g. Ed and Edward), or blank with ``several ids`` / ``no match in payroll``.
"""

from __future__ import annotations

import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from staff_to_wbs import require_ignored  # noqa: E402

NAME, ID = "Employee Name", "Employee Id"
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def code(v) -> str:
    """Return an id cell as text: a whole-number float loses its ``.0``, None is blank."""
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def rows_of(path: Path):
    """Yield every row of every sheet (xlsx) or of the file (csv); ``None`` starts a sheet.

    A csv may be comma or tab separated, in any of UA's encodings.
    """
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            ws.reset_dimensions()
            yield None
            yield from ws.iter_rows(values_only=True)
        wb.close()
    else:  # UA's listings may be UTF-16 and tab-separated: decode as the adapter does
        import io

        from finrep.ua_analytics import _decode

        text = _decode(path.read_bytes())
        rows = []
        for d in (",", "\t"):
            rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=d))
            if any(NAME in r and ID in r for r in rows):
                break
        yield None
        yield from rows


def pairs(path: Path) -> set[tuple[str, str]]:
    """Collect (Employee Name, Employee Id) pairs under any header row holding both columns.

    Repeated headers are read too.
    """
    found, cols = set(), None
    for row in rows_of(path):
        if row is None:
            cols = None
            continue
        cells = [code(c) for c in row]
        if NAME in cells and ID in cells:
            cols = cells.index(NAME), cells.index(ID)
            continue
        if cols and len(cells) > max(cols):
            n, i = cells[cols[0]], cells[cols[1]]
            if n and i:
                found.add((n, i))
    return found


def key(name: str) -> tuple[str, str]:
    """Reduce a name to (first, last), lower case, without punctuation or suffix.

    'Doe Jr.,Jane Q' and 'Jane Doe' both give ('jane', 'doe').
    """
    s = str(name).strip().lower()
    if "," in s:
        last, first = s.split(",", 1)
    else:
        parts = [p for p in s.split() if re.sub(r"[^a-z]", "", p) not in SUFFIXES]
        first, last = (parts[0], parts[-1]) if len(parts) > 1 else (s, "")
    first = re.sub(r"[^a-z]", "", (first.split() or [""])[0])
    last = [w for w in re.sub(r"[^a-z ]", "", last).split() if w not in SUFFIXES]
    return first, (last[-1] if last else "")


def main(argv: list[str]) -> int:
    """Command line: payroll exports and the staff allocation workbook -> ``staff_ids.csv``."""
    if len(argv) < 3:
        sys.exit(__doc__)
    alloc, dst, sources = Path(argv[0]), Path(argv[1]), [Path(p) for p in argv[2:]]
    require_ignored(dst)

    found = set()
    for p in sources:
        got = pairs(p)
        print(f"{p.name}: {len(got)} name/id pairs")
        found |= got
    if not found:
        sys.exit(f"no '{NAME}' and '{ID}' columns found in {[p.name for p in sources]}")
    by_name, by_last = defaultdict(set), defaultdict(set)
    for n, i in found:
        first, last = key(n)
        by_name[(first, last)].add(i)
        by_last[last].add((first, i))

    names = sorted(pd.read_excel(alloc)["Assignee"].dropna().astype(str).str.strip().unique())
    old = {}
    if dst.exists():
        prev = pd.read_csv(dst, dtype=str, keep_default_na=False)
        old = {
            r["name"]: r["person_id"] for r in prev.to_dict("records") if r.get("person_id", "")
        }

    out, how = [], defaultdict(list)
    for n in names:
        if n in old:
            out.append((n, old[n], "kept"))
            how["kept"].append(n)
            continue
        first, last = key(n)
        hit, why = by_name.get((first, last), set()), "name"
        if not hit:  # 'Ed' vs 'Edward': same last name and first initial
            hit, why = (
                {i for g, i in by_last.get(last, set()) if first and g[:1] == first[:1]},
                "initial (check)",
            )
        if len(hit) == 1:
            out.append((n, hit.pop(), why))
            how[why].append(n)
        else:
            why = "several ids" if hit else "no match in payroll"
            out.append((n, "", why))
            how[why].append(n)

    dst.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(out, columns=["name", "person_id", "match"]).to_csv(dst, index=False)
    print(
        f"\nwrote {dst}: {len(out)} names · " + " · ".join(f"{k} {len(v)}" for k, v in how.items())
    )
    for k in ("initial (check)", "several ids", "no match in payroll"):
        if how[k]:
            print(f"\n{k} (fill or check person_id by hand):")
            for n in how[k]:
                print(f"  {n}")
    print(
        "\n'no match' is expected for people not paid from these accounts "
        "(other institutions, Non-project rows);"
        "\notherwise the two files spell the name differently (Bob vs Robert): "
        "type the id by hand."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
