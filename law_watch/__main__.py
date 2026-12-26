"""Law and rate checker.

    python -m law_watch check     read every source and write law_watch/report.md (changes nothing else)
    python -m law_watch issue     the same, then open a GitHub issue if there is anything new (used by the schedule)
    python -m law_watch draft     put corrections on a separate branch for a person to review (used by the schedule)
"""
import argparse
import concurrent.futures as cf
import csv
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import requests
import yaml

from law_watch import changes, sources

BASE = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
LABEL, BOT = "law-watch", "github-actions[bot]"
HEADINGS = [
    ("correction", "Settings that differ from the official figure"), ("reading", "New rules and guidance to read"),
    ("next", "Figures for the next valuation"), ("market", "Bond yields that have moved"),
    ("unreadable", "Sources that could not be read"), ("by_hand", "Check these by hand"),
]


def fetch(url, binary=False, tries=2):
    for left in range(tries - 1, -1, -1):
        try:
            r = requests.get(url, timeout=(15, 45), headers={"User-Agent": "Mozilla/5.0 (compatible; rule-checker)"})
            r.raise_for_status()
            if len(r.content) > 20_000_000:
                raise ValueError("the reply is too large")
            if binary:
                return r.content
            return r.content.decode("utf-8", "replace")
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError):
            if not left:
                raise
            time.sleep(3)


