"""Reads each official source. A reader returns findings, or raises if the page no longer looks as expected.

Kinds of finding
  correction  a figure in the settings differs from the official one for the same period
  next        official figures for the next valuation have been published
  market      bond yields have moved a long way since the valuation date
  reading     a new law, rule or FAQ that a person has to read
"""
import io
import json
import re
import textwrap
from datetime import date

import pandas as pd

MOLE = "https://www.labour.gov.in/cms/wp-json/post-page/post?id="
URL = {
    "mole_page": MOLE + "34378",
    "rbi": "https://www.rbi.org.in/",
    "iai": "https://actuariesindia.org/mortality-table",
    "pbgc": "https://www.pbgc.gov/prac/prem/premium-rates",
    "cola": "https://www.irs.gov/retirement-plans/cola-increases-for-dollar-limitations-on-benefits-and-contributions",
    "segment": "https://www.irs.gov/retirement-plans/pension-plan-funding-segment-rates",
    "spot": "https://www.irs.gov/retirement-plans/minimum-present-value-segment-rates",
    "hqm": "https://home.treasury.gov/data/treasury-coupon-issues-and-corporate-bond-yield-curve/corporate-bond-yield-curve",
    "register": "https://www.federalregister.gov/",
    "mole_human": "https://www.labour.gov.in/offerings/schemes-and-services/details/labour-codes-gzNzQzMtQWa",
}
HQM_FILE = "https://home.treasury.gov/system/files/226/hqmeom_{:02d}_{:02d}.xls"
REGISTER = ("https://www.federalregister.gov/api/v1/documents.json?conditions%5Bterm%5D=%22defined+benefit%22"
            "&conditions%5Btype%5D%5B%5D=RULE&conditions%5Btype%5D%5B%5D=PRORULE"
            "&conditions%5Bagencies%5D%5B%5D=internal-revenue-service&conditions%5Bagencies%5D%5B%5D=pension-benefit-guaranty-corporation"
            "&conditions%5Bpublication_date%5D%5Bgte%5D={}&order=newest&per_page=100"
            "&fields%5B%5D=document_number&fields%5B%5D=title&fields%5B%5D=type&fields%5B%5D=publication_date"
            "&fields%5B%5D=html_url&fields%5B%5D=abstract&fields%5B%5D=effective_on")
PLAN = "us_pension/config/plan.yaml"
INDIA = "config/assumptions.yaml"
CURVE = "us_pension/data/reference/hqm_spot_rates.csv"
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MOVED = 0.0025                                    # a quarter of a point


def finding(id, country, kind, title, detail, source, url, changes=(), effect_note=""):
    return {"id": re.sub(r"[^a-z0-9.+-]+", "-", id.lower()), "country": country, "kind": kind, "title": title, "detail": detail,
            "source": source, "url": url, "changes": list(changes), "effect": "", "effect_note": effect_note}


def change(file, path, old, new):
    return {"file": file, "path": path, "old": old, "new": new}


# ---------------------------------------------------------------- reading tables

def tables(html):
    out = []
    for t in pd.read_html(io.StringIO(html)):
        t.columns = [" ".join(dict.fromkeys(str(p) for p in (c if isinstance(c, tuple) else (c,)) if "Unnamed" not in str(p))) for c in t.columns]
        out.append(t)
    return out


def column(t, *words, without=()):
    hits = [c for c in t.columns if all(w.lower() in c.lower() for w in words) and not any(w.lower() in c.lower() for w in without)]
    if len(hits) != 1:
        raise ValueError(f"expected one column for {' / '.join(words)}, found {len(hits)}")
    return hits[0]


def number(x, low, high):
    """A figure from a page. Anything outside a believable range means the page was misread, so it stops there."""
    m = re.fullmatch(r"\$?\s*([\d,]+(?:\.\d+)?)\s*%?\*?", str(x).strip())
    if not m:
        raise ValueError(f"'{str(x)[:40]}' is not a number")
    v = float(m.group(1).replace(",", ""))
    if not low <= v <= high:
        raise ValueError(f"{v} is outside the believable range {low} to {high}")
    return int(v) if v == int(v) else v


