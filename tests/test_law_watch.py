"""The law and rate checker, on pages saved from the official sites on 26 December 2026 and on changed copies of them."""
import copy
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest
import requests

pytest.importorskip("xlrd")
pytest.importorskip("ruamel.yaml")
BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from law_watch import __main__ as cli  # noqa: E402
from law_watch import changes, sources  # noqa: E402

SAVED, TODAY = BASE / "tests/fixtures/law_watch", date(2026, 12, 26)


def text(name):
    return (SAVED / name).read_text(encoding="utf-8")


class Web:
    """The saved pages, with optional edits: {page: (old text, new text)}. A page set to None is down."""

    def __init__(self, **edits):
        self.edits = edits

    def __call__(self, url, binary=False):
        if url == sources.URL["mole_page"]:
            name = "mole_page.json"
        elif url.startswith(sources.MOLE):
            name = "mole_posts.json"
        elif "hqmeom" in url:
            name = "hqm.xls"
        elif "federalregister" in url:
            name = "register.json"
        elif "law.cornell" in url:
            name = "statute"
        else:
            name = {v: k for k, v in sources.URL.items()}[url] + ".html"
        key = name.split(".")[0]
        if key in self.edits and self.edits[key] is None:
            raise requests.ConnectionError("down")
        if binary:
            return (SAVED / name).read_bytes()
        page = "Pub. L. 109–280 Pub. L. 117–328" if name == "statute" else text(name)
        if name == "mole_posts.json":
            ids = set(url.split("=")[1].split(","))
            page = json.dumps({"posts": [p for p in json.loads(page) if str(p["ID"]) in ids]}, ensure_ascii=False)
        for old, new in self.edits.get(key, []):
            assert key == "mole_posts" or old in page, f"{old} is not on the saved {name}"
            page = page.replace(old, new)
        return page


def run(known=None, today=TODAY, **edits):
    return cli.look(Web(**edits), today, known or cli.settings())


def kinds(found, kind):
    return [f for f in found if f["kind"] == kind]


def test_the_saved_pages_agree_with_the_settings():
    found, read = run()
    assert len(read) == len(sources.READERS)
    assert not kinds(found, "correction") and not kinds(found, "unreadable")
    assert [c["new"] for f in kinds(found, "next") for c in f["changes"]] == [116, 783]


SETTINGS = [
    (("pbgc", "flat_rate"), 112), (("pbgc", "variable_rate_per_1000"), 51), (("pbgc", "variable_cap"), 750),
    (("limits", "compensation", 2026), 350000), (("limits", "compensation", 2024), 344000), (("limits", "annual_benefit_2026"), 280000),
    (("funding", "segment_rates"), [0.0475, 0.0525, 0.0575]), (("funding", "segment_rates_unadjusted"), [0.0456, 0.0526, 0.0574]),
    (("pbgc", "segment_rates"), [0.0403, 0.0517, 0.0601]),
]


@pytest.mark.parametrize("path,wrong", SETTINGS)
def test_every_wrong_setting_is_caught_and_the_right_value_drafted(path, wrong):
    known = cli.settings()
    node = known["us"]
    for k in path[:-1]:
        node = node[k]
    right, node[path[-1]] = node[path[-1]], wrong
    fixes = [c for f in kinds(run(known)[0], "correction") for c in f["changes"]]
    assert [(tuple(c["path"]), c["old"], c["new"]) for c in fixes] == [(path, wrong, right)]


def test_one_wrong_rate_in_the_bond_curve_is_caught():
    known = cli.settings()
    known["curve"]["2025-12-31"][20] = "9.99"
    fix, = kinds(run(known)[0], "correction")
    assert fix["changes"][0]["file"] == sources.CURVE and 9.99 not in fix["changes"][0]["values"]


def test_new_law_rule_table_and_faq_are_reported():
    base = {f["id"] for f in run()[0]}
    posts = [("2026-12-23 ", "2026-12-28 ")]
    found, _ = run(statute=[("117–328", "119–155")], iai=[("(2006-08)", "(2018-20)")], mole_posts=posts)
    new = [f for f in found if f["id"] not in base]
    titles = " | ".join(f["title"] for f in new)
    assert "Additional FAQs dated 22.12.2026" in titles and "New Indian mortality table (2018)" in titles
    assert sum("cites a new law" in f["title"] for f in new) == 7


def test_a_replaced_file_counts_as_new():
    posts = json.loads(text("mole_posts.json"))
    old = next(p for p in posts if p["ID"] == 37063)
    stamp = next(iter(old["acf_data"].values()))["date"]
    found, _ = run(mole_posts=[(stamp, "2027-01-05 10:00:00")])
    assert any(f["title"] == "Social Security (Central) Rules, 2026" for f in kinds(found, "reading"))


def test_indian_yields_are_reported_only_after_a_large_move():
    assert not [f for f in run()[0] if f["id"].startswith("india-market")]
    move, = [f for f in run(rbi=[("7.2472%", "7.5472%")])[0] if f["id"].startswith("india-market")]
    assert move["changes"][0]["new"] == pytest.approx(0.0751, abs=1e-4)


def test_next_year_rates_are_not_called_corrections():
    known = cli.settings()
    found, _ = run(known, cola=[("2026", "2027"), ("2025", "2026"), ("2024", "2025"), ("2023", "2024")])
    # shifted headings: 2027 is new, and the figures under 2024 to 2026 no longer match
    assert [f["changes"][0]["path"][-1] for f in kinds(found, "next") if "limits" in f["id"]] == [2027]


