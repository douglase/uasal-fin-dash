# uasal-fin-dash

> Monthly cost reports for instrument projects, built from the accounting system's own extracts and the hardware
> budget.

<div class="audience">
<b>Two audiences, one site.</b> This page and the <b>For managers and analysts</b> section are written for
project managers, financial analysts, and leadership: no Python and no command line. The <b>User guide</b>,
<b>API reference</b>, and <b>Development</b> sections are for the people who run and extend the software, and
follow the conventions of the <a href="https://docs.astropy.org/en/latest/development/docguide.html">astropy documentation guide</a>.
</div>

## What you get every month

One [**monthly cost report**](example/ledger_cost_report.html ':ignore') in two parts, both built from the same numbers:

| Part | Who reads it | What it answers |
|---|---|---|
| **A. At a glance** (one page) | performer and customer management | Will it cost more than planned? Has the estimate moved since last month, and what moved it? Where is the variance, and why? Is it funded, and through which month? What decisions are needed this month? |
| **B–J. The detail** | the customer's financial management office and the project office | What did the project spend this month and to date, by element of cost and by work element? What will the rest cost, and when? Every variance with its explanation, the hardware by specification, the workforce, and the data-quality ledger. |

A second page, [**Budget by WBS**](example/ledger_budget_report.html ':ignore'), lists the complete budget by work
element, opening on the elements that carry most of the cost, with a cumulative-cost chart for those elements and one
for every element. A third page, [**Recent expenses**](example/ledger_expense_summary.html ':ignore'), tabulates the S-curve's values for
the last closed month and the last pay periods, each with its five largest expense lines, so the report can be
reconciled against a payroll system that closes by pay period. A fourth page, [**Cost risk**](example/ledger_risk_report.html ':ignore'),
asks *how far could the estimate at completion move?*: it draws the remaining labor of each work element and each
hardware item thousands of times within their stated uncertainties and shows how likely the project is to finish
within its budget and its funding. A bar at the top of each page lists every report, with the current page's
sections beneath it.

Both parts carry the same **estimate at completion (EAC)**. That is the number everyone is really asking for:
*what will this project have cost when it is done, given what it has spent and what is left to do?*

The example report, and the other **Live example** links in the sidebar, are a complete worked example with invented
numbers: the Far Ultraviolet Camera/Spectrograph (FUVC) that the Naval Research Laboratory (NRL) built for NASA and
Apollo 16 operated on the Moon in April 1972, reported as of December 1971, four months before launch. The instrument
and the milestones are historical; every dollar and every person is invented. See
[Worked example: Carruthers FUVC](guide/example-carruthers.md).

## How it works

**Inputs.** Each month the accounting office exports four flat files: transactions, payroll distribution, open purchase
orders, and the system's own control totals. The project team maintains a handful of small tables: the work breakdown
structure (WBS), who is on which team, the staffing forecast, planned non-labor spending, the frozen baseline (the
approved budget, for a University of Arizona project the routed one), and the log of authorized changes. The hardware
estimate comes straight from the engineering side's [pdmbomgen](https://github.com/douglase/pdmbomgen) budget tables,
which cost the bill of materials by procurement specification. The baseline and changes make the budget; the
forecasts and the engineering estimate make the estimate at completion; the report sets one against the other.

**One table, checked.** finrep joins all of this into one long table of cost lines and checks it. Does the detail
reproduce the accounting system's totals, to the cent? Does every dollar sit on a valid work element? Does the hardware
total match pdmbomgen's own?

**Receipts.** Every check writes a receipt with its numbers, so a reader can see *why* a number is believed, and the
report lists anything that needs action at the top.

## Where to go next

- **I have to read this month's report.** See [Reading the report](howto/reading-the-report.md).
- **I have to update the forecast or explain a variance.** See [Editing the inputs](howto/editing-inputs.md).
- **I run the monthly cycle.** See [The monthly update, step by step](howto/monthly-update.md).
- **I have a question.** See [Questions and answers](howto/faq.md).
- **I want to install it or adapt it to our accounting system.** See the [User guide](guide/).
- **I want to change the code.** See [Contributing](development/contributing.md) and the [API reference](api/).

## Where the method comes from

The report structure follows NASA's contractor financial management reporting rules, NASA Procedural Requirements
(NPR) 9501.2E and its NASA Form 533 (NF 533), as a *tailored best practice*. The cost tables carry the form's
columns 7 to 10 with the form's definitions, so a NASA reader finds what they expect; the guide's *Forecast and EAC*
page traces them column by column, and section C of the report also gives the form's printed layout. The same
structure works whether the funding is federal, private, or internal.
The work breakdown structure uses the NASA standard Level 2 elements (NPR 7120.5) with MIL-STD-881 payload elements
beneath them. Data-reliability practice follows GAO-20-283G. The controls follow the GAO Green Book. Published labor
figures use small-cell suppression (FCSM Statistical Policy Working Paper 22) so that no individual's pay can be
inferred. The design decisions are in the [decision log](development/decisions.md). The
[cost-control feature matrix](development/feature-matrix.md) sets the report against wider cost-control practice and
ranks the additions proposed next.
