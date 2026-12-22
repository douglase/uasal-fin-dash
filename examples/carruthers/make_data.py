#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# SPDX-FileCopyrightText: 2026 E Douglas, University of Arizona and contributors
"""Generate the SYNTHETIC ledger extracts for the Carruthers FUVC worked example.

Writes, deterministically (fixed seed, so a rebuild is byte-identical):

    data/actuals.csv          non-payroll transactions, July 1970 .. January 1972
    data/payroll.csv          payroll distribution lines per person and pay date (post_date), two
    or three per month
    data/encumbrances.csv     purchase-order commitments and their relief
    data/control_totals.csv   the "accounting system's" cumulative totals (check R2)
    labor_forecast.csv        FTE by person and month, January .. September 1972
    baseline.csv              the time-phased plan frozen at authority to proceed (July 1970)

The project history (NRL built the Far Ultraviolet Camera/Spectrograph and delivered it to NASA
MSC for Apollo 16, flown April 1972) is real; the people, dollars and transactions are invented.
Everything is parameterised at the top of this file so the story is easy to read and to change.
Run from anywhere:  python3 examples/carruthers/make_data.py
"""

from __future__ import annotations

import csv
import math
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
SEED = 201
FY_START_MONTH = 7  # the federal fiscal year began on 1 July until FY1976
STD_HOURS = 2080 / 12
FRINGE = 0.14
OVERHEAD = 0.60  # on direct labor + fringe        (object 9100)
GA = 0.06  # on direct cost except equipment (object 9200)

MONTHS_ACTUAL = (
    [(1970, m) for m in range(7, 13)] + [(1971, m) for m in range(1, 13)] + [(1972, 1)]
)  # Jan 1972 is post as-of
AS_OF = (1971, 12)
MONTHS_FORECAST = [(1972, m) for m in range(1, 10)]
MONTHS_ALL = MONTHS_ACTUAL[:-1] + MONTHS_FORECAST

# ---- phases (calendar month -> phase) -------------------------------------------------------
PHASES = [
    ("design", (1970, 7), (1971, 5)),
    ("build", (1971, 6), (1971, 9)),
    ("test", (1971, 10), (1972, 1)),
    ("delivery", (1972, 2), (1972, 4)),
    ("postflight", (1972, 5), (1972, 9)),
]


def phase_of(ym):
    for name, a, b in PHASES:
        if a <= ym <= b:
            return name
    raise ValueError(ym)


# ---- planned FTE per person per phase (the baseline AND the forecast) -----------------------
PLAN = {  # person: (design, build, test, delivery, postflight)
    "P01": (0.50, 0.50, 0.50, 0.60, 0.70),  # PI
    "P02": (1.00, 1.00, 1.00, 1.00, 0.50),  # Project manager
    "P03": (0.50, 0.50, 0.50, 0.50, 0.30),  # Administrative officer
    "P04": (1.00, 1.00, 0.80, 0.30, 0.00),  # Optical engineer
    "P05": (0.80, 1.00, 1.00, 0.20, 0.00),  # Optical technician
    "P06": (1.00, 1.00, 1.00, 0.50, 0.00),  # Electronics engineer
    "P07": (0.80, 1.00, 1.00, 0.30, 0.00),  # Electronics engineer
    "P08": (0.50, 1.00, 1.00, 0.30, 0.00),  # Electronics technician
    "P09": (1.00, 1.00, 0.70, 0.30, 0.00),  # Mechanical engineer
    "P10": (0.50, 1.00, 0.50, 0.00, 0.00),  # Machinist
    "P11": (1.00, 0.80, 0.20, 0.00, 0.00),  # Draftsman
    "P12": (1.00, 1.00, 1.00, 1.00, 1.00),  # Detector physicist
    "P13": (0.80, 1.00, 1.00, 0.50, 0.50),  # Vacuum technician
    "P14": (0.00, 1.00, 1.00, 1.00, 0.50),  # I&T technician
    "P15": (0.80, 0.80, 1.00, 1.00, 0.40),  # Systems engineer
}
PHASE_IDX = {"design": 0, "build": 1, "test": 2, "delivery": 3, "postflight": 4}
# where a person's effort lands when the phase moves them off their home WBS (forecast and
# baseline)
PHASE_WBS = {
    "P14": {"delivery": "10.1"},
    "P15": {"delivery": "10.1"},
    "P01": {"postflight": "4.2"},
    "P12": {"postflight": "4.2"},
    "P13": {"postflight": "9.1"},
    "P02": {"postflight": "4.2"},
}
# actual effort ran above plan while the detector slipped (Aug-Dec 1971) for these people
SLIP = {"P06": 1.12, "P07": 1.12, "P08": 1.15, "P12": 1.15, "P13": 1.10, "P14": 1.10}

