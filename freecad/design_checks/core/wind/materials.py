# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Linear elastic materials with a yield (0.2 % proof) strength.

The predefined materials are read from a materials data file (by default
data/materials.json, shipped with the extension). They carry the
characteristic values of the design standards cited in the file, each
value with its source. They are minimum values for the product form and
thickness range named; check that your part is in that range, or use a
custom Material.

The thermal expansion coefficient and the thermal conductivity are
optional in a file (the thermal tool needs them, the wind and torsion
tools do not).
"""

import math
from dataclasses import dataclass
from typing import Optional

from .. import datafiles

DEFAULT_FILE = datafiles.default_path("materials.json")
FORMAT = "design-checks/materials"


@dataclass(frozen=True)
class Material:
    name: str
    youngs_modulus_mpa: float
    poisson_ratio: float
    density_kg_m3: float
    yield_strength_mpa: float
    source: str = "user"
    # Thermal values, optional (needed by the thermal tool only):
    # linear expansion coefficient alpha in 1/K, conductivity lambda in W/(m K).
    thermal_expansion_per_k: Optional[float] = None
    thermal_conductivity_w_mk: Optional[float] = None

    def __post_init__(self):
        for attr in ("youngs_modulus_mpa", "density_kg_m3", "yield_strength_mpa"):
            v = getattr(self, attr)
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
                    or v <= 0:
                raise ValueError("%s must be a number > 0, got %r" % (attr, v))
        nu = self.poisson_ratio
        if isinstance(nu, bool) or not isinstance(nu, (int, float)) or not 0.0 <= nu < 0.5:
            raise ValueError("poisson_ratio must be in [0, 0.5), got %r" % (nu,))
        for attr in ("thermal_expansion_per_k", "thermal_conductivity_w_mk"):
            v = getattr(self, attr)
            if v is None:
                continue
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
                    or v <= 0:
                raise ValueError("%s must be a number > 0 or None, got %r" % (attr, v))

    @property
    def shear_modulus_mpa(self):
        """G = E / (2 (1 + nu)), isotropic material."""
        return self.youngs_modulus_mpa / (2.0 * (1.0 + self.poisson_ratio))

    def has_thermal(self):
        return self.thermal_expansion_per_k is not None and \
            self.thermal_conductivity_w_mk is not None


class MaterialsFileError(datafiles.DataFileError):
    what = "materials data"


class MaterialSet:
    """Materials of one data file: `materials` (name -> Material, in the
    order of the file), `aliases` (short name -> full name), `value_sources`
    (name -> {property: source}) and the file path in `source`."""

    def __init__(self, materials, aliases, value_sources=None, source=""):
        self.materials = materials
        self.aliases = aliases
        self.value_sources = value_sources or {}
        self.source = source

    def get(self, name_or_material):
        """Material from a Material, a full name or an alias (case-insensitive).
        Raises ValueError otherwise."""
        if isinstance(name_or_material, Material):
            return name_or_material
        key = str(name_or_material).strip()
        if key in self.materials:
            return self.materials[key]
        for alias, full in self.aliases.items():
            if alias.lower() == key.lower():
                return self.materials[full]
        for full in self.materials:
            if full.lower() == key.lower():
                return self.materials[full]
        raise ValueError("unknown material %r: use one of %s, or a Material(...)"
                         % (name_or_material, ", ".join(sorted(self.aliases))))


_PROPERTIES = ("youngs_modulus_mpa", "poisson_ratio", "density_kg_m3", "yield_strength_mpa")
# Optional: a material without them works with the wind and torsion tools.
_THERMAL = ("thermal_expansion_per_k", "thermal_conductivity_w_mk")


def _poisson(value):
    if not datafiles.is_number(value):
        return "expected a number"
    return "" if 0.0 <= value < 0.5 else "must be in [0, 0.5)"


def parse_materials(raw, source=""):
    """Validate a decoded materials file and return a MaterialSet."""
    errors = []
    if not datafiles.header(raw, FORMAT, errors, required=["materials"]):
        raise MaterialsFileError(errors, source)
    materials, aliases, value_sources = {}, {}, {}
    taken = {}  # lower-case name or alias -> what it already is
    for i, entry in enumerate(datafiles.entries(raw, "materials", errors)):
        path = "materials[%d]" % i
        if not datafiles.keys(entry, path, ["name", "source"] + list(_PROPERTIES),
                              ["aliases", "note"] + list(_THERMAL), errors):
            continue
        n = len(errors)
        name = datafiles.text(entry, "name", path, errors, required=True)
        summary = datafiles.text(entry, "source", path, errors, required=True)
        values, sources = {}, {}
        for prop in _PROPERTIES:
            check = _poisson if prop == "poisson_ratio" else datafiles.positive
            v, s = datafiles.sourced(entry, prop, path, errors, check)
            values[prop], sources[prop] = (float(v) if v is not None else None), s
        for prop in _THERMAL:
            v, s = datafiles.sourced(entry, prop, path, errors, datafiles.positive,
                                     required=False)
            values[prop] = float(v) if v is not None else None
            if s is not None:
                sources[prop] = s
        names = entry.get("aliases", [])
        if not isinstance(names, list) or not all(isinstance(a, str) and a.strip()
                                                  for a in names):
            errors.append("%s.aliases: expected a list of non-empty strings, got %s"
                          % (path, datafiles.show(names)))
            names = []
        # Names and aliases are matched without case: each must name one
        # material only.
        if name is not None:
            other = taken.get(name.strip().lower())
            if other is not None:
                errors.append("%s.name: duplicate '%s' (already the %s)" % (path, name, other))
        seen = set()
        for a in names:
            key = a.strip().lower()
            other = taken.get(key)
            if key in seen:
                errors.append("%s.aliases: duplicate alias '%s'" % (path, a))
            elif other is not None:
                errors.append("%s.aliases: duplicate alias '%s' (already the %s)"
                              % (path, a, other))
            seen.add(key)
        if len(errors) > n:
            continue
        materials[name] = Material(name, values["youngs_modulus_mpa"], values["poisson_ratio"],
                                   values["density_kg_m3"], values["yield_strength_mpa"],
                                   summary, values["thermal_expansion_per_k"],
                                   values["thermal_conductivity_w_mk"])
        value_sources[name] = sources
        taken[name.strip().lower()] = "name of %s" % name
        for a in names:
            aliases[a] = name
            taken.setdefault(a.strip().lower(), "alias of %s" % name)
    if errors:
        raise MaterialsFileError(errors, source)
    return MaterialSet(materials, aliases, value_sources, source)


def load_materials(path=None):
    """Read a materials data file; None: the file shipped with the extension."""
    path = path or DEFAULT_FILE
    return parse_materials(datafiles.read_json(path, MaterialsFileError), str(path))


DEFAULT = load_materials()

# The shipped materials (name -> Material) and their short aliases.
MATERIALS = DEFAULT.materials
ALIASES = DEFAULT.aliases


def material(name_or_material, materials=None):
    """Return a Material from a Material, a full name or an alias
    (case-insensitive), looked up in `materials` (a MaterialSet; None: the
    shipped materials). Raises ValueError otherwise."""
    return (materials or DEFAULT).get(name_or_material)
