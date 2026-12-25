"""Member-data checks. Nothing is valued until every BLOCK finding has a recorded decision.

BLOCK  the liability would be wrong or cannot be computed
QUERY  plausible but unusual; reported to the actuary, does not stop the run
"""
import numpy as np
import pandas as pd

from .valuation import YEAR, gratuity_wage, uncapped_benefit

PAY = ["basic", "da", "retaining_allowance", "hra", "conveyance", "employer_pf",
       "special_allowance"]
DATES = ["dob", "doj", "contract_end"]
COLUMNS = ["emp_id", "gender", "dob", "doj", "employment_type", "contract_end"] + PAY
TYPES = {"PERMANENT", "FIXED_TERM"}
ACTIONS = {"CORRECT", "ACCEPT", "EXCLUDE"}


def read_census(path, columns=COLUMNS):
    """Read as text so that bad values survive to be reported. `row` is the row in the file."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    missing = [c for c in columns if c not in df]
    if missing:
        raise ValueError(f"{path}: missing columns {missing}")
    df.insert(0, "row", np.arange(2, len(df) + 2))
    return df


def typed(raw):
    """Typed copy: unreadable dates and amounts become missing."""
    df = raw.copy()
    for c in DATES + (["exit_date"] if "exit_date" in df else []):
        df[c] = pd.to_datetime(df[c], format="%Y-%m-%d", errors="coerce")
    for c in PAY + (["gratuity_paid"] if "gratuity_paid" in df else []):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def check(raw, prior, exits, val_date, prior_date, retirement_age):
    """Compare the census with itself, last year's census and the exits list."""
    m, v, v0 = typed(raw), pd.Timestamp(val_date), pd.Timestamp(prior_date)
    found = []

    def flag(mask, check_name, severity, detail):
        for i in m.index[np.asarray(mask, bool)]:
            found.append((m.row[i], m.emp_id[i], check_name, severity,
                          detail(i) if callable(detail) else detail))

    flag(m.emp_id.str.strip() == "", "missing_id", "BLOCK", "No employee ID")
    flag(m.emp_id.duplicated() & (m.emp_id != ""), "duplicate_id", "BLOCK",
         "Employee ID already appears higher in the file")
    flag(m.dob.isna(), "bad_dob", "BLOCK", lambda i: f"Date of birth missing or invalid: '{raw.dob[i]}'")
    flag(m.doj.isna(), "bad_doj", "BLOCK", lambda i: f"Joining date missing or invalid: '{raw.doj[i]}'")
    flag(m.doj > v, "joined_after_valuation", "BLOCK", lambda i: f"Joined {m.doj[i]:%d %b %Y}")
    join_age = (m.doj - m.dob).dt.days / YEAR
    flag(join_age < 18, "joined_under_18", "BLOCK", lambda i: f"Age at joining {join_age[i]:.1f}")
    flag(~m.employment_type.isin(TYPES), "bad_employment_type", "BLOCK",
         lambda i: f"Unknown type '{m.employment_type[i]}'")
    bad_pay = m[PAY].isna() | (m[PAY] < 0)
    flag(bad_pay.any(axis=1), "bad_pay", "BLOCK", lambda i: "Unreadable or negative: " + ", ".join(
        f"{c}='{raw.at[i, c]}'" for c in PAY if bad_pay.at[i, c]))
    flag(m.basic == 0, "zero_basic", "BLOCK", "Basic pay is zero")
    ft = m.employment_type == "FIXED_TERM"
    flag(ft & m.contract_end.isna(), "no_contract_end", "BLOCK", "Fixed-term with no contract end date")
    flag(ft & (m.contract_end < v), "contract_ended", "BLOCK",
         lambda i: f"Contract ended {m.contract_end[i]:%d %b %Y} but member is still listed")

    age = (v - m.dob).dt.days / YEAR
    flag(age >= retirement_age, "past_retirement_age", "QUERY",
         lambda i: f"Age {age[i]:.1f}; benefit treated as payable now")
    same = m.duplicated(["dob", "doj", "gender", "basic"], keep="first") & ~m.emp_id.duplicated()
    flag(same & m.dob.notna() & m.doj.notna(), "possible_duplicate_person", "BLOCK",
         "Same birth date, joining date, gender and basic pay as another ID")

    p = typed(prior).drop_duplicates("emp_id").set_index("emp_id")
    old = p.reindex(m.emp_id).reset_index(drop=True).set_axis(m.index)
    known = m.emp_id.isin(p.index)
    for c, name in (("dob", "dob_changed"), ("doj", "doj_changed")):
        flag(known & m[c].notna() & (m[c] != old[c]), name, "BLOCK",
             lambda i, c=c: f"Was {old.at[i, c]:%d %b %Y} last year, now {m.at[i, c]:%d %b %Y}")
    ratio = m.basic / old.basic
    flag(known & (ratio >= 5), "pay_looks_annual", "BLOCK",
         lambda i: f"Basic is {ratio[i]:.1f} times last year; annual amount in a monthly field?")
    flag(known & (ratio >= 1.5) & (ratio < 5), "pay_jump", "QUERY",
         lambda i: f"Basic up {ratio[i] - 1:.0%} on last year")
    flag(known & (ratio < 0.9) & (m.basic > 0), "pay_drop", "QUERY",
         lambda i: f"Basic down {1 - ratio[i]:.0%} on last year")
    flag(~known & (m.doj <= v0), "missing_last_year", "QUERY",
         lambda i: f"Joined {m.doj[i]:%d %b %Y} but was not in last year's census")

    e = typed(exits)
    left = set(e.emp_id)
    flag(m.emp_id.isin(left), "left_but_listed", "BLOCK", "Also appears in the exits list")
    for emp in p.index.difference(m.emp_id).difference(list(left)):
        found.append((0, emp, "unexplained_leaver", "BLOCK",
                      "In last year's census, but in neither this year's census nor the exits list"))
    return pd.DataFrame(found, columns=["row", "emp_id", "check", "severity", "detail"])