def month(x):
    """'Dec-26', 'Jan-2026' or 'January 2026' as (2026, 1). None if it is something else."""
    m = re.fullmatch(r"([A-Za-z]{3})[a-z]*[-\s.]+(\d{2}|\d{4})", str(x).strip())
    if not m or m.group(1).lower() not in MONTHS:
        return None
    y = int(m.group(2))
    return (y + 2000 if y < 100 else y), MONTHS.index(m.group(1).lower()) + 1


def percent(x):
    return round(number(x, 0.1, 20) / 100, 6)


def differs(a, b):
    a, b = (v if isinstance(v, (list, tuple)) else [v] for v in (a, b))
    return len(a) != len(b) or any(abs(float(x) - float(y)) > 1e-9 for x, y in zip(a, b))


# ---------------------------------------------------------------- United States

def pbgc(get, us, **_):
    rows = {}
    for t in tables(get(URL["pbgc"])):
        if "plan years beginning in" in t.columns[0].lower() and any("per participant cap" in c.lower() for c in t.columns):
            flat = column(t, "single-employer", "flat-rate")
            var, cap = column(t, "per $1,000"), column(t, "per participant cap")
            for _, r in t.iterrows():
                y = re.match(r"20\d\d", str(r.iloc[0]))
                if y and int(y.group()) >= 2024:
                    rows[int(y.group())] = (number(r[flat], 50, 500), number(r[var], 10, 200), number(r[cap], 200, 3000))
            break
    year = us["dates"]["funding_valuation"].year
    if year not in rows:
        raise ValueError(f"no {year} premium rates found")
    keys = ["flat_rate", "variable_rate_per_1000", "variable_cap"]
    out = []
    for y, kind in ((year, "correction"), (year + 1, "next")):
        if y in rows:
            ch = [change(PLAN, ["pbgc", k], us["pbgc"][k], v) for k, v in zip(keys, rows[y]) if differs(us["pbgc"][k], v)]
            if ch:
                out.append(finding(f"pbgc-{y}-{'-'.join(map(str, rows[y]))}", "us", kind, f"PBGC premium rates for {y}",
                                   "Flat rate ${}, variable rate ${} per $1,000 of unfunded vested benefits, cap ${} per participant.".format(*rows[y]),
                                   "PBGC premium rates", URL["pbgc"], ch))
    return out


def limits(get, us, **_):
    comp, benefit = {}, {}
    for t in tables(get(URL["cola"])):
        for _, r in t.iterrows():
            into = {"annual compensation": comp, "defined benefit plan limit": benefit}.get(str(r.iloc[0]).strip().lower())
            if into is not None:
                into.update({int(c): number(r[c], 100000, 2000000) for c in t.columns[1:] if re.fullmatch(r"20\d\d", c)})
    if not comp or not benefit:
        raise ValueError("the compensation or benefit limit was not found")
    have, last = us["limits"]["compensation"], max(us["limits"]["compensation"])
    out = []
    wrong = [change(PLAN, ["limits", "compensation", y], have[y], v) for y, v in sorted(comp.items()) if y in have and differs(have[y], v)]
    year = us["dates"]["funding_valuation"].year
    key = f"annual_benefit_{year}"
    if year in benefit and differs(us["limits"][key], benefit[year]):
        wrong.append(change(PLAN, ["limits", key], us["limits"][key], benefit[year]))
    if wrong:
        out.append(finding("limits-fix-" + "-".join(f"{c['path'][-1]}.{c['new']}" for c in wrong), "us", "correction", "IRS pay and benefit limits differ",
                           "The IRS table shows different limits from the settings.", "IRS cost-of-living table", URL["cola"], wrong))
    for y in sorted(v for v in comp if v > last):
        out.append(finding(f"limits-{y}-{comp[y]}-{benefit.get(y)}", "us", "next", f"IRS pay and benefit limits for {y}",
                           f"Pay limit ${comp[y]:,}" + (f", yearly pension limit ${benefit[y]:,}." if y in benefit else "."),
                           "IRS cost-of-living table", URL["cola"], [change(PLAN, ["limits", "compensation", y], None, comp[y])],
                           "None on this valuation: a limit announced after the year end belongs to the next one."))
    return out


