"""Data gate, tables, number check and sign-off."""
import json
import subprocess
import sys

import pandas as pd
import pytest

import run_agent as ra
from gratuity import explain, signoff


@pytest.fixture(scope="module")
def checked():
    return ra.run_checks(*ra.load())


def test_every_planted_error_is_found_and_nothing_else(checked):
    planted = pd.read_csv(ra.DATA / "answer_key/planted_errors.csv")
    found = checked[4]
    assert set(zip(found.check, found.emp_id)) == set(zip(planted.check, planted.emp_id))


def test_corrections_restore_the_clean_census(checked):
    clean = ra.dc.read_census(ra.DATA / "answer_key/members_2026-03-31_clean.csv").drop(columns="row")
    fixed = checked[3].drop(columns="row")
    pd.testing.assert_frame_equal(fixed.sort_values("emp_id").reset_index(drop=True),
                                  clean.sort_values("emp_id").reset_index(drop=True))


@pytest.mark.parametrize("k", range(17))
def test_each_missing_decision_blocks_the_valuation(monkeypatch, tmp_path, k):
    for f in ra.INPUTS:
        (tmp_path / f).write_bytes((ra.DATA / f).read_bytes())
    d = pd.read_csv(tmp_path / ra.INPUTS[4], dtype=str, keep_default_na=False)
    assert len(d) == 17
    d.drop(index=k).to_csv(tmp_path / ra.INPUTS[4], index=False)
    monkeypatch.setattr(ra, "DATA", tmp_path)
    monkeypatch.setattr(ra, "OUT", tmp_path / "out")
    with pytest.raises(SystemExit, match="Refused"):
        ra.cmd_value(None)
    assert not (tmp_path / "out" / "results.json").exists()


def test_tables_reconcile_and_explanation_is_traceable():
    r = ra.results()
    assert all(t["ok"] for t in r["tie_outs"])
    assert (r["data"]["queries"], r["data"]["queries_open"]) == (5, 4)   # one is on an excluded row
    text = " ".join(p for _, p in explain.explain(r))
    assert explain.untraced_numbers(text, r) == []
    assert explain.untraced_numbers(text + " The obligation is Rs 31.47 crore.", r) == ["31.47"]


def test_signature_goes_stale_when_inputs_change(tmp_path):
    f = tmp_path / "results.json"
    f.write_text("{}")
    assert signoff.status(tmp_path, [f])["status"] == "DRAFT"
    signoff.record(tmp_path, [f], "Test", "0", "APPROVED", "")
    assert signoff.status(tmp_path, [f])["status"] == "APPROVED"
    f.write_text('{"a": 1}')
    assert signoff.status(tmp_path, [f])["status"] == "STALE"


def test_signoff_cannot_be_scripted():
    p = subprocess.run([sys.executable, "run_agent.py", "signoff"], cwd=ra.BASE, input="x\n1\n\nI APPROVE THIS VALUATION\n",
                       capture_output=True, text=True)
    assert p.returncode != 0 and "typed by the actuary" in p.stderr
    assert not (ra.OUT / "signoff.json").exists()