# ---- procurements: (po, spec, wbs, object, encumbrance events, invoice events) ---------------
# encumbrance events: (ym, +amount); invoices: (ym, amount) relieve the encumbrance by the same
# amount
PROCUREMENTS = [
    dict(
        po="PO-71-0412",
        spec="RFQ-OPTICS-001",
        wbs="5.1.7.1",
        obj="2500",
        vendor="NRL Optical Shop",
        desc="Primary mirror, objective grating, barrel (flight + backup 1)",
        enc=[((1971, 2), 85000.00), ((1971, 10), 8500.00)],
        inv=[((1971, 6), 42500.00), ((1971, 9), 38250.00), ((1971, 11), 12750.00)],
    ),
    dict(
        po="PO-71-0533",
        spec="RFQ-OPTICS-001",
        wbs="5.1.7.1",
        obj="2500",
        vendor="NRL Optical Shop",
        desc="Backup optical assembly 2 (CR-01)",
        enc=[((1971, 7), 12000.00)],
        inv=[((1971, 12), 12000.00)],
    ),
    dict(
        po="PO-71-0388",
        spec="RFQ-DETECTOR-001",
        wbs="5.1.8.1",
        obj="2500",
        vendor="NRL Electron Optics Branch",
        desc="Electrographic tube, film transport, canister (flight + backup 1)",
        enc=[((1971, 1), 120000.00), ((1971, 9), 30000.00)],
        inv=[
            ((1971, 5), 36000.00),
            ((1971, 8), 48000.00),
            ((1971, 10), 30000.00),
            ((1971, 11), 21000.00),
        ],
    ),
    dict(
        po="PO-71-0601",
        spec="RFQ-DETECTOR-001",
        wbs="5.1.8.1",
        obj="2500",
        vendor="NRL Electron Optics Branch",
        desc="Second backup detector assembly (CR-01 option)",
        enc=[((1971, 10), 30000.00)],
        inv=[],
    ),
    dict(
        po="PO-71-0455",
        spec="RFQ-MECH-001",
        wbs="5.1.2.1",
        obj="2500",
        vendor="Chesapeake Precision Machining",
        desc="Tripod, azimuth table, clamp, handle (fixed price)",
        enc=[((1971, 6), 18500.00)],
        inv=[((1971, 9), 18500.00)],
    ),
    dict(
        po="PO-71-0620",
        spec="RFQ-POWER-001",
        wbs="5.1.4",
        obj="2600",
        vendor="Eveready Industrial",
        desc="Battery cells and case",
        enc=[((1971, 11), 8200.00)],
        inv=[],
    ),
    dict(
        po="PO-71-0588",
        spec="RFQ-FILTER-001",
        wbs="5.1.7.2",
        obj="2600",
        vendor="Harshaw Chemical",
        desc="LiF and CaF2 corrector plate blanks",
        enc=[((1971, 9), 6500.00)],
        inv=[((1971, 11), 3900.00)],
    ),
]