def segment_rates(get, us, **_):
    found = {}
    for t in tables(get(URL["segment"])):
        if any("applicable month" in c.lower() for c in t.columns) and any("post-arp" in c.lower() for c in t.columns):
            when = column(t, "applicable month")
            for _, r in t.iterrows():
                y, m = re.match(r"20\d\d", str(r.iloc[0])), month(r[when])
                if y and m == (int(y.group()), 1):
                    raw = [percent(r[column(t, "not adjusted", s)]) for s in ("first", "second", "third")]
                    adj = [percent(r[column(t, "post-arp", s)]) for s in ("first", "second", "third")]
                    found[int(y.group())] = (adj, raw)
    year = us["dates"]["funding_valuation"].year
    if year not in found:
        raise ValueError(f"no January {year} segment rates found")
    out = []
    for y, kind in ((year, "correction"), (year + 1, "next")):
        if y in found:
            ch = [change(PLAN, ["funding", k], us["funding"][k], v) for k, v in zip(("segment_rates", "segment_rates_unadjusted"), found[y])
                  if differs(us["funding"][k], v)]
            if ch:
                out.append(finding(f"segment-{y}-" + "-".join(f"{v * 1e4:.0f}" for v in sum(found[y], [])), "us", kind,
                                   f"IRS funding rates for plan years starting January {y}",
                                   "Rates used to work out the minimum contribution: " + ", ".join(f"{v:.2%}" for v in found[y][0]) + ".",
                                   "IRS funding segment rates", URL["segment"], ch))
    return out


def spot_rates(get, us, **_):
    found = {}
    for t in tables(get(URL["spot"])):
        if any("month/year" in c.lower() for c in t.columns):
            when = column(t, "month/year")
            for _, r in t.iterrows():
                if month(r[when]):
                    found.setdefault(month(r[when]), [percent(r[column(t, s)]) for s in ("first", "second", "third")])
    year = us["dates"]["closing"].year
    if (year, 12) not in found:
        raise ValueError(f"no December {year} rates found")
    out = []
    for y, kind in ((year, "correction"), (year + 1, "next")):
        v = found.get((y, 12))
        if v and differs(us["pbgc"]["segment_rates"], v):
            out.append(finding(f"spot-{y}-" + "-".join(f"{x * 1e4:.0f}" for x in v), "us", kind, f"IRS spot rates for December {y}",
                               "Rates used for the PBGC premium: " + ", ".join(f"{x:.2%}" for x in v) + ".",
                               "IRS minimum present value segment rates", URL["spot"], [change(PLAN, ["pbgc", "segment_rates"], us["pbgc"]["segment_rates"], v)]))
    return out


def read_curve(blob):
    """Treasury's monthly file as {(year, month): {maturity: rate}}."""
    t = pd.read_excel(io.BytesIO(blob), header=None)
    head = next(i for i in range(12) if str(t.iloc[i, 0]).strip().lower() == "maturity")
    years, names = t.iloc[head - 1].ffill(), t.iloc[head]
    body = t.iloc[head + 1:].dropna(subset=[0])
    out = {}
    for c in t.columns[1:]:
        m = month(f"{names[c]}-{int(years[c])}") if isinstance(names[c], str) and years[c] == years[c] else None
        v = pd.to_numeric(body[c], errors="coerce")
        if m and v.notna().all():
            if not v.between(0.1, 20).all():
                raise ValueError("a bond rate is outside the believable range")
            out[m] = dict(zip(body[0].astype(float), v.astype(float)))
    if not out:
        raise ValueError("no monthly curves found")
    return out