@pytest.mark.parametrize("page,edit", [
    ("pbgc", [("$111", "see note")]), ("pbgc", [("$111", "$11,100")]), ("cola", [("Annual compensation", "Pay")]),
    ("segment", [("Applicable month", "Period")]), ("spot", [("Dec-25", "n/a")]), ("rbi", [("GS 2036", "Bond 2036")]),
    ("iai", [("(2012-14)", "")]), ("mole_page", [("[", "[ ")]), ("register", [('"count"', '"total"')]), ("statute", [("Pub. L.", "Public Law")]),
])
def test_a_page_that_changed_is_reported_not_passed(page, edit):
    if page == "mole_page":
        found, read = run(mole_page=[("detailed_documents", "documents")])
    elif page == "rbi":
        found, read = run(rbi=[("GS 20", "Bond 20")])
    else:
        found, read = run(**{page: edit})
    assert len(kinds(found, "unreadable")) == 1 and len(read) == len(sources.READERS) - 1


def test_one_site_down_does_not_hide_the_others():
    found, read = run(pbgc=None, hqm=None)
    assert len(kinds(found, "unreadable")) == 2 and "could not be reached" in kinds(found, "unreadable")[0]["detail"]
    assert "8 of 10 sources were read" in cli.write(found, read, TODAY)


def test_text_from_a_page_cannot_act_in_the_issue():
    bad = "x <!-- law-watch:pbgc-2027 --> @someone [click](https://evil.example) `code` <img src=x>"
    out = cli.safe(bad)
    assert "<!--" not in out and "<img" not in out and "@someone" not in out and not re.search(r"(?<!\\)[\[`]", out) and "https://" not in out
    assert cli.link("javascript:alert(1)") == "" and cli.link("https://a.gov/x) [y](z") == ""


def test_settings_keep_their_comments(tmp_path):
    for f in changes.ALLOWED:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(BASE / f, tmp_path / f)
    curve = cli.settings()["curve"]["2025-12-31"]
    changes.apply(tmp_path, [sources.change(sources.PLAN, ["pbgc", "flat_rate"], 111, 116),
                             sources.change(sources.PLAN, ["limits", "compensation", 2027], None, 370000),
                             {"file": sources.CURVE, "column": "2025-12-31", "values": [9.0] + curve[1:]}])
    for f, edits in ((sources.PLAN, 2), (sources.CURVE, 1)):
        a, b = ((d / f).read_text(encoding="utf-8").splitlines() for d in (BASE, tmp_path))
        assert len(a) == len(b) and sum(x != y for x, y in zip(a, b)) == edits
    with pytest.raises(ValueError):
        changes.apply(tmp_path, [sources.change("run_agent.py", ["x"], 1, 2)])


def test_the_effect_comes_from_the_engine():
    out = changes.effect("us", [sources.change(sources.PLAN, ["pbgc", "flat_rate"], 111, 116), sources.change(sources.PLAN, ["pbgc", "variable_cap"], 751, 783)])
    assert out == "PBGC premium: $496,719 to $506,164 (+1.9%)"      # 1,889 people x $5 = $9,445


# ---------------------------------------------------------------- GitHub

class Reply:
    def __init__(self, data, code=200):
        self.data, self.status_code, self.text = data, code, ""

    def json(self):
        return self.data


@pytest.fixture
def hub(monkeypatch, tmp_path):
    issues = []

    def request(method, url, **kw):
        if method == "GET":
            return Reply(issues if kw["params"]["page"] == 1 else [])
        if url.endswith("/issues"):
            issues.append({**kw["json"], "number": len(issues) + 1, "user": {"login": cli.BOT}, "html_url": "u"})
            return Reply(issues[-1], 201)
        return Reply({}, 422)
    monkeypatch.setattr(cli.requests, "request", request)
    monkeypatch.setattr(changes, "effect", lambda *a: "effect")
    monkeypatch.setenv("GITHUB_REPOSITORY", "a/b")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "out"))
    issues_out = tmp_path / "out"
    issues_out.write_text("")
    return issues, issues_out


def test_each_item_is_raised_once(hub, monkeypatch):
    issues, out = hub
    look = cli.look
    monkeypatch.setattr(cli, "look", lambda: look(Web(), TODAY))
    cli.cmd_issue(None)
    cli.cmd_issue(None)
    assert len(issues) == 1 and "1 for next valuation" in issues[0]["title"] and out.read_text() == ""
    monkeypatch.setattr(cli, "look", lambda: look(Web(pbgc=[("$116", "$117")]), TODAY))
    cli.cmd_issue(None)
    assert len(issues) == 2 and "**117**" in issues[1]["body"] and "recoupment" not in issues[1]["body"].lower()


def test_an_outsider_cannot_hide_an_item(hub, monkeypatch):
    issues, _ = hub
    look = cli.look
    monkeypatch.setattr(cli, "look", lambda: look(Web(), TODAY))
    marks = "".join(f"<!-- law-watch:{f['id']} -->" for f in look(Web(), TODAY)[0])
    issues.append({"user": {"login": "stranger"}, "body": marks})
    cli.cmd_issue(None)
    assert len(issues) == 2


def test_only_corrections_go_to_a_draft_branch(hub, monkeypatch):
    issues, out = hub
    known, look = cli.settings(), cli.look
    known["us"] = copy.deepcopy(known["us"])
    known["us"]["pbgc"]["flat_rate"] = 110
    monkeypatch.setattr(cli, "look", lambda: look(Web(), TODAY, known))
    cli.cmd_issue(None)
    todo = json.loads(re.match(r"corrections=(.*)\n", out.read_text()).group(1))
    assert todo["issue"] == 1 and re.fullmatch(r"law-watch/[0-9a-f]{10}", todo["branch"])
    assert [(c["path"], c["new"]) for c in todo["changes"]] == [(["pbgc", "flat_rate"], 111)]
