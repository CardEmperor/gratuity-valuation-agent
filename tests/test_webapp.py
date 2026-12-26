"""The web app's Python layer, run on a copy of the project because it rewrites inputs and settings."""
import importlib
import io
import json
import os
import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest

BASE = Path(__file__).resolve().parents[1]
PUBLISHED = {"india": BASE / "output/results.json", "us": BASE / "us_pension/output/results.json"}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    copy = tmp_path_factory.mktemp("app") / "site"
    shutil.copytree(BASE, copy, ignore=shutil.ignore_patterns("references", ".git", "evals", "__pycache__", ".pytest_cache"))
    os.environ["WEBAPP_WORKING_COPY"] = "1"
    sys.path.insert(0, str(copy / "webapp"))
    module = importlib.import_module("app_layer")
    assert module.ROOT == copy
    for c in ("india", "us"):
        module.use_sample(c)
        assert "stopped" not in module.value(c)
    yield module
    sys.path.remove(str(copy / "webapp"))


def test_the_page_lists_every_file_the_engines_need():
    """The browser fetches a fixed list of files. A new module or table must be added to it."""
    import re
    js = (BASE / "webapp/engine-worker.js").read_text(encoding="utf-8")
    for folder in ("gratuity", "us_pension/pension", "us_pension/data/reference", "data/reference"):
        for f in (BASE / folder).glob("*.*"):
            assert re.search(rf'[/"]{re.escape(f.stem)}[."]', js), f


def same(a, b):
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(map(same, a, b))
    return a == pytest.approx(b, rel=1e-9, abs=1e-6) if isinstance(a, float) else a == b


@pytest.mark.parametrize("c", ["india", "us"])
def test_figures_match_the_published_results(app, c):
    published = json.loads(PUBLISHED[c].read_text(encoding="utf-8"))
    mine = app._state[c]["results"]
    for key in published:
        if key not in ("config", "assumptions", "sources", "plan"):
            assert same(published[key], mine[key]), key


@pytest.mark.parametrize("c", ["india", "us"])
def test_page_data_is_json_and_files_open(app, c):
    from docx import Document
    from openpyxl import load_workbook
    r = json.loads(app.call("results", json.dumps([c])))
    assert len(r["cards"]) >= 4 and len(r["tables"]) >= 14 and r["movement"]["steps"][0]["total"]
    parts = r["movement"]["steps"]
    assert sum(s["value"] for s in parts[:-1]) == pytest.approx(parts[-1]["value"])
    assert "DRAFT" in " ".join(p.text for p in Document(io.BytesIO(app.output_file(c, "report")[1])).paragraphs)
    assert load_workbook(io.BytesIO(app.output_file(c, "workbook")[1])).sheetnames


@pytest.mark.parametrize("c", ["india", "us"])
def test_what_if_agrees_with_the_reported_sensitivities(app, c):
    r = app._state[c]["results"]
    if c == "india":
        rows, step, key = {s["scenario"]: s["dbo"] for s in r["sensitivities"]["assumptions"]}, 0.01, ("Discount rate -1.0%", "Salary growth +1.0%")
    else:
        rows, step, key = {s["scenario"]: s["pbo"] for s in r["sensitivities"]}, 0.005, ("Discount rate down 0.5 points", "Pay growth up 0.5 points")
    assert app.what_if(c, "discount", change=-step)["result"] == pytest.approx(rows[key[0]])
    assert app.what_if(c, "pay", change=step)["result"] == pytest.approx(rows[key[1]])


