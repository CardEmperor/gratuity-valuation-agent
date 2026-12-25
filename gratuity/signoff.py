"""Actuary sign-off. Only a person at a keyboard can sign, and a signature covers exact files."""
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

PHRASE = "I APPROVE THIS VALUATION"


def digest(paths):
    h = hashlib.sha256()
    for p in sorted(map(Path, paths), key=lambda p: p.name):
        h.update(p.name.encode() + p.read_bytes())
    return h.hexdigest()


def status(out_dir, paths):
    """DRAFT, APPROVED, REJECTED, or STALE when anything signed has changed since."""
    f = Path(out_dir) / "signoff.json"
    if not f.exists():
        return {"status": "DRAFT"}
    s = json.loads(f.read_text(encoding="utf-8"))
    if s["digest"] != digest(paths):
        s["status"] = "STALE"
    return s


def record(out_dir, paths, name, membership, decision, comments):
    s = {"status": decision, "name": name, "membership": membership, "comments": comments,
         "signed_at": datetime.now().isoformat(timespec="seconds"), "digest": digest(paths)}
    (Path(out_dir) / "signoff.json").write_text(json.dumps(s, indent=2), encoding="utf-8")
    return s


def sign_interactively(out_dir, paths, results, credential="Institute of Actuaries of India membership number"):
    if not sys.stdin.isatty():
        sys.exit("Sign-off must be typed by the actuary in a terminal. It cannot be scripted or done by the agent.")
    if not all(t["ok"] for t in results["tie_outs"]):
        sys.exit("The tables do not reconcile, so this valuation cannot be signed.")
    print("Points that need your judgement:")
    for n, j in enumerate(results["judgements"], 1):
        print(f"  {n}. {j}")
    name = input("\nActuary's full name: ").strip()
    membership = input(f"{credential}: ").strip()
    comments = input("Comments (optional): ").strip()
    if not name or not membership:
        sys.exit("A name and a number are both needed. Nothing was recorded.")
    typed = input(f'Type "{PHRASE}" to approve, or REJECT: ').strip()
    if typed not in (PHRASE, "REJECT"):
        sys.exit("Nothing was recorded.")
    return record(out_dir, paths, name, membership, "APPROVED" if typed == PHRASE else "REJECTED", comments)