# ---- other non-labor actuals ------------------------------------------------------------------
EQUIPMENT = [
    (
        (1971, 3),
        "JO-7120-01",
        "5.1.1.5",
        14800.00,
        "Vacuum calibration chamber upgrade",
        "Varian Vacuum",
    ),
    ((1971, 11), "JO-7120-02", "9.1", 9600.00, "Microdensitometer (film scanning)", "Joyce-Loebl"),
]
TRAVEL_PLAN = {
    (1970, 7): 400,
    (1970, 8): 900,
    (1970, 9): 1200,
    (1970, 10): 600,
    (1970, 11): 1800,
    (1970, 12): 2400,
    (1971, 1): 700,
    (1971, 2): 900,
    (1971, 3): 1100,
    (1971, 4): 1500,
    (1971, 5): 2600,
    (1971, 6): 800,
    (1971, 7): 1000,
    (1971, 8): 1300,
    (1971, 9): 2100,
    (1971, 10): 1200,
    (1971, 11): 1900,
    (1971, 12): 2300,
}
MATERIALS_WBS = ["5.1.1.4", "5.1.6.1", "5.1.7.1", "5.1.8.2", "5.1.2.1"]
BASELINE_HW = [
    ("5.1.7.1", "SUBCONTRACT", [((1971, 6), 35000), ((1971, 8), 35000)]),  # optics WAG 70k
    (
        "5.1.8.1",
        "SUBCONTRACT",
        [((1971, 4), 30000), ((1971, 7), 40000), ((1971, 10), 30000)],
    ),  # detector 100k
    ("5.1.2.1", "SUBCONTRACT", [((1971, 9), 20000)]),
    ("5.1.4", "MATERIALS", [((1972, 1), 9000)]),
    ("5.1.3", "MATERIALS", [((1972, 2), 4500)]),
    ("5.1.7.2", "MATERIALS", [((1971, 12), 5000)]),
    ("5.1.1.5", "EQUIPMENT", [((1971, 3), 15000)]),
    ("9.1", "EQUIPMENT", [((1971, 11), 9000)]),
]
BASELINE_TRAVEL = {
    "design": 1200,
    "build": 1200,
    "test": 1800,
    "delivery": 3500,
    "postflight": 800,
}
BASELINE_MATERIALS = {
    "design": 900,
    "build": 2200,
    "test": 1800,
    "delivery": 900,
    "postflight": 400,
}
BASELINE_FILM = {"test": 500, "delivery": 600, "postflight": 2000}


PAY_PERIOD_END = (
    1971,
    12,
    24,
)  # a biweekly pay-period end (Friday); every other Friday before and after
PAY_PERIOD_DAYS = 14


def pay_dates(ym):
    """The pay dates (pay-period ends) that fall in calendar month ``ym``."""
    import datetime as _dt

    anchor = _dt.date(*PAY_PERIOD_END)
    first = _dt.date(ym[0], ym[1], 1)
    last = _dt.date(ym[0] + (ym[1] == 12), ym[1] % 12 + 1, 1) - _dt.timedelta(days=1)
    k = (anchor - first).days // PAY_PERIOD_DAYS
    d = anchor - _dt.timedelta(days=PAY_PERIOD_DAYS * k)
    while d > first:
        d -= _dt.timedelta(days=PAY_PERIOD_DAYS)
    out = []
    while d <= last:
        if d >= first:
            out.append(d)
        d += _dt.timedelta(days=PAY_PERIOD_DAYS)
    return out


def fiscal(ym):
    y, m = ym
    fp = (m - FY_START_MONTH) % 12 + 1
    fy = y + (1 if m >= FY_START_MONTH else 0)
    return fy, fp


def read_csv(name):
    with open(HERE / name, newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})