def bond_curve(get, us, curve, today, **_):
    closing = us["dates"]["closing"]
    curves = {}
    for y in range(closing.year, today.year + 1):               # Treasury keeps five years to a file: 2024-28, 2029-33
        first = 2024 + (y - 2024) // 5 * 5
        curves.update(read_curve(get(HQM_FILE.format(first % 100, (first + 4) % 100), binary=True)))
    now, mats = [float(v) for v in curve[str(closing)]], [float(m) for m in curve["maturity"]]

    def row(m):
        return [curves[m][x] for x in mats]
    if (closing.year, 12) not in curves:
        raise ValueError(f"no December {closing.year} curve found")
    out = []

    def add(m, kind, id, title, detail):
        out.append(finding(id, "us", kind, title, detail, "US Treasury corporate bond curve", URL["hqm"],
                           [{"file": CURVE, "column": str(closing), "values": row(m), "old": f"{len(mats)} rates", "new": f"{len(mats)} rates"}]))
    band = [i for i, x in enumerate(mats) if 5 <= x <= 20]

    def average(v):
        return sum(v[i] for i in band) / len(band) / 100
    if differs(now, row((closing.year, 12))):
        add((closing.year, 12), "correction", f"curve-fix-{closing.year}-{average(row((closing.year, 12))) * 1e6:.0f}",
            f"Treasury bond curve for December {closing.year} differs", "The published curve is not the one in the settings.")
    after = max(curves)
    if (closing.year + 1, 12) in curves:
        add((closing.year + 1, 12), "next", f"curve-{closing.year + 1}", f"Treasury bond curve for December {closing.year + 1}",
            "This is the discount curve for the next year-end valuation.")
    elif abs(average(row(after)) - average(now)) > MOVED:
        move = average(row(after)) - average(now)
        add(after, "market", f"us-market-{closing.year}-{int(move / MOVED):+d}", "Corporate bond yields have moved",
            f"Average for 5 to 20 years: {average(now):.2%} at {closing:%B %d, %Y}, {average(row(after)):.2%} at the end of {MONTHS[after[1] - 1].title()} {after[0]}.")
    return out


def register(get, watch, **_):
    since = watch["reviewed_through"]["us"]
    d = json.loads(get(REGISTER.format(since)))
    if "count" not in d:
        raise ValueError("the reply has no document count")
    out = []
    for x in d.get("results", []):
        if x["publication_date"] <= str(since) or any(w.lower() in x["title"].lower() for w in watch["us_skip_titles"]):
            continue
        when = f"{x['type']}, published {x['publication_date']}" + (f", in force {x['effective_on']}" if x.get("effective_on") else "")
        out.append(finding(f"fr-{x['document_number']}", "us", "reading", x["title"], f"{when}. {textwrap.shorten(x.get('abstract') or '', 400, placeholder=' ...')}",
                           "Federal Register (IRS and PBGC)", x["html_url"]))
    return out


def statutes(get, watch, **_):
    out = []
    for name, s in watch["law_sections"].items():
        laws = {(int(a), int(b)) for a, b in re.findall(r"Pub\. L\. (\d{2,3})[–-](\d+)", get(s["url"]))}
        if not laws:
            raise ValueError(f"no public laws cited in {name}")
        if max(laws) > tuple(s["latest"]):
            new = "Pub. L. {}-{}".format(*max(laws))
            out.append(finding(f"law-{name}-{new}", "us", "reading", f"{name} cites a new law", f"{new} now appears in the notes to this section, so it may have been amended.",
                               "US Code (Cornell copy)", s["url"]))
    return out


# ---------------------------------------------------------------- India

def labour_codes(get, watch, **_):
    """Codes, rules, notifications and FAQs on the ministry's Labour Codes page."""
    since = str(watch["reviewed_through"]["india"])
    sections = json.loads(get(URL["mole_page"]))["posts"]["acf_data"]["detailed_documents"]
    wanted = {}
    for s in sections:
        name = s.get("document_title") or "Others"
        if not any(w.lower() in name.lower() for w in watch["india_skip_sections"]):
            wanted.update({int(i): name for i in s.get("file") or []})
    if len(wanted) < 20:
        raise ValueError(f"only {len(wanted)} documents listed")
    ids, posts = sorted(wanted), []
    for i in range(0, len(ids), 40):
        got = json.loads(get(MOLE + ",".join(map(str, ids[i:i + 40]))))["posts"]
        posts += got if isinstance(got, list) else [got]
    if len(posts) < len(ids) * 0.9:
        raise ValueError(f"only {len(posts)} of {len(ids)} documents could be read")
    out = []
    for p in posts:
        files = [v for v in p["acf_data"].values() if isinstance(v, dict) and v.get("url")]
        when = max([p["post_date"][:10]] + [str(f.get("date", ""))[:10] for f in files])       # a replaced file counts as new
        if when > since and not any(w.lower() in p["post_title"].lower() for w in watch["india_skip_titles"]):
            out.append(finding(f"mole-{p['ID']}-{files[0]['ID'] if files else 0}", "india", "reading", p["post_title"],
                               f"Posted {when} under '{wanted.get(int(p['ID']), 'Others')}'.", "Labour Ministry, Labour Codes page",
                               files[0]["url"] if files else URL["mole_human"]))
    return out


