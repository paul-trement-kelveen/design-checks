# SPDX-License-Identifier: LGPL-2.1-or-later
"""Run the unit tests and the integration test on every FreeCAD found, one
after the other, and print a summary table.

    python tests/run_all.py [--timeout SECONDS] [--logs FOLDER] [FREECAD_BIN_DIR ...]

Any Python 3.8+ can run this script (FreeCAD's own python.exe works). The
FreeCAD folders are the ones given on the command line, else those found
under the usual install locations (Windows: "C:/Program Files/FreeCAD*";
Linux: /usr/lib/freecad*, /usr/lib/freecad-daily*, /opt/freecad*; macOS:
/Applications/FreeCAD*.app). Each FreeCAD "bin" folder must hold its
Python interpreter and freecadcmd.

For each FreeCAD:
- unit tests: "<python> -m unittest discover -s tests -t ." from the
  repository root;
- integration: "<freecadcmd> tests/freecad_integration.py", with stdin
  closed and a time limit; it passes when the output holds the line
  "INTEGRATION OK".
The FreeCADs are run one at a time. Logs are written to FOLDER (default: a
new folder in the system temporary folder); its path is printed with the
table.
Exit code 0 when every run passes.
"""

import glob
import os
import re
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = ".exe" if os.name == "nt" else ""


def _candidates():
    patterns = []
    if os.name == "nt":
        for base in filter(None, (os.environ.get("ProgramFiles"), "C:/Program Files")):
            patterns.append(os.path.join(base, "FreeCAD*", "bin"))
    elif sys.platform == "darwin":
        patterns.append("/Applications/FreeCAD*.app/Contents/Resources/bin")
    else:
        patterns += ["/usr/lib/freecad*/bin", "/opt/freecad*/bin", "/usr/local/lib/freecad*/bin"]
    found = []
    for p in patterns:
        for d in sorted(glob.glob(p)):
            d = os.path.normpath(d)
            if d not in found:
                found.append(d)
    return found


def _tool(bin_dir, names):
    for n in names:
        path = os.path.join(bin_dir, n + EXE)
        if os.path.isfile(path):
            return path
    return None


def _run(cmd, log_path, timeout):
    start = time.time()
    with open(log_path, "w", encoding="utf-8", errors="replace") as log:
        try:
            proc = subprocess.run(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log,
                                  stderr=subprocess.STDOUT, timeout=timeout)
            code = proc.returncode
        except subprocess.TimeoutExpired:
            code = "timeout"
    with open(log_path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    return code, text, time.time() - start


def _unit(python, log, timeout):
    code, text, secs = _run([python, "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                            log, timeout)
    ran = re.findall(r"^Ran (\d+) tests?", text, re.M)
    ok = code == 0 and re.search(r"^OK", text, re.M) is not None
    detail = "%s tests" % (ran[-1] if ran else "?")
    if not ok:
        m = re.findall(r"^FAILED \((.*)\)", text, re.M)
        detail += ", " + (m[-1] if m else "exit %s" % code)
    return ok, detail, secs


def _integration(freecadcmd, log, timeout):
    code, text, secs = _run([freecadcmd, os.path.join("tests", "freecad_integration.py")],
                            log, timeout)
    ok = re.search(r"^INTEGRATION OK\s*$", text, re.M) is not None and code == 0
    gaps = re.findall(r"^  (pressure deflection|pressure stress|peak stress \(root\)|"
                      r"self weight deflection|self weight stress)\s+([+-][\d.]+ %)", text, re.M)
    detail = ", ".join(g[1] for g in gaps) if gaps else ""
    if not ok:
        detail = ("exit %s; " % code) + detail
    return ok, detail, secs


def main(argv):
    timeout = 400
    dirs = []
    logs = None
    args = list(argv)
    while args:
        a = args.pop(0)
        if a == "--timeout" and args:
            timeout = float(args.pop(0))
        elif a == "--logs" and args:
            logs = os.path.abspath(args.pop(0))
            os.makedirs(logs, exist_ok=True)
        else:
            dirs.append(os.path.normpath(a))
    dirs = dirs or _candidates()
    rows = []
    logs = logs or tempfile.mkdtemp(prefix="design_checks_tests_")
    for d in dirs:
        python = _tool(d, ["python", "python3", "FreeCADPython"])
        freecadcmd = _tool(d, ["freecadcmd", "FreeCADCmd"])
        name = os.path.basename(os.path.dirname(d)) or d
        tag = re.sub(r"[^A-Za-z0-9.]+", "_", name)
        if python is None or freecadcmd is None:
            rows.append((name, "missing", "no python or freecadcmd in %s" % d, "-", ""))
            continue
        print("%s: unit tests..." % name, flush=True)
        u_ok, u_detail, u_s = _unit(python, os.path.join(logs, tag + "_unit.log"), timeout)
        print("%s: integration..." % name, flush=True)
        i_ok, i_detail, i_s = _integration(freecadcmd,
                                           os.path.join(logs, tag + "_integration.log"),
                                           timeout)
        rows.append((name, "PASS" if u_ok else "FAIL", "%s (%.0f s)" % (u_detail, u_s),
                     "PASS" if i_ok else "FAIL", "%s (%.0f s)" % (i_detail, i_s)))
    if not rows:
        print("No FreeCAD found: give the path of a FreeCAD bin folder.")
        return 2
    head = ("FreeCAD", "Unit", "Unit detail", "Integration",
            "Integration detail (gaps: deflection, stress, peak, self weight)")
    widths = [max(len(str(r[i])) for r in rows + [head]) for i in range(5)]
    print("")
    for k, r in enumerate([head] + rows):
        print("  ".join(str(r[i]).ljust(widths[i]) for i in range(5)).rstrip())
        if k == 0:
            print("  ".join("-" * w for w in widths))
    print("")
    print("Logs: %s" % logs)
    ok = all(r[1] == "PASS" and r[3] == "PASS" for r in rows)
    print("ALL PASS" if ok else "SOME RUNS FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
