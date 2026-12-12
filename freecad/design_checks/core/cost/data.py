# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""The user's cost data: materials, processes, purchased parts.

The data lives in a JSON file (schema in README.md). `parse_data` checks a
decoded JSON object and returns a CostData; every problem found is
collected and reported together in one DataError, each message starting
with the path of the faulty value (for example
``processes[2].setup_cost``).

Pure Python, standard library only.
"""

import math
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

from ..datafiles import DataFileError, default_path, keys, loads_json, read_json, show

FORMAT_VERSION = 1

# Example file shipped with the extension: placeholder prices, not real ones.
EXAMPLE_FILE = default_path("cost.example.json")

# Cost models of a process: model -> (unit of the driver, what the driver is).
PROCESS_MODELS = {
    "per_kg": ("kg", "net mass of the part"),
    "per_metre": ("m", "extruded length"),
    "per_cut_metre": ("m", "cut length"),
    "per_part": ("part", "one per part"),
    "per_hour": ("h", "time per part"),
}


class DataError(DataFileError):
    """Invalid cost data. `errors` lists every problem found."""

    what = "cost data"


@dataclass(frozen=True)
class Material:
    name: str
    density_kg_m3: float
    price_per_kg: float
    scrap_rate: float  # fraction of the purchased material lost, 0 <= s < 1
    note: str = ""


@dataclass(frozen=True)
class Process:
    name: str
    model: str          # one of PROCESS_MODELS
    rate: float         # cost per unit of the driver (per kg, per m, per part, per hour)
    setup_cost: float = 0.0
    hours: Optional[float] = None  # per_hour only: default time per part
    note: str = ""

    @property
    def unit(self):
        return PROCESS_MODELS[self.model][0]


@dataclass(frozen=True)
class PriceBreak:
    min_quantity: int
    unit_price: float


@dataclass(frozen=True)
class PurchasedPart:
    reference: str
    mass_kg: float
    price_breaks: Tuple[PriceBreak, ...]
    description: str = ""
    note: str = ""

    def price_break(self, quantity):
        """The break that applies to an order of `quantity` units: the one
        with the largest min_quantity <= quantity."""
        if quantity < 1:
            raise ValueError("quantity must be at least 1")
        best = self.price_breaks[0]
        for b in self.price_breaks:
            if b.min_quantity <= quantity:
                best = b
        return best

    def unit_price(self, quantity):
        return self.price_break(quantity).unit_price


@dataclass
class CostData:
    currency: str
    default_batch_size: int
    materials: Dict[str, Material] = field(default_factory=dict)
    processes: Dict[str, Process] = field(default_factory=dict)
    purchased_parts: Dict[str, PurchasedPart] = field(default_factory=dict)
    note: str = ""
    source: str = ""  # file path, when loaded from a file


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

_show = show
_keys = keys


def _number(obj, key, path, errors, minimum=None, min_open=False, maximum=None,
            max_open=False, default=None):
    if key not in obj:
        return default
    value = obj[key]
    where = "%s.%s" % (path, key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        errors.append("%s: expected a number, got %s" % (where, _show(value)))
        return None
    if minimum is not None and (value < minimum or (min_open and value == minimum)):
        errors.append("%s: must be %s %g, got %g"
                      % (where, ">" if min_open else ">=", minimum, value))
        return None
    if maximum is not None and (value > maximum or (max_open and value == maximum)):
        errors.append("%s: must be %s %g, got %g"
                      % (where, "<" if max_open else "<=", maximum, value))
        return None
    return float(value)


def _integer(obj, key, path, errors, minimum=1):
    if key not in obj:
        return None
    value = obj[key]
    where = "%s.%s" % (path, key)
    if isinstance(value, bool) or not isinstance(value, int):
        errors.append("%s: expected an integer, got %s" % (where, _show(value)))
        return None
    if value < minimum:
        errors.append("%s: must be >= %d, got %d" % (where, minimum, value))
        return None
    return value


def _text(obj, key, path, errors, required=False):
    if key not in obj:
        return None if required else ""
    value = obj[key]
    where = "%s.%s" % (path, key)
    if not isinstance(value, str):
        errors.append("%s: expected a string, got %s" % (where, _show(value)))
        return None
    if required and not value.strip():
        errors.append("%s: must not be empty" % where)
        return None
    return value


def _entries(data, key, errors):
    value = data.get(key, [])
    if not isinstance(value, list):
        errors.append("%s: expected a list, got %s" % (key, _show(value)))
        return []
    return value


def _unique(table, name, path, key, errors):
    if name is None:
        return False
    if name in table:
        errors.append("%s.%s: duplicate '%s'" % (path, key, name))
        return False
    return True


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def _material(entry, path, errors):
    if not _keys(entry, path, ["name", "density_kg_m3", "price_per_kg", "scrap_rate"],
                 ["note"], errors):
        return None
    n = len(errors)
    name = _text(entry, "name", path, errors, required=True)
    density = _number(entry, "density_kg_m3", path, errors, minimum=0.0, min_open=True)
    price = _number(entry, "price_per_kg", path, errors, minimum=0.0)
    scrap = _number(entry, "scrap_rate", path, errors, minimum=0.0, maximum=1.0, max_open=True)
    note = _text(entry, "note", path, errors)
    if len(errors) > n:
        return None
    return Material(name, density, price, scrap, note)


def _process(entry, path, errors):
    if not _keys(entry, path, ["name", "model", "rate"],
                 ["setup_cost", "hours", "note"], errors):
        return None
    n = len(errors)
    name = _text(entry, "name", path, errors, required=True)
    model = _text(entry, "model", path, errors, required=True)
    if model is not None and model not in PROCESS_MODELS:
        errors.append("%s.model: unknown model '%s' (allowed: %s)"
                      % (path, model, ", ".join(PROCESS_MODELS)))
    rate = _number(entry, "rate", path, errors, minimum=0.0)
    setup = _number(entry, "setup_cost", path, errors, minimum=0.0, default=0.0)
    hours = _number(entry, "hours", path, errors, minimum=0.0, min_open=True)
    if model == "per_hour" and "hours" not in entry:
        errors.append("%s: model 'per_hour' needs 'hours' (time per part)" % path)
    if model in PROCESS_MODELS and model != "per_hour" and "hours" in entry:
        errors.append("%s.hours: only allowed with model 'per_hour'" % path)
    note = _text(entry, "note", path, errors)
    if len(errors) > n:
        return None
    return Process(name, model, rate, setup, hours, note)


def _purchased(entry, path, errors):
    if not _keys(entry, path, ["reference", "mass_kg", "price_breaks"],
                 ["description", "note"], errors):
        return None
    n = len(errors)
    ref = _text(entry, "reference", path, errors, required=True)
    mass = _number(entry, "mass_kg", path, errors, minimum=0.0)
    description = _text(entry, "description", path, errors)
    note = _text(entry, "note", path, errors)
    breaks = []
    raw = entry.get("price_breaks")
    if "price_breaks" in entry:
        if not isinstance(raw, list) or not raw:
            errors.append("%s.price_breaks: expected a non-empty list, got %s"
                          % (path, _show(raw)))
        else:
            for i, b in enumerate(raw):
                bpath = "%s.price_breaks[%d]" % (path, i)
                if not _keys(b, bpath, ["min_quantity", "unit_price"], [], errors):
                    continue
                q = _integer(b, "min_quantity", bpath, errors, minimum=1)
                p = _number(b, "unit_price", bpath, errors, minimum=0.0)
                if q is not None and p is not None:
                    breaks.append(PriceBreak(q, p))
            if len(errors) == n:
                qs = [b.min_quantity for b in breaks]
                if qs[0] != 1:
                    errors.append("%s.price_breaks[0].min_quantity: the first break must "
                                  "start at 1, got %d" % (path, qs[0]))
                if any(b <= a for a, b in zip(qs, qs[1:])):
                    errors.append("%s.price_breaks: min_quantity must be strictly "
                                  "increasing, got %s" % (path, qs))
    if len(errors) > n:
        return None
    return PurchasedPart(ref, mass, tuple(breaks), description, note)


def parse_data(raw, source=""):
    """Validate a decoded JSON object and return a CostData.
    Raises DataError listing every problem found."""
    errors = []
    if not _keys(raw, "(top level)", ["format_version", "currency", "default_batch_size"],
                 ["note", "materials", "processes", "purchased_parts"], errors):
        raise DataError(errors, source)
    version = raw.get("format_version")
    if "format_version" in raw and version != FORMAT_VERSION:
        errors.append("format_version: expected %d, got %s" % (FORMAT_VERSION, _show(version)))
    currency = _text(raw, "currency", "(top level)", errors, required=True)
    batch = _integer(raw, "default_batch_size", "(top level)", errors, minimum=1)
    note = _text(raw, "note", "(top level)", errors)

    data = CostData(currency or "", batch or 1, note=note or "", source=source)
    for i, entry in enumerate(_entries(raw, "materials", errors)):
        m = _material(entry, "materials[%d]" % i, errors)
        if m and _unique(data.materials, m.name, "materials[%d]" % i, "name", errors):
            data.materials[m.name] = m
    for i, entry in enumerate(_entries(raw, "processes", errors)):
        p = _process(entry, "processes[%d]" % i, errors)
        if p and _unique(data.processes, p.name, "processes[%d]" % i, "name", errors):
            data.processes[p.name] = p
    for i, entry in enumerate(_entries(raw, "purchased_parts", errors)):
        pp = _purchased(entry, "purchased_parts[%d]" % i, errors)
        if pp and _unique(data.purchased_parts, pp.reference, "purchased_parts[%d]" % i,
                          "reference", errors):
            data.purchased_parts[pp.reference] = pp
    if errors:
        raise DataError(errors, source)
    return data


def loads_data(text, source=""):
    """Parse cost data from a JSON string."""
    return parse_data(loads_json(text, source, DataError), source)


def load_data(path=None):
    """Read and validate a cost data file (JSON, UTF-8). None: the example
    file shipped with the extension (placeholder prices)."""
    if path is None:
        path = EXAMPLE_FILE
    return parse_data(read_json(path, DataError), str(path))


def as_data(data):
    """Accept a CostData, a decoded JSON dict or a file path."""
    if isinstance(data, CostData):
        return data
    if isinstance(data, dict):
        return parse_data(data)
    if isinstance(data, (str, bytes)) or hasattr(data, "__fspath__"):
        return load_data(data)
    raise TypeError("data must be a CostData, a dict or a file path, got %r" % type(data))
