# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Report content and serialisation (text, CSV, dict).

Every amount of a line is per assembly: the line cost of a part used
4 times is 4 x its unit cost plus its share of the setup costs.

Pure Python, standard library only.
"""

import csv
import io
from dataclasses import dataclass, field
from typing import List, Optional

from ..report import LINE_STATUSES as STATUSES  # noqa: F401  ("ok", "unassigned", "error")

DISCLAIMER = ("Estimate only, not a quote: the result is only as good as the cost data "
              "file and the models used. Ask your suppliers for prices.")


@dataclass
class CostItem:
    """One cost post of a line: the material, the purchase, or one process."""
    category: str        # "material", "purchase" or "process"
    name: str            # material name, part reference or process name
    model: str           # "per_kg", "price_break", or a process model
    driver: float        # quantity the rate applies to, per part
    driver_unit: str
    rate: float
    unit_cost: float     # per part, setup excluded
    setup_cost: float    # setup share per assembly (setup_cost / batch size)
    line_cost: float     # per assembly: quantity x unit_cost + setup_cost
    explanation: str = ""


@dataclass
class Line:
    key: str
    label: str
    quantity: int
    status: str = "ok"
    kind: str = ""                  # "made" or "purchased" when costed
    material: str = ""              # material name or purchased part reference
    unit_mass_kg: Optional[float] = None
    items: List[CostItem] = field(default_factory=list)
    message: str = ""

    @property
    def costed(self):
        return self.status == "ok"

    @property
    def total_mass_kg(self):
        return None if self.unit_mass_kg is None else self.unit_mass_kg * self.quantity

    def _sum(self, category):
        if not self.costed:
            return None
        return sum(i.line_cost for i in self.items if i.category == category)

    @property
    def material_cost(self):
        return self._sum("material")

    @property
    def purchase_cost(self):
        return self._sum("purchase")

    @property
    def process_cost(self):
        """Processes, setup shares included."""
        return self._sum("process")

    @property
    def setup_cost(self):
        if not self.costed:
            return None
        return sum(i.setup_cost for i in self.items)

    @property
    def total_cost(self):
        if not self.costed:
            return None
        return sum(i.line_cost for i in self.items)

    @property
    def unit_cost(self):
        """Line cost / quantity (setup shares included)."""
        t = self.total_cost
        return None if t is None else t / self.quantity

    @property
    def basis(self):
        """Short statement of the models the cost comes from."""
        if not self.costed:
            return self.status
        parts = []
        for i in self.items:
            if i.category == "material":
                parts.append("material %s per_kg" % i.name)
            elif i.category == "purchase":
                parts.append("purchased %s price_break" % i.name)
            else:
                parts.append("%s %s%s" % (i.name, i.model, " + setup" if i.setup_cost else ""))
        return "; ".join(parts)


def _money(v):
    return "-" if v is None else "%.2f" % v


def _mass(v):
    return "-" if v is None else "%.3f" % v


def _cell(text):
    """A text cell of the CSV: a leading = + - @ (or tab, carriage return)
    would be read as a formula by a spreadsheet; an apostrophe keeps it a
    text."""
    text = "" if text is None else str(text)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def _num(v):
    return "" if v is None else repr(round(float(v), 9))


@dataclass
class Report:
    currency: str
    batch_size: int
    lines: List[Line]
    source: str = ""
    data_source: str = ""
    disclaimer: str = DISCLAIMER

    # -- totals ------------------------------------------------------------
    @property
    def costed_lines(self):
        return [ln for ln in self.lines if ln.costed]

    @property
    def total_cost(self):
        """Per assembly, costed lines only."""
        return sum(ln.total_cost for ln in self.costed_lines)

    @property
    def batch_cost(self):
        return self.total_cost * self.batch_size

    @property
    def total_mass_kg(self):
        """Per assembly, costed lines only."""
        return sum(ln.total_mass_kg for ln in self.costed_lines)

    @property
    def unassigned(self):
        return [ln for ln in self.lines if ln.status == "unassigned"]

    @property
    def errors(self):
        return [ln for ln in self.lines if ln.status == "error"]

    @property
    def complete(self):
        """True when every line is costed."""
        return all(ln.costed for ln in self.lines)

    def line_named(self, label):
        for ln in self.lines:
            if ln.label == label:
                return ln
        raise KeyError(label)

    def share(self, line):
        t = self.total_cost
        if not line.costed or t <= 0:
            return None
        return line.total_cost / t

    def breakdown(self):
        """[(post, amount per assembly, share)] sorted by amount: material,
        purchased parts, then each process (setup included)."""
        posts = {}
        for ln in self.costed_lines:
            for i in ln.items:
                if i.category == "material":
                    key = "Material"
                elif i.category == "purchase":
                    key = "Purchased parts"
                else:
                    key = "Process: " + i.name
                posts[key] = posts.get(key, 0.0) + i.line_cost
        t = self.total_cost
        rows = [(k, v, (v / t) if t > 0 else None) for k, v in posts.items()]
        rows.sort(key=lambda r: -r[1])
        return rows

    # -- serialisation -------------------------------------------------------
    def to_text(self):
        c = self.currency
        out = ["Cost estimate%s" % (" of " + self.source if self.source else ""),
               "Batch size: %d assemblies. Currency: %s.%s"
               % (self.batch_size, c,
                  (" Data: " + self.data_source) if self.data_source else ""),
               ""]
        head = ("Part", "Qty", "Material/ref", "Unit kg", "Total kg", "Material",
                "Purchase", "Processes", "Total", "Status")
        rows = []
        for ln in self.lines:
            rows.append((ln.label, str(ln.quantity), ln.material or "-",
                         _mass(ln.unit_mass_kg), _mass(ln.total_mass_kg),
                         _money(ln.material_cost), _money(ln.purchase_cost),
                         _money(ln.process_cost), _money(ln.total_cost), ln.status))
        widths = [max(len(r[k]) for r in rows + [head]) for k in range(len(head))]
        fmt = "  ".join("%%-%ds" % w if k in (0, 2, 9) else "%%%ds" % w
                        for k, w in enumerate(widths))
        out.append((fmt % head).rstrip())
        out.append("  ".join("-" * w for w in widths))
        for r in rows:
            out.append((fmt % r).rstrip())
        out.append("")
        out.append("Total per assembly: %s %s, %s kg (costed lines only)"
                   % (_money(self.total_cost), c, _mass(self.total_mass_kg)))
        out.append("Total per batch of %d: %s %s" % (self.batch_size, _money(self.batch_cost), c))
        if not self.complete:
            out.append("INCOMPLETE: %d unassigned, %d in error; these lines are not in the totals."
                       % (len(self.unassigned), len(self.errors)))
        out.append("")
        out.append("Breakdown per assembly:")
        for name, amount, share in self.breakdown():
            out.append("  %-30s %12s %s  %5.1f %%" % (name, _money(amount), c, 100 * (share or 0)))
        out.append("")
        out.append("Details:")
        for ln in self.lines:
            out.append("  %s (x%d): %s" % (ln.label, ln.quantity, ln.status))
            if ln.message:
                out.append("    %s" % ln.message)
            for i in ln.items:
                out.append("    %-9s %-20s %s = %s per part, %s per assembly"
                           % (i.category, i.name, i.explanation, _money(i.unit_cost),
                              _money(i.line_cost)))
        out.append("")
        out.append(self.disclaimer)
        return "\n".join(out)

    CSV_COLUMNS = ("part", "object", "quantity", "status", "kind", "material_or_reference",
                   "unit_mass_kg", "total_mass_kg", "material_cost", "purchase_cost",
                   "process_cost", "setup_cost", "total_cost", "unit_cost", "share",
                   "currency", "cost_basis", "message")

    def to_csv(self):
        """CSV text, one row per line (amounts per assembly), then a total
        row and the disclaimer."""
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(self.CSV_COLUMNS)
        for ln in self.lines:
            w.writerow((_cell(ln.label), _cell(ln.key), ln.quantity, ln.status, ln.kind,
                        _cell(ln.material),
                        _num(ln.unit_mass_kg), _num(ln.total_mass_kg),
                        _num(ln.material_cost), _num(ln.purchase_cost), _num(ln.process_cost),
                        _num(ln.setup_cost), _num(ln.total_cost), _num(ln.unit_cost),
                        _num(self.share(ln)), _cell(self.currency), _cell(ln.basis),
                        _cell(ln.message)))
        w.writerow(("TOTAL per assembly", "", "", "complete" if self.complete else "incomplete",
                    "", "", "", _num(self.total_mass_kg), "", "", "", "",
                    _num(self.total_cost), "", "1.0" if self.total_cost > 0 else "",
                    self.currency, "batch size %d" % self.batch_size, self.disclaimer))
        return buf.getvalue()

    def write_csv(self, path):
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(self.to_csv())

    def to_dict(self):
        return {
            "source": self.source,
            "data_source": self.data_source,
            "currency": self.currency,
            "batch_size": self.batch_size,
            "total_cost": self.total_cost,
            "batch_cost": self.batch_cost,
            "total_mass_kg": self.total_mass_kg,
            "complete": self.complete,
            "breakdown": [{"post": n, "amount": a, "share": s} for n, a, s in self.breakdown()],
            "lines": [{
                "part": ln.label, "object": ln.key, "quantity": ln.quantity,
                "status": ln.status, "kind": ln.kind, "material_or_reference": ln.material,
                "unit_mass_kg": ln.unit_mass_kg, "total_mass_kg": ln.total_mass_kg,
                "material_cost": ln.material_cost, "purchase_cost": ln.purchase_cost,
                "process_cost": ln.process_cost, "setup_cost": ln.setup_cost,
                "total_cost": ln.total_cost, "share": self.share(ln),
                "cost_basis": ln.basis, "message": ln.message,
                "items": [vars(i).copy() for i in ln.items],
            } for ln in self.lines],
            "disclaimer": self.disclaimer,
        }
