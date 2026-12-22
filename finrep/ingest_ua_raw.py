# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Direct UA Analytics export loader: PLACEHOLDER (decision P10).

Plan refs: §5.2 steps 3-9, §5.7.3 (must reproduce profiler counts/sums),
§3.2 (source_map), decisions P8 (multi-stream), P11 (periods as time key).
"""

from __future__ import annotations

import pandas as pd

# Headers observed in the UA Analytics extracts embedded in the Sept/July
# monthly workbooks. NOT from published UA documentation (lookup failed);
# replace with the official column list when available.
EXPECTED_HEADERS: dict[str, list[str]] = {
    "gl": [
        "AccountNumber",
        "Sub Account Number",
        "Object Code",
        "Object Code Name",
        "Consolidation Code",
        "Current Month Actuals",
        "Encumbrance Amount",
        "Fiscal Year",
        "Period Number",
        "Balance Type Code",
        "Reference Document Number",
        "Vendor Name",
    ],
    "labor": [
        "Salary or ERE",
        "Fiscal Year",
        "Fiscal Period",
        "Account Number",
        "Employee Id",
        "Employee Name",
        "Object Code",
        "Hours Worked",
        "Expenditure Amount",
        "Pay Period Earn Date",
        "Document Type Code",
    ],
    "encumbrance": [
        "Fiscal Year",
        "Account Number",
        "Sub-Account Number",
        "Object Code",
        "Balance Type",
        "Document Number",
        "Open Amount",
        "Closed Amount",
        "Outstanding Amount",
    ],
}

# Never read (plan §9): per-person pay rates and re-identifying position IDs.
FORBIDDEN_HEADERS = {"Annual Rate (Primary Job)", "Rate", "Position Number"}


def missing_headers(columns: list[str], stream: str) -> list[str]:
    """Header-contract check (implemented): which expected headers are absent."""
    norm = {c.strip().casefold() for c in columns}
    return [h for h in EXPECTED_HEADERS[stream] if h.casefold() not in norm]


def load_ua_analytics_export(
    path: str, stream: str, source_map: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Load one raw UA Analytics export (one stream per file) to canonical columns.

    TODO
    ----
    1. Snapshot + sha256 (§5.2.1); refuse to open a non-read-only copy.
    2. Header row via source_map alias hits (§5.2.3); occurrence selector for
       duplicate headers (Object Code x3, Document Number x2, Account Number x2).
    3. dtype=str for all ID/code columns; exclude FORBIDDEN_HEADERS via usecols.
    4. Stop at first blank row where configured (SOBO pasted pivots).
    5. Periods: keep fiscal_year/fiscal_period; P13 and PO 'BB' per decision P11.
    6. Labor: assert Account Number col E == col AA, else CHK20 (open Q8).
    7. GL: drop Consolidation PERS rows (labor comes from labor stream, R9).
    8. Encumbrance: detect layout by column set (July Open/Closed/Outstanding vs
       Sept Available/Liquidated); only the former feeds T1 (decision P15).
    9. Reproduce profiler data-row count and per-column sums for the same sha (§5.7.3).
    10. Replace EXPECTED_HEADERS with UA's documented column list.
    """
    raise NotImplementedError("Raw UA Analytics loader pending; see TODO in docstring.")
