# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Cost of each part and of the whole assembly.

Input: a list of PartInput (one per distinct part, with its quantity per
assembly and the measures the FreeCAD adapter found) and the user's
CostData. Output: a Report.

Conventions (also in README.md):

- Quantities are per assembly. The batch size is the number of
  assemblies made in one run.
- net mass = volume x density (material parts) or the mass of the data
  file (purchased parts).
- material cost per part = net mass / (1 - scrap_rate) x price_per_kg.
- process cost per part = rate x driver (see PROCESS_MODELS); a process
  setup cost is charged once per line and per batch, so it adds
  setup_cost / batch_size to the line cost per assembly.
- purchased parts: the unit price is read at the ordered quantity,
  quantity per assembly x batch size.

Pure Python, standard library only.
"""

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .data import PROCESS_MODELS, CostData
from .report import CostItem, Line, Report


@dataclass
class PartInput:
    """One distinct part, as found by the adapter (or written by hand)."""
    key: str                      # unique id, e.g. "Document#Object"
    label: str
    quantity: int = 1             # per assembly
    material: str = ""
    processes: Tuple[str, ...] = ()
    purchased: str = ""
    volume_mm3: Optional[float] = None
    extrusion_length_mm: Optional[float] = None
    extrusion_length_source: str = ""
    cut_length_mm: Optional[float] = None
    cut_length_source: str = ""
    hours: Optional[float] = None  # per-part override for per_hour processes
    problem: str = ""              # set by the adapter when the part cannot be measured
    notes: List[str] = field(default_factory=list)

    @property
    def assigned(self):
        return bool(self.material or self.purchased or self.processes)


class _LineError(Exception):
    pass


def _known(names):
    names = sorted(names)
    return ", ".join("'%s'" % n for n in names) if names else "none in the data file"


def _driver(process, part, mass_kg):
    """(value, explanation) of the quantity the process rate applies to."""
    model = process.model
    if model == "per_kg":
        return mass_kg, "net mass"
    if model == "per_metre":
        if part.extrusion_length_mm is None:
            raise _LineError("process '%s' needs an extruded length, none found"
                             % process.name)
        return part.extrusion_length_mm / 1000.0, \
            "extruded length, " + (part.extrusion_length_source or "given")
    if model == "per_cut_metre":
        if part.cut_length_mm is None:
            raise _LineError("process '%s' needs a cut length, none found (set CostCutLength)"
                             % process.name)
        return part.cut_length_mm / 1000.0, "cut length, " + (part.cut_length_source or "given")
    if model == "per_part":
        return 1.0, "per part"
    if model == "per_hour":
        if part.hours is not None:
            return part.hours, "time per part, given on the object"
        return process.hours, "time per part, from the data file"
    raise _LineError("unknown model '%s'" % model)  # parse_data prevents this


def _cost_line(part, data, batch_size):
    line = Line(key=part.key, label=part.label, quantity=part.quantity)
    if part.problem:
        line.status, line.message = "error", part.problem
        return line
    if not part.assigned:
        line.status = "unassigned"
        line.message = "no material, process or purchased part assigned: not costed"
        return line
    q = part.quantity
    try:
        if part.material and part.purchased:
            raise _LineError("both a material ('%s') and a purchased part ('%s') are assigned"
                             % (part.material, part.purchased))
        if not part.material and not part.purchased:
            raise _LineError("processes are assigned without a material or a purchased part")
        items = []
        if part.material:
            mat = data.materials.get(part.material)
            if mat is None:
                raise _LineError("unknown material '%s' (known: %s)"
                                 % (part.material, _known(data.materials)))
            if part.volume_mm3 is None or part.volume_mm3 <= 0:
                raise _LineError("no solid volume: the mass cannot be computed")
            line.kind = "made"
            line.material = mat.name
            mass = part.volume_mm3 * 1e-9 * mat.density_kg_m3
            gross = mass / (1.0 - mat.scrap_rate)
            unit = gross * mat.price_per_kg
            items.append(CostItem(
                category="material", name=mat.name, model="per_kg",
                driver=gross, driver_unit="kg", rate=mat.price_per_kg,
                unit_cost=unit, setup_cost=0.0, line_cost=q * unit,
                explanation="gross mass %.6g kg = net %.6g kg / (1 - scrap %.4g) x %.6g per kg"
                            % (gross, mass, mat.scrap_rate, mat.price_per_kg)))
        else:
            pp = data.purchased_parts.get(part.purchased)
            if pp is None:
                raise _LineError("unknown purchased part '%s' (known: %s)"
                                 % (part.purchased, _known(data.purchased_parts)))
            line.kind = "purchased"
            line.material = pp.reference
            mass = pp.mass_kg
            ordered = q * batch_size
            brk = pp.price_break(ordered)
            items.append(CostItem(
                category="purchase", name=pp.reference, model="price_break",
                driver=1.0, driver_unit="part", rate=brk.unit_price,
                unit_cost=brk.unit_price, setup_cost=0.0, line_cost=q * brk.unit_price,
                explanation="unit price %.6g at the break from %d, for %d ordered "
                            "(%d per assembly x batch %d)"
                            % (brk.unit_price, brk.min_quantity, ordered, q, batch_size)))
        for name in part.processes:
            proc = data.processes.get(name)
            if proc is None:
                raise _LineError("unknown process '%s' (known: %s)"
                                 % (name, _known(data.processes)))
            value, what = _driver(proc, part, mass)
            unit = proc.rate * value
            setup = proc.setup_cost / batch_size
            expl = "%.6g %s (%s) x %.6g per %s" % (value, proc.unit, what, proc.rate, proc.unit)
            if proc.setup_cost:
                expl += " + setup %.6g / batch %d" % (proc.setup_cost, batch_size)
            items.append(CostItem(
                category="process", name=proc.name, model=proc.model,
                driver=value, driver_unit=proc.unit, rate=proc.rate,
                unit_cost=unit, setup_cost=setup, line_cost=q * unit + setup,
                explanation=expl))
    except _LineError as exc:
        line.status, line.message = "error", str(exc)
        line.items = []
        line.kind = ""
        return line
    line.status = "ok"
    line.unit_mass_kg = mass
    line.items = items
    return line


def compute(parts, data, batch_size=None, source=""):
    """Cost every part and return a Report.

    parts: iterable of PartInput. data: CostData. batch_size: number of
    assemblies per run (default: data.default_batch_size).
    """
    if not isinstance(data, CostData):
        raise TypeError("data must be a CostData (see load_data / parse_data)")
    if batch_size is None:
        batch_size = data.default_batch_size
    if isinstance(batch_size, bool) or not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError("batch_size must be an integer >= 1, got %r" % (batch_size,))
    lines = []
    for part in parts:
        if part.quantity < 1:
            raise ValueError("quantity of %s must be >= 1" % part.label)
        lines.append(_cost_line(part, data, batch_size))
    return Report(currency=data.currency, batch_size=batch_size, lines=lines, source=source,
                  data_source=data.source)


__all__ = ["PROCESS_MODELS", "PartInput", "compute"]
