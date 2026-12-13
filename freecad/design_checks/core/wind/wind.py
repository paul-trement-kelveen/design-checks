# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Peak velocity pressure after EN 1991-1-4:2005 (Eurocode 1, wind actions),
section 4, and the net pressure on a surface.

The terrain categories and the default values are read from a wind data
file (data/wind_terrain.json by default, each value with its source); the
shipped values are those recommended by the standard. National
annexes may change them (and some, like the UK annex, replace the terrain
categories altogether): override them with the values of the annex that
applies to your site (data/wind_terrain_fr.example.json: an example for
the French annex, with a turbulence factor kI per terrain category). The
net pressure coefficient cp,net depends on the shape of the structure and
of the element (EN 1991-1-4 section 7): this module never guesses it, the
user gives it.

Units: m, m/s, kg/m3, Pa.
"""

import math
from dataclasses import dataclass, field
from typing import List

from .. import datafiles

DEFAULT_FILE = datafiles.default_path("wind_terrain.json")
FORMAT = "design-checks/wind-terrain"

SOURCE = "EN 1991-1-4:2005 4.2 to 4.5"


class WindFileError(datafiles.DataFileError):
    what = "wind terrain data"


@dataclass
class WindParameters:
    """Terrain categories and recommended values of one wind data file.

    terrain_categories: category -> (z0 roughness length in m, zmin
    minimum height in m), in the order of the file (Table 4.1).
    z0_ii: roughness length of terrain category II, expression (4.5).
    z_max: maximum height of the roughness factor expression, 4.3.2(1).
    rho_air, k_i, c_dir, c_season, c_o: recommended values, each may be
    changed by a national annex.
    terrain_k_i: category -> turbulence factor kI of that category, for the
    categories of the file that give one (optional "k_i" of a category, as
    in national annexes where kI depends on z0); it replaces k_i for them.
    descriptions: category -> description; sources: value path -> source.
    """

    terrain_categories: dict
    z0_ii: float
    z_max: float
    rho_air: float
    k_i: float
    c_dir: float
    c_season: float
    c_o: float
    descriptions: dict = field(default_factory=dict)
    sources: dict = field(default_factory=dict)
    source: str = ""
    terrain_k_i: dict = field(default_factory=dict)

    def category_k_i(self, category):
        """kI of a terrain category: its own "k_i" in the file, else k_i."""
        return self.terrain_k_i.get(_category_key(category, self), self.k_i)


_PARAMETERS = (("z0_II_m", "z0_ii"), ("z_max_m", "z_max"), ("rho_air_kg_m3", "rho_air"),
               ("k_i", "k_i"), ("c_dir", "c_dir"), ("c_season", "c_season"), ("c_o", "c_o"))


def parse_wind_parameters(raw, source=""):
    """Validate a decoded wind terrain file and return WindParameters."""
    errors = []
    if not datafiles.header(raw, FORMAT, errors, required=["terrain_categories", "parameters"]):
        raise WindFileError(errors, source)
    categories, descriptions, sources, terrain_k_i = {}, {}, {}, {}
    for i, entry in enumerate(datafiles.entries(raw, "terrain_categories", errors)):
        path = "terrain_categories[%d]" % i
        if not datafiles.keys(entry, path, ["name", "z0_m", "zmin_m"], ["description", "k_i"],
                             errors):
            continue
        n = len(errors)
        name = datafiles.text(entry, "name", path, errors, required=True)
        description = datafiles.text(entry, "description", path, errors)
        z0, s0 = datafiles.sourced(entry, "z0_m", path, errors, datafiles.positive)
        zmin, s1 = datafiles.sourced(entry, "zmin_m", path, errors, datafiles.positive)
        k_i, s2 = datafiles.sourced(entry, "k_i", path, errors, datafiles.positive,
                                    required=False)
        if name is not None and name.strip().upper() in (k.upper() for k in categories):
            errors.append("%s.name: duplicate '%s'" % (path, name))
        if (len(errors) == n and z0 is not None and zmin is not None
                and not float(zmin) > float(z0)):
            # ln(z / z0) must stay positive down to zmin: (4.4) and (4.7)
            errors.append("%s.zmin_m: must be greater than z0_m (%g), got %g"
                          % (path, float(z0), float(zmin)))
        if len(errors) > n:
            continue
        key = name.strip()   # kept as written ("IIIa"); looked up case-insensitively
        categories[key] = (float(z0), float(zmin))
        descriptions[key] = description or ""
        sources[key + ".z0_m"], sources[key + ".zmin_m"] = s0, s1
        if k_i is not None:
            terrain_k_i[key] = float(k_i)
            sources[key + ".k_i"] = s2
    if not categories and not errors:
        errors.append("terrain_categories: at least one category is needed")
    params = raw.get("parameters")
    values = {}
    if datafiles.keys(params, "parameters", [k for k, _ in _PARAMETERS], [], errors):
        for key, attr in _PARAMETERS:
            v, s = datafiles.sourced(params, key, "parameters", errors, datafiles.positive)
            values[attr] = float(v) if v is not None else None
            sources[key] = s
    if errors:
        raise WindFileError(errors, source)
    return WindParameters(terrain_categories=categories, descriptions=descriptions,
                          sources=sources, source=source, terrain_k_i=terrain_k_i,
                          **values)


def load_wind_parameters(path=None):
    """Read a wind terrain data file; None: the file shipped with the extension."""
    path = path or DEFAULT_FILE
    return parse_wind_parameters(datafiles.read_json(path, WindFileError), str(path))


DEFAULT = load_wind_parameters()

# Values of the shipped file (EN 1991-1-4:2005, recommended values).
# Table 4.1 "Terrain categories and terrain parameters":
# category -> (z0 roughness length in m, zmin minimum height in m).
TERRAIN_CATEGORIES = DEFAULT.terrain_categories
Z0_II = DEFAULT.z0_ii        # expression (4.5)
Z_MAX = DEFAULT.z_max        # 4.3.2(1), with (4.4)
RHO_AIR = DEFAULT.rho_air    # air density, kg/m3: note to 4.5(1)
K_I = DEFAULT.k_i            # turbulence factor: note to 4.4(1)
C_DIR = DEFAULT.c_dir        # directional factor: notes to 4.2(2)P
C_SEASON = DEFAULT.c_season  # season factor: notes to 4.2(2)P
C_O = DEFAULT.c_o            # orography factor, 4.3.3: 1.0 unless Annex A.3 applies


def _category_key(category, parameters):
    """Key of a terrain category in parameters.terrain_categories."""
    table = parameters.terrain_categories
    if isinstance(category, int) and not isinstance(category, bool):
        names = list(table)
        if 0 <= category < len(names):
            category = names[category]
    asked = str(category).strip().upper()
    key = next((k for k in table if k.upper() == asked), None)
    if key is None:
        raise ValueError("unknown terrain category %r: expected one of %s"
                         % (category, ", ".join(table)))
    return key


def terrain_parameters(category, parameters=None):
    """Return (z0, zmin) in m for a terrain category given as "0", "I",
    "II", "III", "IV" (case-insensitive; its index in the file, 0 to 4, as
    int also accepted). parameters: WindParameters (None: the shipped file).
    Raises ValueError for an unknown category."""
    prm = parameters or DEFAULT
    return prm.terrain_categories[_category_key(category, prm)]


@dataclass
class WindPressure:
    """Intermediate and final values of the peak velocity pressure."""

    terrain: str
    z: float            # height asked for, m
    z_used: float       # height used in cr and Iv (max(z, zmin)), m
    z0: float
    zmin: float
    vb0: float
    vb: float           # basic wind velocity, m/s
    kr: float           # terrain factor
    cr: float           # roughness factor
    co: float           # orography factor
    vm: float           # mean wind velocity, m/s
    iv: float           # turbulence intensity
    rho: float
    qp: float           # peak velocity pressure, Pa
    cp_net: float = None
    net_pressure: float = None   # qp * cp_net, Pa (None without cp_net)
    notes: List[str] = field(default_factory=list)
    k_i: float = None   # turbulence factor used in Iv

    def to_text(self):
        lines = [
            "Peak velocity pressure (%s)" % SOURCE,
            "  terrain category %s: z0 = %g m, zmin = %g m" % (self.terrain, self.z0, self.zmin),
            "  z = %g m (used: %g m)" % (self.z, self.z_used),
            "  vb = cdir.cseason.vb0 = %.3f m/s (vb0 = %g m/s)   (4.1)" % (self.vb, self.vb0),
            "  kr = %.4f   (4.5)" % self.kr,
            "  cr(z) = %.4f   (4.4)" % self.cr,
            "  vm(z) = cr.co.vb = %.3f m/s (co = %g)   (4.3)" % (self.vm, self.co),
            "  Iv(z) = %.4f (kI = %s)   (4.7)" % (self.iv, "%g" % self.k_i
                                                  if self.k_i is not None else "?"),
            "  qp(z) = [1 + 7 Iv] 0.5 rho vm^2 = %.1f Pa (rho = %g kg/m3)   (4.8)"
            % (self.qp, self.rho),
        ]
        if self.net_pressure is not None:
            lines.append("  net pressure = qp.cp,net = %.1f Pa (cp,net = %g, given by the user)"
                         % (self.net_pressure, self.cp_net))
        for n in self.notes:
            lines.append("  note: " + n)
        return "\n".join(lines)


def _positive(name, value):
    if value is None or not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ValueError("%s must be a number, got %r" % (name, value))
    if not math.isfinite(value) or value <= 0.0:
        raise ValueError("%s must be > 0, got %r" % (name, value))
    return float(value)


def peak_velocity_pressure(z, vb0, terrain="II", cdir=None, cseason=None, co=None,
                           k_i=None, rho=None, cp_net=None, strict=False, parameters=None):
    """Peak velocity pressure qp(z) in Pa after EN 1991-1-4 section 4.

    z: height above ground, m (0 < z <= 200 m).
    vb0: fundamental value of the basic wind velocity, m/s (national
    annex wind map).
    terrain: terrain category "0", "I", "II", "III" or "IV" (Table 4.1).
    cdir, cseason, co, k_i, rho: None takes the value of `parameters`
    (the recommended values of the standard in the shipped file); for k_i,
    the "k_i" of the terrain category when the file gives one, else its
    parameters.k_i.
    cp_net: net pressure coefficient; when given, net_pressure = qp.cp_net.
    strict: if True, a height below zmin raises ValueError; otherwise the
    standard rule applies: cr and Iv are taken at zmin (4.4), (4.7).
    parameters: WindParameters of a wind data file (None: the shipped file).
    """
    prm = parameters or DEFAULT
    cdir = prm.c_dir if cdir is None else cdir
    cseason = prm.c_season if cseason is None else cseason
    co = prm.c_o if co is None else co
    k_i_from_category = k_i is None and _category_key(terrain, prm) in prm.terrain_k_i
    if k_i is None:
        k_i = prm.category_k_i(terrain)
    rho = prm.rho_air if rho is None else rho
    z_max, z0_ii = prm.z_max, prm.z0_ii
    z = _positive("z", z)
    vb0 = _positive("vb0", vb0)
    cdir = _positive("cdir", cdir)
    cseason = _positive("cseason", cseason)
    co = _positive("co", co)
    k_i = _positive("kI", k_i)
    rho = _positive("rho", rho)
    z0, zmin = terrain_parameters(terrain, prm)
    notes = []
    if k_i_from_category:
        notes.append("kI = %g of terrain category %s, from the wind data file"
                     % (k_i, _category_key(terrain, prm)))
    if z > z_max:
        raise ValueError("z = %g m is above zmax = %g m, where the roughness factor "
                         "of EN 1991-1-4 (4.4) does not apply" % (z, z_max))
    z_used = z
    if z < zmin:
        if strict:
            raise ValueError("z = %g m is below zmin = %g m of terrain category %s"
                             % (z, zmin, terrain))
        z_used = zmin
        notes.append("z below zmin: cr and Iv taken at zmin = %g m, (4.4) and (4.7)" % zmin)

    vb = cdir * cseason * vb0                       # (4.1)
    kr = 0.19 * (z0 / z0_ii) ** 0.07                # (4.5)
    ln_z = math.log(z_used / z0)
    cr = kr * ln_z                                  # (4.4), zmin <= z <= zmax
    vm = cr * co * vb                               # (4.3)
    iv = k_i / (co * ln_z)                          # (4.7), zmin <= z <= zmax
    qp = (1.0 + 7.0 * iv) * 0.5 * rho * vm ** 2     # (4.8)

    result = WindPressure(terrain=_category_key(terrain, prm), z=z, z_used=z_used, z0=z0,
                          zmin=zmin, vb0=vb0, vb=vb, kr=kr, cr=cr, co=co, vm=vm, iv=iv,
                          rho=rho, qp=qp, notes=notes, k_i=k_i)
    if cp_net is not None:
        result.cp_net = float(cp_net)
        result.net_pressure = net_pressure(qp, cp_net)
    return result


def net_pressure(qp, cp_net):
    """Net pressure on an element, Pa: qp . cp,net (sign of cp,net kept:
    positive towards the loaded face, negative for suction)."""
    if cp_net is None or isinstance(cp_net, bool) or not isinstance(cp_net, (int, float)):
        raise ValueError("cp_net must be a number, got %r" % (cp_net,))
    if not math.isfinite(cp_net):
        raise ValueError("cp_net must be finite")
    return float(qp) * float(cp_net)