def check_exits(exits, rules_before, rules_after, change_date):
    """Recalculate each gratuity payment under the law in force on the exit date."""
    e = typed(exits)
    service = ((e.exit_date - e.doj).dt.days.to_numpy(float) + 1) / YEAR
    fixed = (e.employment_type == "FIXED_TERM").to_numpy()
    due = np.zeros(len(e))
    for rules, when in ((rules_before, e.exit_date < pd.Timestamp(change_date)),
                        (rules_after, e.exit_date >= pd.Timestamp(change_date))):
        wage = gratuity_wage(e, rules["wage_basis"])
        for cause, is_cause in (("death", e.exit_reason == "DEATH"), ("other", e.exit_reason != "DEATH")):
            pay = np.minimum(uncapped_benefit(wage, service, cause, fixed, rules), rules["ceiling"])
            due = np.where(when & is_cause, pay, due)
    off = np.abs(e.gratuity_paid - due) > np.maximum(100, 0.01 * due)
    return pd.DataFrame([(e.row[i], e.emp_id[i], "payment_differs", "QUERY",
                          f"Paid Rs {e.gratuity_paid[i]:,.0f}; the rules give Rs {due[i]:,.0f}")
                         for i in e.index[off]], columns=["row", "emp_id", "check", "severity", "detail"])


def apply_decisions(raw, decisions, columns=COLUMNS):
    """Apply recorded corrections and exclusions to a census."""
    out, problems = raw.set_index("row"), []
    for d in decisions.itertuples():
        if d.action not in ACTIONS or not str(d.reason).strip() or not str(d.decided_by).strip():
            problems.append(f"{d.emp_id}/{d.check}: needs a valid action, a reason and a name")
            continue
        row = int(d.row)
        if d.action == "ACCEPT":
            continue
        if row not in raw.row.values or raw.loc[raw.row == row, "emp_id"].iat[0] != d.emp_id:
            problems.append(f"{d.emp_id}/{d.check}: row {row} does not hold this employee")
        elif d.action == "EXCLUDE":
            out = out.drop(index=row, errors="ignore")
        elif d.field not in columns:
            problems.append(f"{d.emp_id}/{d.check}: unknown field '{d.field}'")
        elif row in out.index:
            out.at[row, d.field] = d.value
    return out.reset_index(), problems


def unresolved(findings, decisions):
    """BLOCK findings left after corrections that nobody has explicitly accepted."""
    accepted = {(int(d.row), d.emp_id, d.check) for d in decisions.itertuples()
                if d.action == "ACCEPT"}
    block = findings[findings.severity == "BLOCK"]
    keep = [(r.row, r.emp_id, r.check) not in accepted for r in block.itertuples()]
    return block[keep] if len(block) else block
