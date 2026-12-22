# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""`finrep init-inputs`: build the UA workbook pipeline's control workbook from its seed tables.

Needs openpyxl. Writes inputs/report_inputs.xlsx with headers, EOC/boolean drop-downs, and
seed rows. person-level tabs are left EMPTY (§9). The seeds are UA's public object codes, committed
in
``inputs/seeds/``, and the project's ``accounts.csv``, ``splits.csv`` and ``wbs.csv``, which are
kept
with the project's data and copied into ``inputs/seeds/`` of a checkout (decision P63).
"""

from __future__ import annotations

import csv
from pathlib import Path

SEEDS = Path(__file__).resolve().parents[1] / "inputs" / "seeds"
WBS_DROPDOWNS = [
    ("team_map", "wbs"),
    ("labor_forecast", "wbs"),
    ("nonlabor_forecast", "wbs"),
    ("spec_map", "wbs"),
    ("baseline", "wbs"),
    ("changes", "wbs"),
    ("splits", "wbs"),
    ("accounts", "default_wbs"),
]
EMPTY_TABS = {
    "settings": ["key", "value", "notes"],
    "source_map": ["canonical", "required", "aliases", "dtype"],
    "team_map": [
        "emplid",
        "person_name",
        "team",
        "org",
        "function",
        "wbs",
        "alloc_pct",
        "labor_category",
        "start",
        "end",
        "note",
    ],
    "labor_forecast": ["emplid_or_tbh", "team", "wbs", "labor_category", "period", "fte", "note"],
    "rates": ["labor_category", "fy", "monthly_loaded_rate", "ere_rate", "escalation_pct"],
    "nonlabor_forecast": ["wbs", "eoc", "period", "amount", "basis", "note"],
    "spec_map": ["spec", "wbs", "eoc", "need_by", "phasing"],
    "po_map": ["doc_number", "spec", "note"],
    "baseline": ["wbs", "eoc", "period", "amount"],
    "changes": ["change_id", "date", "status", "wbs", "eoc", "period", "delta", "description"],
    "funding": ["fy", "source", "amount_available", "committed_total"],
}
SETTINGS = [
    ("as_of_fiscal_year", "2027", "UA FY (P11)"),
    ("as_of_fiscal_period", "03", "P11"),
    ("report_fy_start_month", "10", ""),
    ("ua_fy_start_month", "7", ""),
    ("fa_rate", "0.1111", "P14"),
    ("min_cell_headcount", "3", "§9"),
    ("var_threshold_pct", "10", ""),
    ("var_threshold_usd", "25000", ""),
]


def main(
    out: str | Path = None, seeds: str | Path = SEEDS, inputs: str | Path | None = None
) -> Path:
    """Write the control workbook from ``seeds`` to ``out``.

    ``out`` defaults to ``<inputs>/report_inputs.xlsx``.

    ``inputs`` is a project's own inputs folder (its ``seeds/`` and ``waivers.csv``, kept in its
    data
    repository); without it the checkout's ``inputs/`` is used.
    """
    if inputs:
        seeds = Path(inputs) / "seeds"
    from openpyxl import Workbook
    from openpyxl.worksheet.datavalidation import DataValidation
    from finrep.seeds import EOC_ENUM

    seeds = Path(seeds)
    out = Path(out or Path(seeds).parent / "report_inputs.xlsx")
    wb = Workbook()
    wb.remove(wb.active)
    for name in ["object_codes", "accounts", "splits"]:
        ws = wb.create_sheet(name)
        with open(seeds / f"{name}.csv", encoding="utf-8", newline="") as fh:
            for row in csv.reader(fh):
                ws.append(row)
        if name == "object_codes":
            dv = DataValidation(type="list", formula1='"' + ",".join(EOC_ENUM) + '"')
            ws.add_data_validation(dv)
            dv.add(f"C2:C{ws.max_row + 200}")
    for name, cols in EMPTY_TABS.items():
        ws = wb.create_sheet(name)
        ws.append(cols)
        if name == "settings":
            for r in SETTINGS:
                ws.append(list(r))
    from finrep.validate import read_wbs_csv
    from finrep.wbs_workbook import add_wbs_dropdown, write_wbs_tabs

    write_wbs_tabs(wb, read_wbs_csv(seeds / "wbs.csv"))
    for tab, col in WBS_DROPDOWNS:
        add_wbs_dropdown(wb[tab], col)
    wb.save(out)
    return out


if __name__ == "__main__":
    print(main())