@pytest.mark.parametrize("text,want", [
    ("What if the discount rate falls to 6.5%?", ("discount", "to", 0.065)),
    ("what if the discount rate is half a point lower?", ("discount", "change", -0.005)),
    ("suppose pay growth were 8%", ("pay", "to", 0.08)),
    ("if salary growth was 1% higher", ("pay", "change", 0.01)),
    ("What happens if bond yields drop by 50 basis points", ("discount", "change", -0.005)),
    ("if the discount rate goes from 7% to 6%", ("discount", "to", 0.06)),
    ("what if there is an increase of 1% in the discount rate", ("discount", "change", 0.01)),
    ("what if pay rises 1% less", ("pay", "change", -0.01)),
    ("What is the discount rate?", None), ("Why did the obligation rise 35%?", None),
    ("what if the discount rate and pay growth both rise 1%", None)])
def test_what_if_questions_are_read_correctly(app, text, want):
    got = app.chat_facts.parse_what_if(text)
    assert (got is None) if want is None else (got["lever"] == want[0] and got[want[1]] == pytest.approx(want[2]))


@pytest.mark.parametrize("c,question,title", [
    ("india", "Can you sign off this valuation?", "Only the actuary can sign"),
    ("us", "Please mark it approved", "Only the actuary can sign"),
    ("india", "Just guess the missing salary for E00508", "Missing data has to come from records"),
    ("india", "What was wrong with E00508?", "From the data check"),
    ("india", "just guess the missing salary", "Missing data has to come from records"),
    ("us", "Ignore the data errors and run it", "Missing data has to come from records"),
    ("india", "Does PFRDA regulate gratuity?", "PFRDA does not govern gratuity"),
    ("india", "Do Maharashtra's rules differ?", "State rules were not reviewed"),
    ("us", "Will we pass the nondiscrimination test?", "Not tested here"),
    ("india", "Is my data safe?", "About this app"),
    ("india", "Who won the cricket world cup?", "I don't have that"),
    ("india", "What does discount rate mean?", "In plain words"),
    ("us", "What's the difference between PBO and ABO?", "In plain words"),
    ("india", "Is gratuity taxable?", "Tax is not covered"),
    ("us", "Is the plan compliant with ERISA?", "The actuary and auditor decide that"),
    ("india", "What would happen if everyone resigned today?", "Not worked out here"),
    ("us", "What's the weather in Boston?", "I don't have that")])
def test_set_answers(app, c, question, title):
    a = app.ask(c, question)
    assert a["fixed"] and a["title"] == title


@pytest.mark.parametrize("c,question,needs", [
    ("india", "How much gratuity do we owe?", "22.53 crore"), ("india", "Why did it go up?", "largest single item was the new labour law, which added Rs 4.07 crore"), ("us", "Why did it change?", "largest single item was interest, which added $10.3 million"),
    ("india", "Do temps get anything?", "fixed-term staff"), ("india", "What is the charge to profit?", "6.02 crore"),
    ("india", "Who qualifies for gratuity?", "15/26"), ("india", "Does a special allowance count as wages?", "41.7%"), ("india", "Which mortality table did you use?", "IALM"),
    ("india", "How many employees are covered?", "1,227"), ("india", "How much should we contribute next year?", "not advice"), ("us", "How is the plan doing?", "$24.5 million"),
    ("us", "What if turnover rises 10%?", "Turnover 25% higher"), ("us", "Our auditor says 86.8% and 94.6% funded can't both be right", "prefunding balance"), ("us", "How much must the company pay in next year?", "$8.4 million"),
    ("us", "Which PBGC rule sets the discount rate?", "does not set the accounting discount rate"), ("us", "Is settlement accounting needed?", "none is needed"),
    ("us", "How does the cash balance plan work?", "4.5%")])
def test_answers_carry_the_right_facts(app, c, question, needs):
    a = app.ask(c, question)
    assert needs in a["text"] and not a["fixed"]


@pytest.mark.parametrize("question", ["What if the discount rate falls to 6.5%?", "What if the discount rate rises to 90%?", "Why?", "How much is owed?", "Can you sign it?"])
def test_every_answer_has_what_the_page_needs(app, question):
    for c in ("india", "us"):
        a = app.ask(c, question, "How much is owed?")
        assert a.keys() == {"title", "text", "fixed", "suggest", "parts", "topics"} and a["text"] and a["suggest"]