def main():
    rng = random.Random(SEED)
    team = {r["person_id"]: r for r in read_csv("team_map.csv")}
    rates = {
        (r["labor_category"], int(r["fiscal_year"])): (
            float(r["monthly_loaded_rate"]),
            float(r["fringe_rate"]),
        )
        for r in read_csv("rates.csv")
    }
    offset = {
        pid: 1 + rng.uniform(-0.05, 0.05) for pid in sorted(PLAN)
    }  # person-specific pay offset
    payroll, actuals, encs, forecast, baseline = [], [], [], [], []
    labor_by = {}  # (account, wbs, ym) -> salary+fringe, for the indirect allocation
    direct_by = {}  # (account, wbs, ym) -> direct non-equipment $, for G&A

    def active(pid, ym):
        s, e = team[pid]["start"], team[pid]["end"]
        return tuple(map(int, s.split("-"))) <= ym <= tuple(map(int, e.split("-")))

    def wbs_for(pid, ph):
        return PHASE_WBS.get(pid, {}).get(ph, team[pid]["wbs"])

    # ---- payroll actuals ----------------------------------------------------------------------
    for ym in MONTHS_ACTUAL:
        fy, fp = fiscal(ym)
        ph = phase_of(ym)
        for pid in sorted(PLAN):
            if not active(pid, ym):
                continue
            plan_fte = PLAN[pid][PHASE_IDX[ph]]
            if plan_fte == 0:
                continue
            fte = plan_fte * math.exp(rng.gauss(0, 0.08))
            if (1971, 8) <= ym <= (1971, 12):
                fte *= SLIP.get(pid, 1.0)
            if ym[1] in (8, 12):  # leave in August and December
                fte *= rng.uniform(0.75, 0.95)
            fte = min(round(fte, 3), 1.0)
            rate, fr = rates[(team[pid]["labor_category"], fy)]
            salary = round(fte * rate * offset[pid], 2)
            ere = round(salary * fr, 2)
            acct = team[pid]["account"]
            hours = round(fte * STD_HOURS, 1)
            # one line per pay date in the month (the month's totals are split evenly, so monthly
            # figures do not depend on the pay calendar; pay periods straddle months on purpose)
            dates = pay_dates(ym)
            for i, d in enumerate(dates):
                last = i == len(dates) - 1
                sal_i = (
                    round(salary - round(salary / len(dates), 2) * (len(dates) - 1), 2)
                    if last
                    else round(salary / len(dates), 2)
                )
                ere_i = (
                    round(ere - round(ere / len(dates), 2) * (len(dates) - 1), 2)
                    if last
                    else round(ere / len(dates), 2)
                )
                hrs_i = (
                    round(hours - round(hours / len(dates), 1) * (len(dates) - 1), 1)
                    if last
                    else round(hours / len(dates), 1)
                )
                payroll.append(
                    dict(
                        fiscal_year=fy,
                        fiscal_period=fp,
                        account=acct,
                        object_code="1100",
                        person_id=pid,
                        salary_or_ere="SALARY",
                        hours=hrs_i,
                        amount=f"{sal_i:.2f}",
                        post_date=d.isoformat(),
                    )
                )
                payroll.append(
                    dict(
                        fiscal_year=fy,
                        fiscal_period=fp,
                        account=acct,
                        object_code="1200",
                        person_id=pid,
                        salary_or_ere="ERE",
                        hours=0,
                        amount=f"{ere_i:.2f}",
                        post_date=d.isoformat(),
                    )
                )
            k = (acct, wbs_for(pid, ph), ym)
            labor_by[k] = labor_by.get(k, 0.0) + salary + ere

    # ---- non-labor actuals --------------------------------------------------------------------
    def post(ym, acct, obj, name, amount, wbs="", doc="", vendor="", desc="", day=None):
        fy, fp = fiscal(ym)
        d = day or rng.randint(3, 27)
        actuals.append(
            dict(
                post_date=f"{ym[0]}-{ym[1]:02d}-{d:02d}",
                fiscal_year=fy,
                fiscal_period=fp,
                account=acct,
                object_code=obj,
                object_name=name,
                amount=f"{amount:.2f}",
                doc_number=doc,
                vendor=vendor,
                description=desc,
                wbs=wbs,
            )
        )
        if obj != "3100":
            k = (
                acct,
                wbs
                or {
                    "JO-7120-01": "5.1.1.1",
                    "JO-7120-02": "4.1",
                    "JO-7120-03": "10.1",
                    "JO-7120-09": "1",
                }[acct],
                ym,
            )
            direct_by[k] = direct_by.get(k, 0.0) + amount

    for ym in MONTHS_ACTUAL[:-1]:
        t = TRAVEL_PLAN[ym] * rng.uniform(0.8, 1.25)
        post(
            ym,
            "JO-7120-03",
            "2100",
            "Travel of persons",
            round(t, 2),
            wbs="10.1",
            doc=f"TV-{ym[0] % 100}-{rng.randint(1000, 2999)}",
            desc="Travel: MSC Houston / vendor visits",
        )
        ph = phase_of(ym)
        n = {"design": 2, "build": 4, "test": 3}.get(ph, 1)
        for _ in range(n):
            w = rng.choice(MATERIALS_WBS)
            amt = round(
                rng.uniform(150, 1400) * {"design": 1.0, "build": 1.6, "test": 1.3}.get(ph, 1.0), 2
            )
            post(
                ym,
                "JO-7120-01",
                "2600",
                "Supplies and materials",
                amt,
                wbs=w,
                doc=f"REQ-{ym[0] % 100}-{rng.randint(100, 999)}",
                vendor=rng.choice(
                    [
                        "Allied Electronics",
                        "NRL Stockroom",
                        "Edmund Scientific",
                        "Kodak",
                        "Alcoa Metals",
                    ]
                ),
                desc="Laboratory stock and shop materials",
            )
        if ym >= (1971, 8):
            post(
                ym,
                "JO-7120-01",
                "2510",
                "Film and photographic services",
                round(rng.uniform(400, 900), 2),
                wbs="5.1.8.2",
                vendor="NRL Photo Lab",
                desc="Test film processing",
            )
        if ym == (1971, 9):
            post(
                ym,
                "JO-7120-03",
                "2300",
                "Transportation of things",
                620.00,
                wbs="10.1",
                vendor="Air Express",
                desc="Engineering model to MSC for stowage fit check",
            )
    for ym, acct, wbs, amt, desc, vendor in EQUIPMENT:
        post(
            ym,
            acct,
            "3100",
            "Equipment",
            amt,
            wbs=wbs,
            doc=f"PO-{ym[0] % 100}-{rng.randint(300, 699)}",
            vendor=vendor,
            desc=desc,
        )
    # the one deliberate data-quality finding: a December 1971 voucher keyed to January 1972
    # (waived, see waivers.csv)
    post(
        (1972, 1),
        "JO-7120-03",
        "2100",
        "Travel of persons",
        1860.00,
        wbs="10.1",
        doc="TV-71-2231",
        desc="Travel: Houston stowage review (December voucher, posted January)",
        day=6,
    )

    for p in PROCUREMENTS:
        acct = "JO-7120-01"
        for ym, amt in p["enc"]:
            fy, fp = fiscal(ym)
            encs.append(
                dict(
                    fiscal_year=fy,
                    fiscal_period=fp,
                    account=acct,
                    object_code=p["obj"],
                    doc_number=p["po"],
                    vendor=p["vendor"],
                    amount=f"{amt:.2f}",
                    description=("PO issued: " if amt == p["enc"][0][1] else "Change order: ")
                    + p["desc"],
                )
            )
        for ym, amt in p["inv"]:
            fy, fp = fiscal(ym)
            encs.append(
                dict(
                    fiscal_year=fy,
                    fiscal_period=fp,
                    account=acct,
                    object_code=p["obj"],
                    doc_number=p["po"],
                    vendor=p["vendor"],
                    amount=f"{-amt:.2f}",
                    description="Relieved by invoice",
                )
            )
            post(
                ym,
                acct,
                p["obj"],
                "Contractual services" if p["obj"] == "2500" else "Supplies and materials",
                amt,
                wbs=p["wbs"],
                doc=p["po"],
                vendor=p["vendor"],
                desc=f"Invoice: {p['desc']}",
            )

    # ---- indirect actuals: overhead on labor, G&A on direct cost, allocated to the base's WBS
    # ----
    for (acct, wbs, ym), base in sorted(labor_by.items()):
        post(
            ym,
            acct,
            "9100",
            "Laboratory overhead",
            round(base * OVERHEAD, 2),
            wbs=wbs,
            desc=f"Overhead {OVERHEAD:.0%} on labor and fringe",
            day=28,
        )
    ga_base = {}
    for (acct, wbs, ym), v in list(labor_by.items()) + list(direct_by.items()):
        ga_base[(acct, wbs, ym)] = ga_base.get((acct, wbs, ym), 0.0) + v
    # note: direct_by already received the overhead rows via post(); remove them from the G&A base
    for (acct, wbs, ym), base in sorted(labor_by.items()):
        ga_base[(acct, wbs, ym)] -= round(base * OVERHEAD, 2)
    for (acct, wbs, ym), base in sorted(ga_base.items()):
        if ym == (1972, 1):
            continue
        actuals.append(
            dict(
                post_date=f"{ym[0]}-{ym[1]:02d}-28",
                fiscal_year=fiscal(ym)[0],
                fiscal_period=fiscal(ym)[1],
                account=acct,
                object_code="9200",
                object_name="General and administrative",
                amount=f"{round(base * GA, 2):.2f}",
                doc_number="",
                vendor="",
                description=f"G&A {GA:.0%} on direct cost excluding equipment",
                wbs=wbs,
            )
        )

    # ---- control totals: cumulative expense per account and month (plus the one stale voucher)
    # ----
    exp = {}
    for r in actuals + payroll:
        k = (r["account"], int(r["fiscal_year"]), int(r["fiscal_period"]))
        exp[k] = exp.get(k, 0.0) + float(r["amount"])
    open_enc = {}
    for r in encs:
        k = (r["account"], int(r["fiscal_year"]), int(r["fiscal_period"]))
        open_enc[k] = open_enc.get(k, 0.0) + float(r["amount"])
    controls, cum, cum_e = [], {}, {}
    for ym in MONTHS_ACTUAL[:-1]:
        fy, fp = fiscal(ym)
        for acct in ("JO-7120-01", "JO-7120-02", "JO-7120-03", "JO-7120-09"):
            cum[acct] = cum.get(acct, 0.0) + exp.get((acct, fy, fp), 0.0)
            cum_e[acct] = cum_e.get(acct, 0.0) + open_enc.get((acct, fy, fp), 0.0)
            c = cum[acct] + (1860.00 if (acct == "JO-7120-03" and ym == (1971, 12)) else 0.0)
            controls.append(
                dict(
                    fiscal_year=fy,
                    fiscal_period=fp,
                    account=acct,
                    cum_expense=f"{c:.2f}",
                    open_encumbrance=f"{cum_e[acct]:.2f}",
                )
            )

    # ---- labor forecast (FTE) for the open months ---------------------------------------------
    for ym in MONTHS_FORECAST:
        ph = phase_of(ym)
        for pid in sorted(PLAN):
            if not active(pid, ym):
                continue
            fte = PLAN[pid][PHASE_IDX[ph]]
            if ym == (1972, 1) and pid in SLIP:
                fte = min(1.0, round(fte * 1.1, 2))  # the detector slip runs one more month
            if fte <= 0:
                continue
            forecast.append(
                dict(
                    person_id=pid,
                    team=team[pid]["team"],
                    wbs=wbs_for(pid, ph),
                    labor_category=team[pid]["labor_category"],
                    period=f"{ym[0]}-{ym[1]:02d}",
                    fte=f"{fte:.2f}",
                    note=ph,
                )
            )
    forecast.append(
        dict(
            person_id="TBH-IT-01",
            team="Detector",
            wbs="5.1.1.4",
            labor_category="Integration & Test Technician",
            period="1972-02",
            fte="1.00",
            note="to be hired: second I&T technician for backup-unit acceptance",
        )
    )
    forecast.append(
        dict(
            person_id="TBH-IT-01",
            team="Detector",
            wbs="5.1.1.4",
            labor_category="Integration & Test Technician",
            period="1972-03",
            fte="1.00",
            note="to be hired: second I&T technician for backup-unit acceptance",
        )
    )

    # ---- baseline: the plan frozen at authority to proceed -------------------------------------
    def add(wbs, eoc, ym, amt):
        if amt:
            baseline.append(
                dict(wbs=wbs, eoc=eoc, period=f"{ym[0]}-{ym[1]:02d}", amount=f"{amt:.2f}")
            )

    for ym in MONTHS_ALL:
        fy, fp = fiscal(ym)
        ph = phase_of(ym)
        lab_by_wbs, direct_by_wbs = {}, {}
        for pid in sorted(PLAN):
            if not active(pid, ym):
                continue
            fte = PLAN[pid][PHASE_IDX[ph]]
            rate, fr = rates[(team[pid]["labor_category"], fy)]
            sal = round(fte * rate, 2)
            w = wbs_for(pid, ph)
            add(w, "LABOR_DIRECT", ym, sal)
            add(w, "FRINGE", ym, round(sal * fr, 2))
            lab_by_wbs[w] = lab_by_wbs.get(w, 0.0) + sal + round(sal * fr, 2)
        add("10.1", "TRAVEL", ym, BASELINE_TRAVEL[ph])
        direct_by_wbs["10.1"] = BASELINE_TRAVEL[ph]
        add("5.1.1.4", "MATERIALS", ym, BASELINE_MATERIALS[ph])
        direct_by_wbs["5.1.1.4"] = BASELINE_MATERIALS[ph]
        if ph in BASELINE_FILM:
            add("9.1" if ph == "postflight" else "5.1.8.2", "OTHER_DIRECT", ym, BASELINE_FILM[ph])
            direct_by_wbs["9.1" if ph == "postflight" else "5.1.8.2"] = BASELINE_FILM[ph]
        for wbs, eoc, events in BASELINE_HW:
            for eym, amt in events:
                if eym == ym:
                    add(wbs, eoc, ym, amt)
                    if eoc != "EQUIPMENT":
                        direct_by_wbs[wbs] = direct_by_wbs.get(wbs, 0.0) + amt
        for w, base in lab_by_wbs.items():
            add(w, "INDIRECT", ym, round(base * OVERHEAD + base * GA, 2))
        for w, base in direct_by_wbs.items():
            add(w, "INDIRECT", ym, round(base * GA, 2))

    write_csv(
        HERE / "data" / "actuals.csv",
        sorted(
            actuals,
            key=lambda r: (
                int(r["fiscal_year"]),
                int(r["fiscal_period"]),
                r["post_date"],
                r["account"],
                r["object_code"],
                r["wbs"],
                r["amount"],
            ),
        ),
        [
            "post_date",
            "fiscal_year",
            "fiscal_period",
            "account",
            "object_code",
            "object_name",
            "amount",
            "doc_number",
            "vendor",
            "description",
            "wbs",
        ],
    )
    write_csv(
        HERE / "data" / "payroll.csv",
        payroll,
        [
            "fiscal_year",
            "fiscal_period",
            "account",
            "object_code",
            "person_id",
            "salary_or_ere",
            "hours",
            "amount",
            "post_date",
        ],
    )
    write_csv(
        HERE / "data" / "encumbrances.csv",
        sorted(
            encs,
            key=lambda r: (
                int(r["fiscal_year"]),
                int(r["fiscal_period"]),
                r["doc_number"],
                -float(r["amount"]),
            ),
        ),
        [
            "fiscal_year",
            "fiscal_period",
            "account",
            "object_code",
            "doc_number",
            "vendor",
            "amount",
            "description",
        ],
    )
    write_csv(
        HERE / "data" / "control_totals.csv",
        controls,
        ["fiscal_year", "fiscal_period", "account", "cum_expense", "open_encumbrance"],
    )
    write_csv(
        HERE / "labor_forecast.csv",
        forecast,
        ["person_id", "team", "wbs", "labor_category", "period", "fte", "note"],
    )
    write_csv(HERE / "baseline.csv", baseline, ["wbs", "eoc", "period", "amount"])
    tot = sum(
        float(r["amount"])
        for r in actuals + payroll
        if (int(r["fiscal_year"]), int(r["fiscal_period"])) <= fiscal(AS_OF)
    )
    baseline_total = sum(float(r["amount"]) for r in baseline)
    print(
        f"wrote data/: "
        f"{len(actuals)} actuals, {len(payroll)} payroll lines, {len(encs)} encumbrance events, "
        f"{len(controls)} control rows; "
        f"{len(forecast)} forecast rows; {len(baseline)} baseline rows; "
        f"cumulative actuals through {AS_OF}: ${tot:,.2f}; baseline total ${baseline_total:,.2f}"
    )


if __name__ == "__main__":
    main()