def gsec(get, india, today, **_):
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>|&nbsp;", " ", get(URL["rbi"])))
    bonds = {int(y): number(r, 2, 15) / 100 for y, r in re.findall(r"\d+\.\d+% GS (20\d\d) : (\d+\.\d+)%", text)}
    near = min(bonds, key=lambda y: abs(y - today.year - 10), default=None)
    if near is None or abs(near - today.year - 10) > 2:
        raise ValueError("no ten-year government bond yield found")
    then, now, rate = india["gsec_yields"]["closing"][10], bonds[near], india["sets"]["closing"]["discount_rate"]
    if abs(now - then) <= MOVED:
        return []
    return [finding(f"india-market-{india['dates']['closing']}-{int((now - then) / MOVED):+d}", "india", "market", "Government bond yields have moved",
                    f"Ten-year yield: {then:.2%} at {india['dates']['closing']:%d %B %Y}, {now:.2%} now (bond maturing {near}).", "Reserve Bank of India", URL["rbi"],
                    [change(INDIA, ["sets", "closing", "discount_rate"], rate, round(rate + now - then, 4))])]


def assured_lives(get, **_):
    years = {int(y) for y in re.findall(r"Indian Assured Lives Mortality\s*\((\d{4})\s*-", re.sub(r"<[^>]+>|\s+", " ", get(URL["iai"])))}
    if 2012 not in years:
        raise ValueError("the 2012-14 table is no longer listed")
    return [finding(f"iai-{max(years)}", "india", "reading", f"New Indian mortality table ({max(years)})", "The valuation uses IALM 2012-14.",
                    "Institute of Actuaries of India", URL["iai"])] if max(years) > 2012 else []


READERS = {
    "Labour Ministry: codes, rules and FAQs": labour_codes, "Reserve Bank of India: bond yields": gsec,
    "Institute of Actuaries of India: mortality table": assured_lives,
    "PBGC: premium rates": pbgc, "IRS: pay and benefit limits": limits, "IRS: funding rates": segment_rates, "IRS: spot rates": spot_rates,
    "US Treasury: corporate bond curve": bond_curve, "Federal Register: IRS and PBGC rules": register, "US Code: pension sections": statutes,
}
BY_HAND = [
    ("India", "Gazette of India, for the gratuity ceiling and changes to the Code", "https://egazette.gov.in/"),
    ("India", "State rules under the Code on Social Security, for each State where staff work", "https://labour.gov.in/"),
    ("India", "Ind AS 19 and AS 15 (Ministry of Corporate Affairs and ICAI)", "https://www.mca.gov.in/"),
    ("India", "FBIL yield curve, for the discount rate", "https://www.fbil.org.in/"),
    ("US", "FASB updates to ASC 715", "https://www.fasb.org/"),
    ("US", "Society of Actuaries mortality tables and improvement scales", "https://www.soa.org/"),
    ("US", "IRS funding mortality tables and notices", "https://www.irs.gov/retirement-plans/pension-plan-mortality-tables"),
]


def quarter(today):
    return f"{today.year}-q{(today.month + 2) // 3}"


def by_hand(today: date):
    return finding(f"by-hand-{quarter(today)}", "both", "by_hand", "Sources to check by hand this quarter",
                   "These cannot be read reliably by a program.", "", "")