def settings():
    def load(p):
        return yaml.safe_load((BASE / p).read_text(encoding="utf-8"))
    with open(BASE / sources.CURVE, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return {"india": load("config/assumptions.yaml"), "us": load("us_pension/config/plan.yaml"), "watch": load("law_watch/watch.yaml"),
            "curve": {k: [r[k] for r in rows] for k in rows[0]}}


def why(e):
    if isinstance(e, requests.HTTPError):
        return f"the site answered with error {e.response.status_code}"
    if isinstance(e, requests.RequestException):
        return "the site could not be reached"
    return f"the page was not in the expected form ({type(e).__name__}: {str(e)[:120]})"


def look(get=fetch, today=None, known=None):
    """Read every source. Returns (findings, names of the sources that were read)."""
    today, known = today or date.today(), known or settings()

    def one(item):
        name, reader = item
        try:
            return name, reader(get=get, today=today, **known), None
        except Exception as e:                    # one bad page must not hide the others
            return name, [], why(e)
    found, read = [], []
    with cf.ThreadPoolExecutor(5) as pool:
        for name, got, error in pool.map(one, sources.READERS.items()):
            found += got
            if error:
                found.append(sources.finding(f"unreadable-{name}-{today:%Y-%m}", "both", "unreadable", name, f"Not checked: {error}.", "", ""))
            else:
                read.append(name)
    return found + [sources.by_hand(today)], read


def add_effects(findings):
    todo = [f for f in findings if f["changes"] and not f["effect_note"]]
    with cf.ThreadPoolExecutor(2) as pool:
        for f, text in zip(todo, pool.map(lambda f: changes.effect(f["country"], f["changes"]), todo)):
            f["effect"] = text


# ---------------------------------------------------------------- writing it up

def safe(text):
    """Text from a web page, made plain: no HTML, links, mentions or markdown."""
    text = html.escape(re.sub(r"\s+", " ", str(text)), quote=False)
    return re.sub(r"([\\`*_\[\]|~#])", r"\\\1", text).replace("@", "@\u200b").replace("://", ":\u200b//")


def link(url):
    return url if re.fullmatch(r"https://[\w.-]+/[\w./?=&%+-]*", url) else ""


def setting(c):
    if "column" in c:
        return f"`{c['file']}`, column `{c['column']}`: new curve"
    old = "not set" if c["old"] is None else c["old"]
    return f"`{c['file']}`, `{'.'.join(map(str, c['path']))}`: {old} to **{c['new']}**"


def write(findings, read, today):
    out = [f"Checked on {today:%d %B %Y}. {len(read)} of {len(sources.READERS)} sources were read.", "",
           "Nothing has been changed on the live site. A person has to decide on each item. Rules were matched by title, not interpreted.", ""]
    for kind, heading in HEADINGS:
        rows = [f for f in findings if f["kind"] == kind]
        if not rows:
            continue
        out += [f"## {heading}", ""]
        for f in rows:
            if kind == "by_hand":
                out += [f["detail"], ""] + [f"- [ ] {c}: {what} ({url})" for c, what, url in sources.BY_HAND] + [""]
                continue
            where = {"india": "India: ", "us": "US: "}.get(f["country"], "")
            out.append(f"- **{where}{safe(f['title'])}**. {safe(f['detail'])}")
            if link(f["url"]):
                out.append(f"  - Source: {f['source']}, {link(f['url'])}")
            out += [f"  - Setting: {setting(c)}" for c in f["changes"]]
            if f["effect"] or f["effect_note"]:
                out.append(f"  - {'Effect' if kind == 'correction' or f['effect_note'] else 'If it applied to the current sample'}: {f['effect'] or f['effect_note']}")
        out.append("")
    return "\n".join(out)


def branch(corrections):
    return "law-watch/" + hashlib.sha256("|".join(sorted(f["id"] for f in corrections)).encode()).hexdigest()[:10]


# ---------------------------------------------------------------- GitHub

class GitHub:
    def __init__(self):
        self.root = f"{os.environ.get('GITHUB_API_URL', 'https://api.github.com')}/repos/{os.environ['GITHUB_REPOSITORY']}"
        self.head = {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"}

    def call(self, method, path, ok=(200, 201), **kw):
        r = requests.request(method, self.root + path, headers=self.head, timeout=60, **kw)
        if r.status_code not in ok:
            raise SystemExit(f"GitHub refused {method} {path}: {r.status_code} {r.text[:200]}")
        return r.json()

    def seen(self):
        """Items already reported, open or closed. Only this workflow's own issues count: anyone can open one on a public repository."""
        ids, page = set(), 1
        while True:
            got = self.call("GET", "/issues", params={"labels": LABEL, "state": "all", "per_page": 100, "page": page})
            for i in got:
                if i["user"]["login"] == BOT:
                    ids |= set(re.findall(r"<!-- law-watch:([a-z0-9.+-]+) -->", i["body"] or ""))
            if len(got) < 100:
                return ids
            page += 1

    def open(self, title, body):
        self.call("POST", "/labels", ok=(201, 422), json={"name": LABEL, "color": "175E54", "description": "Found by the law and rate checker"})
        return self.call("POST", "/issues", json={"title": title, "body": body, "labels": [LABEL]})


def title(new, today):
    names = {"correction": "correction", "reading": "to read", "next": "for next valuation", "market": "yield move", "unreadable": "not readable"}
    parts = [f"{n} {names[k]}{'s' if n > 1 and k in ('correction', 'market') else ''}" for k in names if (n := sum(f["kind"] == k for f in new))]
    return f"Law and rate check, {today:%d %b %Y}: " + (", ".join(parts) or "sources to check by hand")


def cmd_check(a):
    today = date.today()
    found, read = look()
    add_effects(found)
    (HERE / "report.md").write_text(write(found, read, today), encoding="utf-8")
    print((HERE / "report.md").read_text(encoding="utf-8"))


def output(name, value):
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"{name}={value}\n")


def cmd_issue(a):
    today, hub = date.today(), GitHub()
    found, read = look()
    done = hub.seen()
    new = [f for f in found if f["id"] not in done]
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        Path(os.environ["GITHUB_STEP_SUMMARY"]).write_text(f"{len(read)} of {len(sources.READERS)} sources read, {len(new)} new items.\n", encoding="utf-8")
    if not new:
        print(f"Nothing new. {len(read)} of {len(sources.READERS)} sources read.")
        return
    add_effects(new)
    marks = "\n".join(f"<!-- law-watch:{f['id']} -->" for f in new)
    body = write(new, read, today) + "Close this issue once it has been dealt with. The same items will not be raised again.\n\n"
    issue = hub.open(title(new, today), body[:60000 - len(marks)] + "\n" + marks)
    print("Opened", issue["html_url"])
    fixes = [f for f in new if f["kind"] == "correction"]
    if fixes:
        output("corrections", json.dumps({"issue": issue["number"], "branch": branch(fixes), "changes": [c for f in fixes for c in f["changes"]]}))


def cmd_draft(a):
    """Runs on GitHub only. The result is a branch; a person opens and merges the pull request."""
    todo, hub = json.loads(os.environ["CORRECTIONS"]), GitHub()
    if not re.fullmatch(r"law-watch/[0-9a-f]{10}", todo["branch"]):
        raise SystemExit("unexpected branch name")

    def run(*cmd, cwd=BASE):
        return subprocess.run(cmd, cwd=cwd, check=True)
    changes.apply(BASE, todo["changes"])
    for part in sorted({"us_pension" if c["file"].startswith("us_pension/") else "" for c in todo["changes"]}):
        run(sys.executable, "run_agent.py", "all", cwd=BASE / part)
    tests = [subprocess.Popen([sys.executable, "-m", "pytest", "-q", "tests"], cwd=BASE / p, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
             for p in ("", "us_pension")]
    results = "; ".join((t.communicate()[0].strip().splitlines() or ["no result"])[-1].strip("= ") for t in tests)
    run("git", "config", "user.name", BOT)
    run("git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com")
    run("git", "switch", "-C", todo["branch"])
    run("git", "add", "config", "output", "us_pension/config", "us_pension/data/reference", "us_pension/output")
    run("git", "commit", "-m", f"Draft: correct settings to official figures (issue {todo['issue']})")
    run("git", "push", "--force", "origin", todo["branch"])
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    hub.call("POST", f"/issues/{todo['issue']}/comments", json={"body": (
        f"A draft correction is ready to review: {server}/{os.environ['GITHUB_REPOSITORY']}/compare/{todo['branch']}?expand=1\n\n"
        f"It has the new settings and the valuation rerun. Tests: {results}. Failing tests can mean that expected figures need updating too.\n\n"
        "Nothing goes live until someone opens and merges the pull request. Any earlier sign-off no longer covers the new results.")})


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["check", "issue", "draft"])
    a = p.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    {"check": cmd_check, "issue": cmd_issue, "draft": cmd_draft}[a.command](a)


if __name__ == "__main__":
    main()
