# SPDX-License-Identifier: LGPL-2.1-or-later
# Copyright (C) 2026 Paul Trément
"""Reading the data files (JSON) of the tools.

The files shipped with the extension are in the `data` folder of the
package (DATA_DIR). The user may point a tool at a file of their own with
the same layout (see README.md, "Data files").

Common rules of the reference data files (extrusion limits, materials,
wind terrain):

- UTF-8 JSON; a key repeated in one object is an error;
- a top-level "format" naming the kind of file and "format_version";
- every value is written {"value": ..., "source": "..."}: the source is
  required and must not be empty.

Every problem found is collected and reported together in one
DataFileError, each message starting with the path of the faulty value.

Pure Python, standard library only.
"""

import json
import math
import os

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def default_path(filename):
    """Path of a data file shipped with the extension."""
    return os.path.join(DATA_DIR, filename)


class DataFileError(ValueError):
    """Invalid data file. `errors` lists every problem found."""

    what = "data"

    def __init__(self, errors, source=""):
        self.errors = list(errors)
        self.source = source
        head = "invalid %s" % self.what + (" in %s" % source if source else "")
        super().__init__(head + ":\n" + "\n".join("  - " + e for e in self.errors))


def show(value):
    """Short text of a JSON value for an error message."""
    text = json.dumps(value) if not isinstance(value, float) else repr(value)
    return text if len(text) <= 40 else text[:37] + "..."


def _no_duplicate_keys(error):
    def hook(pairs):
        seen = {}
        for k, v in pairs:
            if k in seen:
                raise error(["duplicate key '%s' in the same JSON object" % k])
            seen[k] = v
        return seen
    return hook


def loads_json(text, source="", error=DataFileError):
    """Decode JSON text; syntax errors and repeated keys raise `error`."""
    try:
        return json.loads(text, object_pairs_hook=_no_duplicate_keys(error))
    except DataFileError as exc:
        raise error(exc.errors, source)
    except json.JSONDecodeError as exc:
        raise error(["JSON syntax error at line %d, column %d: %s"
                     % (exc.lineno, exc.colno, exc.msg)], source)


def read_json(path, error=DataFileError):
    """Read and decode a JSON file (UTF-8)."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as exc:
        raise error(["cannot read the file: %s" % exc], str(path))
    return loads_json(text, str(path), error)


def keys(obj, path, required, optional, errors):
    """Check that obj is an object with the required keys and no unknown
    key. Returns False if obj is not an object."""
    if not isinstance(obj, dict):
        errors.append("%s: expected an object, got %s" % (path, show(obj)))
        return False
    for k in required:
        if k not in obj:
            errors.append("%s: missing key '%s'" % (path, k))
    allowed = set(required) | set(optional)
    for k in obj:
        if k not in allowed:
            errors.append("%s: unknown key '%s' (allowed: %s)"
                          % (path, k, ", ".join(sorted(allowed))))
    return True


def header(raw, kind, errors, optional=("note",), required=()):
    """Check the top level of a reference data file: an object with
    "format" == kind, "format_version" == 1 and the given keys."""
    if not keys(raw, "(top level)", ["format", "format_version"] + list(required),
                list(optional), errors):
        return False
    if "format" in raw and raw["format"] != kind:
        errors.append("format: expected %s, got %s" % (show(kind), show(raw["format"])))
    if "format_version" in raw and raw["format_version"] != 1:
        errors.append("format_version: expected 1, got %s" % show(raw["format_version"]))
    if "note" in raw and not isinstance(raw["note"], str):
        errors.append("note: expected a string, got %s" % show(raw["note"]))
    return True


def is_number(value):
    return not isinstance(value, bool) and isinstance(value, (int, float)) \
        and math.isfinite(value)


def sourced(obj, key, path, errors, check=None, required=True):
    """Value of obj[key] written {"value": ..., "source": "..."}.

    check: optional callable(value) returning an error text or "" (the
    value is then valid). Returns (value, source), or (None, None) when the
    key is missing (an error if required) or invalid."""
    where = "%s.%s" % (path, key) if path else key
    if key not in obj:
        if required:
            errors.append("%s: missing key '%s'" % (path or "(top level)", key))
        return None, None
    entry = obj[key]
    if not keys(entry, where, ["value", "source"], [], errors):
        return None, None
    if "value" not in entry or "source" not in entry:
        return None, None
    source = entry["source"]
    if not isinstance(source, str) or not source.strip():
        errors.append("%s.source: expected a non-empty string, got %s" % (where, show(source)))
        return None, None
    value = entry["value"]
    if check is not None:
        problem = check(value)
        if problem:
            errors.append("%s.value: %s, got %s" % (where, problem, show(value)))
            return None, None
    return value, source


def positive(value):
    """check= for sourced(): a finite number > 0."""
    if not is_number(value):
        return "expected a number"
    return "" if value > 0 else "must be > 0"


def number(value):
    """check= for sourced(): a finite number."""
    return "" if is_number(value) else "expected a number"


def text(obj, key, path, errors, required=False):
    """A plain string value (names, descriptions, notes)."""
    if key not in obj:
        if required:
            errors.append("%s: missing key '%s'" % (path, key))
        return None if required else ""
    value = obj[key]
    if not isinstance(value, str) or (required and not value.strip()):
        errors.append("%s.%s: expected a non-empty string, got %s" % (path, key, show(value)))
        return None
    return value


def entries(raw, key, errors):
    """A list at the top level (empty when missing)."""
    value = raw.get(key, [])
    if not isinstance(value, list):
        errors.append("%s: expected a list, got %s" % (key, show(value)))
        return []
    return value
