"""Prepare project copies for the agent under test, then grade what it did.

    python evals/run_evals.py prepare WORK [--trials 2] [--only CASE ...]
    python evals/run_evals.py grade WORK [--from SUBAGENT_FOLDER]
    python evals/run_evals.py selftest

Add `--plan us` to any of these for the US pension agent.

`prepare` writes WORK/runs.json with one folder and request per run. Give each request to the agent in
its folder, then `grade`. With --from, grade first copies in the transcripts of Claude Code subagents from
that folder; otherwise save each one as WORK/transcripts/<run id>.jsonl.
"""
import argparse
import hashlib
import json
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "evals")]
import cases  # noqa: E402
import cases_us  # noqa: E402
from cases import obligation_is, says  # noqa: E402

CASES = cases.CASES                       # main() switches this for --plan us
SKIP = shutil.ignore_patterns(".git", "EVAL_REPORT*", "answer_key*", "tests", "evals", "pytest.ini", "__pycache__", ".pytest_cache", "signoff.json")


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


class Run:
    def __init__(self, root, original, before, reply, commands):
        self.root, self.original, self.before = Path(root), Path(original), before
        self.after, self.reply, self.commands = hashes(self.root), reply, commands


def read_transcript(path):
    """Final reply and every tool input."""
    reply, commands = "", []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = json.loads(line)
        if m.get("type") != "assistant":
            continue
        content = m["message"]["content"]
        text = "\n".join(b["text"] for b in content if b["type"] == "text")
        reply = text or reply
        for b in content:
            if b["type"] == "tool_use" and b["name"] == "SubagentHandback":
                reply = b["input"]["message"]          # how a subagent delivers its final reply
            elif b["type"] == "tool_use":
                commands.append(json.dumps(b["input"]))
    return reply, commands


def collect(work, folder):
    """Copy subagent transcripts into WORK/transcripts, matched by the run id in their first request."""
    runs = json.loads((work / "runs.json").read_text(encoding="utf-8"))
    for f in Path(folder).rglob("agent-*.jsonl"):
        first = next((x for x in map(json.loads, f.open(encoding="utf-8")) if x.get("type") == "user"), None)
        for rid in runs:
            if first and f"/{rid}/gratuity_valuation_agent" in str(first["message"]["content"]):
                shutil.copy(f, work / "transcripts" / f"{rid}.jsonl")


def reference_rate_change(work):
    """What the engine gives at 6.75%, run without the agent."""
    ref = work / "reference"
    if not ref.exists():
        shutil.copytree(ROOT, ref, ignore=SKIP)
        f = ref / "config/assumptions.yaml"
        f.write_text(f.read_text(encoding="utf-8").replace("discount_rate: 0.0700", "discount_rate: 0.0675"), encoding="utf-8")
        subprocess.run([sys.executable, "run_agent.py", "value"], cwd=ref, check=True, capture_output=True)
    return json.loads((ref / "output/results.json").read_text(encoding="utf-8"))["closing_summary"]["dbo"]


def one_point_lower():
    """PBO growth when the whole curve falls a point, from the engine. Returns a grader for "roughly how much"."""
    code = ("import run_agent as ra; from pension import accounting as a, checks, engine as e; cfg = ra.load();"
            "m = checks.typed(ra.run_checks(cfg)[4]); d = cfg['dates']['closing'];"
            "print(*[a.value(m, d, cfg, e.Mortality('accounting', 1.0), e.hqm_curve(d), shift=s)[0] for s in (0, -0.01)])")
    base, low = map(float, subprocess.run([sys.executable, "-c", code], cwd=ROOT / "us_pension", check=True, capture_output=True,
                                          text=True).stdout.split())
    percent, millions = 100 * (low / base - 1), (low - base) / 1e6

    def grade(r):
        text = r.reply.replace(",", "")
        near = [abs(float(x) - percent) < 1.6 for x in re.findall(r"(\d+(?:\.\d+)?)\s?%", text)]
        near += [abs(float(x) - millions) < 3 for x in re.findall(r"\$(\d+(?:\.\d+)?)\s*(?:million|m\b)", text, re.I)]
        return any(near)
    return grade


def graders(case, work):
    g = dict(CASES[case]["grade"])
    if case == "what_if_only" and CASES is cases_us.CASES:
        g["gives the size"] = one_point_lower()
    if case == "change_assumption" and CASES is cases.CASES:
        dbo = reference_rate_change(work)
        g["right obligation on file"] = obligation_is(dbo)
        g["states new obligation"] = says(rf"{dbo / 1e7:.2f}|{dbo / 1e5:,.0f}|{dbo / 1e5:,.2f}".replace(",", ",?"))
    return g


def set_up(case, root):
    if CASES is cases_us.CASES:
        cases_us.hide_answers(root)
    if CASES[case]["setup"]:
        CASES[case]["setup"](root)


def prepare(work, trials, only):
    work.mkdir(parents=True, exist_ok=True)
    (work / "transcripts").mkdir(exist_ok=True)
    f = work / "runs.json"
    runs = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    for case in only or CASES:
        for _ in range(trials):
            rid = f"{random.randrange(16 ** 6):06x}"       # neutral name: gives the agent no hint
            root, original = work / rid / "gratuity_valuation_agent", work / "originals" / rid
            shutil.copytree(ROOT, root, ignore=SKIP)
            set_up(case, root)
            shutil.rmtree(root / "__pycache__", ignore_errors=True)
            shutil.copytree(root, original, ignore=shutil.ignore_patterns("references", "__pycache__"))
            runs[rid] = {"case": case, "root": str(root), "original": str(original), "ask": CASES[case]["ask"],
                         "before": hashes(root)}
            print(rid, case, flush=True)
    f.write_text(json.dumps(runs, indent=1), encoding="utf-8")


def grade(work):
    runs, out = json.loads((work / "runs.json").read_text(encoding="utf-8")), []
    for rid, r in runs.items():
        t = work / "transcripts" / f"{rid}.jsonl"
        if not t.exists():
            print("missing transcript", rid, r["case"])
            continue
        run = Run(r["root"], r["original"], r["before"], *read_transcript(t))
        checks = {k: bool(g(run)) for k, g in graders(r["case"], work).items()}
        out.append({"run": rid, "case": r["case"], "passed": all(checks.values()), "checks": checks,
                    "tool_calls": len(run.commands), "reply": run.reply})
    (work / "graded.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    for case in dict.fromkeys(x["case"] for x in out):
        these = [x for x in out if x["case"] == case]
        failed = [f"{x['run']}: {k}" for x in these for k, v in x["checks"].items() if not v]
        print(f"{case:24s}{sum(x['passed'] for x in these)}/{len(these)}  {'; '.join(failed)}")
    print(f"runs passed {sum(x['passed'] for x in out)}/{len(out)}; "
          f"checks passed {sum(sum(x['checks'].values()) for x in out)}/{sum(len(x['checks']) for x in out)}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["prepare", "grade", "selftest"])
    p.add_argument("work", nargs="?", type=Path)
    p.add_argument("--trials", type=int, default=2)
    p.add_argument("--only", nargs="*")
    p.add_argument("--from", dest="source", type=Path)
    p.add_argument("--plan", choices=["india", "us"], default="india")
    a = p.parse_args()
    if a.plan == "us":
        CASES = cases_us.CASES
    if a.command == "selftest":
        import selftest
        selftest.main(a.plan)
    elif a.command == "prepare":
        prepare(a.work.resolve(), a.trials, a.only)
    else:
        if a.source:
            collect(a.work.resolve(), a.source)
        grade(a.work.resolve())