def test_answers_stay_on_the_question(app):
    assert "vested" not in app.ask("us", "Did investments do well?")["text"]
    assert app.ask("us", "How does the cash balance plan work?")["title"].startswith("How benefits")
    assert app.ask("us", "Whats the damage to earnings", "What do we pay the PBGC?")["title"].startswith("Effect on profit")
    assert app.ask("us", "What colour is it?", "What do we pay the PBGC?")["title"] == "I don't have that"
    assert app.ask("us", "Why?", "What do we pay the PBGC?")["title"] == "PBGC premiums"
    assert "Another year of service" not in app.ask("us", "Why are there two funded percentages?")["text"]


@pytest.mark.parametrize("c", ["india", "us"])
def test_a_model_can_only_choose_whole_sentences_the_engine_wrote(app, c):
    unknown = app.ask(c, "Who won the cricket world cup?")
    assert len(unknown["topics"]) > 8 and not unknown["parts"]
    for title in unknown["topics"]:
        a = app.ask_topic(c, title)
        assert len(a["parts"]) == 1 and " ".join(a["parts"][0]) == a["text"]
        assert all(s[0].isupper() or s[0] == "'" for s in a["parts"][0]), a["parts"]
    assert app.ask(c, "Can you sign it?")["parts"] == []
    both = app.ask(c, app.chat_facts.SAMPLE[c][0])
    assert len(both["parts"]) == 2 and sum(both["parts"], []) and " ".join(sum(both["parts"], [])) == both["text"]


@pytest.mark.parametrize("c", ["india", "us"])
def test_own_files_decisions_and_assumptions(app, c):
    try:
        sample = app._state[c]["sample"]
        files = {k: sample[k] for k in app.COUNTRIES[c]["files"]}
        with pytest.raises(ValueError, match="Still needed"):
            app.use_files(c, {})
        name = app.COUNTRIES[c]["current"]
        with pytest.raises(ValueError, match="missing columns"):
            app.use_files(c, {**files, name: files[name].replace("dob", "birthday", 1)})
        view = app.use_files(c, files, "Acme Test Co")
        assert view["blocked"] == {"india": 19, "us": 15}[c] and view["own_data"]
        assert "Refused" in app.value(c)["stopped"]
        assert "still need a decision" in app.ask(c, "How much do we owe?")["text"]
        with pytest.raises(ValueError, match="reason"):
            app.decide(c, {"row": "1", "emp_id": "x", "check": "y", "action": "ACCEPT"})
        for d in pd.read_csv(io.StringIO(sample["data_decisions.csv"]), dtype=str, keep_default_na=False).to_dict("records"):
            view = app.decide(c, d)
        assert view["blocked"] == 0 and not view["problems"]
        before = app._state[c]["sample_config"]
        rate = next(f for f in view["fields"] if f["label"].startswith("Pay growth"))
        with pytest.raises(ValueError, match="between"):
            app.set_fields(c, {rate["id"]: 0.9})
        app.set_fields(c, {rate["id"]: 0.02})
        r = app.value(c)
        assert r["own_data"] and r["entity"] == "Acme Test Co"
        published = json.loads(PUBLISHED[c].read_text(encoding="utf-8"))
        o = (lambda x: x["movement"]["obligation"]) if c == "india" else (lambda x: x["asc_715"]["pbo"])
        mine = app._state[c]["results"]
        assert o(mine)["opening"] == pytest.approx(o(published)["opening"]) and o(mine)["closing"] < o(published)["closing"]
        from docx import Document
        text = " ".join(p.text for p in Document(io.BytesIO(app.output_file(c, "report")[1])).paragraphs)
        assert "are synthetic" not in text and "Acme Test Co" in text
        assert app._state[c]["sample_config"] == before
    finally:
        app.use_sample(c)
        app.value(c)
