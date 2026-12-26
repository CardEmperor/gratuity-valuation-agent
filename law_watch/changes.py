"""Puts proposed figures into the settings, and works out what they would do to the results, on a copy."""
import csv
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ruamel.yaml import YAML

BASE = Path(__file__).resolve().parents[1]
ALLOWED = {"config/assumptions.yaml", "us_pension/config/plan.yaml", "us_pension/data/reference/hqm_spot_rates.csv"}
FIGURES = {
    "india": [("Gratuity owed", ("closing_summary", "dbo"), "Rs crore"), ("Service cost, next year", ("closing_summary", "service_cost"), "Rs crore")],
    "us": [("Pensions owed", ("asc_715", "closing", "pbo"), "$ million"), ("Minimum contribution", ("funding", "minimum"), "$ million"),
           ("PBGC premium", ("pbgc", "total"), "$")],
}


def _yaml():
    y = YAML()
    y.preserve_quotes, y.width = True, 10000
    return y


def apply(base, changes):
    """Edit the settings under `base`, keeping their comments."""
    for c in changes:
        if c["file"] not in ALLOWED:
            raise ValueError(f"{c['file']} may not be changed by the checker")
        path = Path(base) / c["file"]
        if path.suffix == ".csv":
            rows = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8"))))
            at = rows[0].index(c["column"])
            if len(rows) - 1 != len(c["values"]):
                raise ValueError("the curve has a different number of rates")
            for row, v in zip(rows[1:], c["values"]):
                row[at] = str(float(v))
            path.write_text("\n".join(",".join(r) for r in rows) + "\n", encoding="utf-8", newline="")
            continue
        y = _yaml()
        doc = y.load(path.read_text(encoding="utf-8"))
        node = doc
        for k in c["path"][:-1]:
            node = node[k]
        last, new = c["path"][-1], c["new"]
        if isinstance(new, list):
            if len(node[last]) != len(new):
                raise ValueError(f"{last} has a different number of values")
            for i, v in enumerate(new):
                node[last][i] = float(v)
        else:
            node[last] = new
        out = io.StringIO()
        y.dump(doc, out)
        path.write_text(out.getvalue(), encoding="utf-8", newline="")


def _figures(country, results):
    out = []
    for label, keys, unit in FIGURES[country]:
        v = results
        for k in keys:
            v = v[k]
        out.append((label, float(v), unit))
    return out


def show(v, unit):
    if unit == "Rs crore":
        return f"Rs {v / 1e7:,.2f} crore"
    return f"${v / 1e6:,.1f} million" if unit == "$ million" else f"${v:,.0f}"


def effect(country, changes):
    """The headline figures before and after, from running the engine on a copy with the changes in it."""
    part = "us_pension" if country == "us" else ""
    before = json.loads((BASE / part / "output/results.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copy = Path(tmp) / "copy"
        shutil.copytree(BASE, copy, ignore=shutil.ignore_patterns(".git", "references", "evals", "webapp", "docs", "__pycache__", ".pytest_cache", "*.docx", "*.xlsx"))
        apply(copy, changes)
        run = subprocess.run([sys.executable, "run_agent.py", "value"], cwd=copy / part, capture_output=True, text=True, timeout=300)
        if run.returncode:
            return "Could not be worked out: " + re.sub(r"\s+", " ", (run.stderr or run.stdout))[-200:]
        after = json.loads((copy / part / "output/results.json").read_text(encoding="utf-8"))
    moved = [f"{label}: {show(b, u)} to {show(a, u)}" + (f" ({a / b - 1:+.1%})" if b else "")
             for (label, b, u), (_, a, _) in zip(_figures(country, before), _figures(country, after)) if show(a, u) != show(b, u)]
    return "; ".join(moved) or "None of the headline figures change."
