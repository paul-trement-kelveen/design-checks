# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""What the reports of the tools have in common: statuses, the Check
record, number formatting and the text table of checks.

Pure Python, standard library only.
"""

import json
from dataclasses import asdict, dataclass
from typing import Any, Optional, Tuple

# Statuses of a check (extrusion and wind tools), from best to worst.
STATUSES = ("ok", "info", "warning", "fail")
SEVERITY = {"ok": 0, "info": 0, "warning": 1, "fail": 2}

# Statuses of a cost line (cost tool).
LINE_STATUSES = ("ok", "unassigned", "error")


@dataclass
class Check:
    """One graded quantity: value, unit, limit, status, a message, the
    point where it occurs (2D in a section or 3D) and the short source of
    the limit."""

    name: str
    value: Optional[float]
    unit: str
    limit: Optional[float]
    status: str
    message: str = ""
    location: Optional[Tuple[float, ...]] = None
    source: str = ""

    def __post_init__(self):
        if self.status not in STATUSES:
            raise ValueError("unknown status %r" % self.status)


def worst_status(checks):
    """Worst status of `checks` ("ok" when only ok or info)."""
    worst = "ok"
    for c in checks:
        if SEVERITY[c.status] > SEVERITY[worst]:
            worst = c.status
    return worst


def fmt(value, unit=""):
    """Number for a text report: 3 decimals without trailing zeros, or 4
    significant digits for very large or very small values; "-" for None."""
    if value is None:
        return "-"
    if isinstance(value, float):
        if value != 0.0 and (abs(value) >= 1e5 or abs(value) < 1e-3):
            text = "%.4g" % value
        else:
            text = ("%.3f" % value).rstrip("0").rstrip(".")
    else:
        text = str(value)
    return text + (" " + unit if unit else "")


def check_table_lines(checks):
    """Aligned text table: Check, Value, Limit, Status, Source."""
    rows = [("Check", "Value", "Limit", "Status", "Source")]
    for c in checks:
        rows.append((c.name, fmt(c.value, c.unit), fmt(c.limit, c.unit), c.status,
                     c.source or "-"))
    widths = [max(len(row[i]) for row in rows) for i in range(5)]
    lines = []
    for k, row in enumerate(rows):
        lines.append("  ".join(row[i].ljust(widths[i]) for i in range(5)).rstrip())
        if k == 0:
            lines.append("  ".join("-" * w for w in widths))
    return lines


def check_notes_lines(checks):
    """"Notes:" block: one line per check that has a message, with its
    location when known. Empty list when no check has a message."""
    notes = [c for c in checks if c.message]
    if not notes:
        return []
    lines = ["", "Notes:"]
    for c in notes:
        loc = ""
        if c.location is not None:
            loc = " at (%s)" % ", ".join(fmt(v) for v in c.location)
        lines.append("- %s: %s%s" % (c.name, c.message, loc))
    return lines


class CheckReport:
    """Mixin for the dataclass reports holding a `checks` list."""

    checks: Any

    @property
    def status(self):
        """Worst status of all checks ("ok" when only ok/info)."""
        return worst_status(self.checks)

    def check_named(self, name):
        for c in self.checks:
            if c.name == name:
                return c
        raise KeyError(name)

    def to_dict(self):
        """Plain dict (JSON serialisable)."""
        d = asdict(self)
        d["status"] = self.status
        return json.loads(json.dumps(d))
