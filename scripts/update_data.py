#!/usr/bin/env python3
"""
Fetch voting records for Alabama's members of Congress and compute stats.

Official / public sources only:
  - Current members:  unitedstates/congress-legislators (legislators-current.json)
  - House roll calls: Office of the Clerk  -> clerk.house.gov/evs/{year}/roll{NNN}.xml
  - Senate roll calls: U.S. Senate (LIS)   -> senate.gov/legislative/LIS/roll_call_votes/...
  - Bill titles + policy areas: Congress.gov API (needs CONGRESS_API_KEY env var)

Standard library only, so it runs on GitHub Actions and in Termux with no installs.
It is incremental: already-downloaded votes are kept in data/cache/, so after the
first (long) run, each nightly run only fetches new votes.
"""
import datetime as dt
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

# ---------------------------------------------------------------- settings
STATE = "AL"
START_YEAR = 2023
ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("DATA_DIR", ROOT / "data"))
CACHE = DATA / "cache"
API_KEY = os.environ.get("CONGRESS_API_KEY", "").strip()
DELAY = float(os.environ.get("FETCH_DELAY", "0.25"))      # seconds between requests
MAX_MISSES = 3                                              # consecutive missing roll calls = end of list
MAX_BILL_LOOKUPS = int(os.environ.get("MAX_BILL_LOOKUPS", "2500"))
UA = "AlabamaVotesSite/1.0 (public civic data project; GitHub Actions)"

LEGISLATORS_URL = "https://unitedstates.github.io/congress-legislators/legislators-current.json"
COMMITTEES_URL = "https://unitedstates.github.io/congress-legislators/committees-current.json"
MEMBERSHIP_URL = "https://unitedstates.github.io/congress-legislators/committee-membership-current.json"
SPONSORED_API = "https://api.congress.gov/v3/member/{id}/sponsored-legislation?format=json&limit=250&offset={off}&api_key={k}"
FEC_TOTALS_API = "https://api.open.fec.gov/v1/candidate/{id}/totals/?election_full=false&sort=-cycle&per_page=20&api_key={k}"
FEC_PAGE = "https://www.fec.gov/data/candidate/{id}/"
SITE_URL = os.environ.get("SITE_URL", "").rstrip("/")
EXECUTIVE_URL = "https://unitedstates.github.io/congress-legislators/executive.json"
LEGISLATORS_RAW = None
PHOTO_URL ="https://unitedstates.github.io/images/congress/225x275/{}.jpg"
HOUSE_XML = "https://clerk.house.gov/evs/{year}/roll{n:03d}.xml"
HOUSE_PAGE = "https://clerk.house.gov/Votes/{year}{n}"
SENATE_XML = "https://www.senate.gov/legislative/LIS/roll_call_votes/vote{c}{s}/vote_{c}_{s}_{n:05d}.xml"
SENATE_MENU = "https://www.senate.gov/legislative/LIS/roll_call_lists/vote_menu_{c}_{s}.xml"
SENATE_PAGE = "https://www.senate.gov/legislative/LIS/roll_call_votes/vote{c}{s}/vote_{c}_{s}_{n:05d}.htm"
BILL_API = "https://api.congress.gov/v3/bill/{c}/{t}/{n}?format=json&api_key={k}"
SUBJECTS_API = "https://api.congress.gov/v3/bill/{c}/{t}/{n}/subjects?format=json&limit=250&api_key={k}"
SUMMARIES_API = "https://api.congress.gov/v3/bill/{c}/{t}/{n}/summaries?format=json&limit=50&api_key={k}"
MAX_SUBJECT_LOOKUPS = int(os.environ.get("MAX_SUBJECT_LOOKUPS", "1200"))  # bills per run (2 requests each)
BROAD_BILL = 25   # bills tagged with this many subjects or more get a "covers many topics" flag

RECENT_COUNT = 150                                          # votes listed on the Recent Votes page
BILL_SLUGS = {
    "hr": "house-bill", "hres": "house-resolution", "hjres": "house-joint-resolution",
    "hconres": "house-concurrent-resolution", "s": "senate-bill", "sres": "senate-resolution",
    "sjres": "senate-joint-resolution", "sconres": "senate-concurrent-resolution",
}
BILL_LABELS = {
    "hr": "H.R.", "hres": "H.Res.", "hjres": "H.J.Res.", "hconres": "H.Con.Res.",
    "s": "S.", "sres": "S.Res.", "sjres": "S.J.Res.", "sconres": "S.Con.Res.",
}
VOTE_NORMALIZE = {"Aye": "Yea", "Yes": "Yea", "No": "Nay", "Guilty": "Yea", "Not Guilty": "Nay"}


def log(msg):
    print(msg, flush=True)


# ---------------------------------------------------------------- helpers
def fetch(url, retries=3):
    """Return response bytes, or None if the page doesn't exist (404).
    Never logs the URL (bill URLs contain the API key)."""
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read()
            time.sleep(DELAY)
            return body
        except urllib.error.HTTPError as e:
            if e.code == 404:
                time.sleep(DELAY)
                return None
            if e.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(5 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if attempt < retries - 1:
                time.sleep(5 * (attempt + 1))
                continue
            raise


def load_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(path, obj, compact=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    if compact:
        tmp.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    else:
        tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def congress_session(year):
    return (year - 1789) // 2 + 1, (1 if year % 2 else 2)


def parse_date(text, formats):
    text = (text or "").strip()
    for f in formats:
        try:
            return dt.datetime.strptime(text, f).date().isoformat()
        except ValueError:
            pass
    return None


def bill_key(congress, raw):
    """'H R 1234' / 'H.J.Res. 7' / 'S. 870' -> ('118-hr1234', 'H.R. 1234')"""
    raw = (raw or "").upper().strip()
    m = re.match(r"^([A-Z .]+?)\s*(\d+)$", raw)
    if not m or not congress:
        return None, None
    btype = re.sub(r"[^a-z]", "", m.group(1).lower())
    if btype not in BILL_LABELS:
        return None, None
    num = int(m.group(2))
    return f"{congress}-{btype}{num}", f"{BILL_LABELS[btype]} {num}"


def summarize(record, member_votes):
    """member_votes: list of (voter_id, party, state, position).
    Adds party majorities, party-unity flag, totals and Alabama positions."""
    tally = {"R": {"Yea": 0, "Nay": 0}, "D": {"Yea": 0, "Nay": 0}}
    yea = nay = 0
    al = {}
    for vid, party, state, pos in member_votes:
        if pos == "Yea":
            yea += 1
        elif pos == "Nay":
            nay += 1
        if party in tally and pos in ("Yea", "Nay"):
            tally[party][pos] += 1
        if state == STATE and vid:
            al[vid] = [party, pos]

    def majority(p):
        y, n = tally[p]["Yea"], tally[p]["Nay"]
        return "Yea" if y > n else "Nay" if n > y else None

    record["rm"] = majority("R")
    record["dm"] = majority("D")
    record["pu"] = 1 if (record["rm"] and record["dm"] and record["rm"] != record["dm"]) else 0
    record["tot"] = [yea, nay]
    record["al"] = al
    return record


# ---------------------------------------------------------------- House
def parse_house(xml_bytes, year, n):
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return None
    if root.tag != "rollcall-vote":
        return None
    md = root.find("vote-metadata")
    if md is None:
        return None
    g = lambda tag: (md.findtext(tag) or "").strip()
    congress = int(re.sub(r"\D", "", g("congress")) or 0) or congress_session(year)[0]
    session = int(re.sub(r"\D", "", g("session")) or 0) or congress_session(year)[1]
    bk, label = bill_key(congress, g("legis-num"))
    rec = {
        "id": f"h-{year}-{n}", "ch": "house", "y": year, "c": congress, "s": session, "n": n,
        "d": parse_date(g("action-date"), ["%d-%b-%Y", "%m/%d/%Y"]),
        "q": g("vote-question"), "t": g("vote-desc"),
        "b": label, "bk": bk, "r": g("vote-result"),
        "u": HOUSE_PAGE.format(year=year, n=n),
    }
    if not bk and re.search(r"speaker", rec["q"], re.I):
        rec["tp"] = "Procedural"
    votes = []
    for rv in root.iter("recorded-vote"):
        leg = rv.find("legislator")
        if leg is None:
            continue
        pos = (rv.findtext("vote") or "").strip()
        votes.append((leg.get("name-id"), leg.get("party"), leg.get("state"),
                      VOTE_NORMALIZE.get(pos, pos)))
    return summarize(rec, votes)


class BadResponse(Exception):
    """The server answered, but not with a valid vote record (e.g. a 'slow down' page). Retry later."""


def fetch_vote(url, parser, year, n, attempts=3):
    """Return a parsed vote, None if it truly doesn't exist (404), or raise BadResponse."""
    for i in range(attempts):
        body = fetch(url)
        if body is None:
            return None
        rec = parser(body, year, n)
        if rec is not None:
            return rec
        if i < attempts - 1:
            time.sleep(15 * (i + 1))   # back off, then try again
    raise BadResponse(f"no valid vote record after {attempts} tries")


def fetch_house(year, n):
    return fetch_vote(HOUSE_XML.format(year=year, n=n), parse_house, year, n)


# ---------------------------------------------------------------- Senate
def parse_senate(xml_bytes, year, n):
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return None
    if root.tag != "roll_call_vote":
        return None
    g = lambda path: (root.findtext(path) or "").strip()
    c, s = congress_session(year)
    congress = int(g("congress") or c)
    session = int(g("session") or s)
    doc_type = g("document/document_type")
    doc_num = g("document/document_number")
    doc_congress = int(g("document/document_congress") or congress)
    bk, label = bill_key(doc_congress, f"{doc_type} {doc_num}")
    rec = {
        "id": f"s-{year}-{n}", "ch": "senate", "y": year, "c": congress, "s": session, "n": n,
        "d": parse_date(g("vote_date"), ["%B %d, %Y, %I:%M %p", "%B %d, %Y"]),
        "q": g("question") or g("vote_question_text"),
        "t": g("vote_title") or g("document/document_title"),
        "b": label, "bk": bk, "r": g("vote_result"),
        "u": SENATE_PAGE.format(c=congress, s=session, n=n),
    }
    if doc_type.upper().startswith("PN"):
        rec["tp"] = "Nominations"
        rec["b"] = f"PN {doc_num}".strip()
    elif doc_type.upper().startswith("TREATY"):
        rec["tp"] = "Treaties"
    votes = []
    for m in root.findall("members/member"):
        pos = (m.findtext("vote_cast") or "").strip()
        votes.append(((m.findtext("lis_member_id") or "").strip(), (m.findtext("party") or "").strip(),
                      (m.findtext("state") or "").strip(), VOTE_NORMALIZE.get(pos, pos)))
    return summarize(rec, votes)


def fetch_senate(year, n):
    c, s = congress_session(year)
    return fetch_vote(SENATE_XML.format(c=c, s=s, n=n), parse_senate, year, n)


def senate_vote_count(year):
    """Highest roll call number in the Senate's official vote list for that year's session, or None."""
    c, s = congress_session(year)
    try:
        body = fetch(SENATE_MENU.format(c=c, s=s))
        if not body:
            return None
        root = ET.fromstring(body)
        nums = [int(x.text) for x in root.iter("vote_number") if (x.text or "").strip().isdigit()]
        return max(nums) if nums else None
    except Exception as e:
        log(f"  Senate {year}: couldn't read official vote list ({type(e).__name__}); counting until the end instead")
        return None


# ---------------------------------------------------------------- incremental update
def update_chamber(name, fetcher, cache_path, count_fn=None):
    """Download new roll calls. Votes that fail (server hiccups) go on a retry list for the next run,
    so one bad response never stops the rest from downloading."""
    votes = load_json(cache_path, [])
    have = {v["id"] for v in votes}
    pending_path = CACHE / f"pending-{name.lower()}.json"
    pending = {tuple(k.split(":")[:2]): v for k, v in load_json(pending_path, {}).items()}  # (year, n) -> tries
    pending = {(int(y), int(n)): t for (y, n), t in pending.items()}

    def add(rec):
        if rec["id"] not in have:
            votes.append(rec)
            have.add(rec["id"])
            return 1
        return 0

    # 1. retry anything that failed before
    for (year, n), tries in sorted(pending.items()):
        try:
            rec = fetcher(year, n)
        except Exception:
            rec = False
        if rec:
            add(rec)
            del pending[(year, n)]
        elif tries + 1 >= 7:
            log(f"  {name} {year} roll {n}: gave up after 7 nights (check the official record)")
            del pending[(year, n)]
        else:
            pending[(year, n)] = tries + 1

    last = {}
    for v in votes:
        last[v["y"]] = max(last.get(v["y"], 0), v["n"])
    this_year = dt.date.today().year
    for year in range(START_YEAR, this_year + 1):
        n = last.get(year, 0) + 1
        official_max = count_fn(year) if count_fn else None
        added = misses = errors = 0
        while True:
            if official_max is not None:
                if n > official_max:
                    break
            elif misses >= MAX_MISSES:
                break
            if errors >= 5:
                log(f"  {name} {year}: server not responding properly; will continue next run")
                break
            try:
                rec = fetcher(year, n)
            except Exception as e:
                log(f"  {name} {year} roll {n}: will retry next run ({type(e).__name__})")
                pending.setdefault((year, n), 0)
                errors += 1
                n += 1
                continue
            errors = 0
            if rec is None:
                misses += 1
                if official_max is not None:      # listed officially but not posted yet: retry later
                    pending.setdefault((year, n), 0)
            else:
                misses = 0
                added += add(rec)
                if added and added % 100 == 0:
                    log(f"  {name} {year}: {added} new so far...")
                    save_json(cache_path, votes)
            n += 1
        log(f"{name} {year}: {added} new votes" + (f" (official count: {official_max})" if official_max else ""))
        if added:
            save_json(cache_path, votes)
    save_json(cache_path, votes)
    save_json(pending_path, {f"{y}:{n}": t for (y, n), t in pending.items()}, compact=False)
    if pending:
        log(f"{name}: {len(pending)} vote(s) queued to retry next run")
    return votes


def update_bills(bills, all_votes):
    if not API_KEY:
        log("No CONGRESS_API_KEY set - skipping bill topics (votes still update).")
        return
    needed = sorted({v["bk"] for v in all_votes if v.get("bk") and v["bk"] not in bills})
    log(f"Bill lookups needed: {len(needed)} (max {MAX_BILL_LOOKUPS} this run)")
    for i, key in enumerate(needed[:MAX_BILL_LOOKUPS], 1):
        congress, rest = key.split("-", 1)
        m = re.match(r"([a-z]+)(\d+)$", rest)
        try:
            raw = fetch(BILL_API.format(c=congress, t=m.group(1), n=m.group(2), k=API_KEY))
        except urllib.error.HTTPError as e:
            log(f"  bill lookups stopped: HTTP {e.code}" + (" (check your API key)" if e.code == 403 else ""))
            break
        except Exception as e:
            log(f"  bill {key}: {type(e).__name__}")
            continue
        if raw is None:
            bills[key] = {"t": None, "p": None}
            continue
        try:
            b = json.loads(raw).get("bill", {}) or {}
        except json.JSONDecodeError:
            continue
        bills[key] = {"t": b.get("title"), "p": (b.get("policyArea") or {}).get("name")}
        if i % 200 == 0:
            log(f"  {i} bills looked up...")
            save_json(CACHE / "bills.json", bills)


def _strip_html(text):
    import html
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def update_subjects(bills, all_votes):
    """Official CRS legislative subjects + latest CRS summary for bills that got a recorded vote.
    Capped per run so the API's hourly limit is never hit; the rest fill in on following nights.
    Bills with no subjects yet are re-checked weekly (CRS tags new bills with a delay)."""
    if not API_KEY:
        return
    today = dt.date.today()
    week_ago = (today - dt.timedelta(days=7)).isoformat()
    voted = sorted({v["bk"] for v in all_votes if v.get("bk")}, reverse=True)  # newest Congress first
    todo = [k for k in voted if k in bills and (
        "s" not in bills[k] or (not bills[k]["s"] and (bills[k].get("sAt") or "") < week_ago))]
    log(f"Subject/summary lookups needed: {len(todo)} (max {MAX_SUBJECT_LOOKUPS} this run)")
    for i, key in enumerate(todo[:MAX_SUBJECT_LOOKUPS], 1):
        congress, rest = key.split("-", 1)
        m = re.match(r"([a-z]+)(\d+)$", rest)
        args = dict(c=congress, t=m.group(1), n=m.group(2), k=API_KEY)
        try:
            raw_s = fetch(SUBJECTS_API.format(**args))
            raw_m = fetch(SUMMARIES_API.format(**args))
        except urllib.error.HTTPError as e:
            log(f"  subject lookups stopped: HTTP {e.code} (will continue next run)")
            break
        except Exception as e:
            log(f"  subjects {key}: {type(e).__name__}")
            continue
        subjects, summary = [], None
        if raw_s:
            try:
                sj = json.loads(raw_s).get("subjects", {}) or {}
                subjects = sorted({x.get("name") for x in sj.get("legislativeSubjects", []) or [] if x.get("name")})
            except json.JSONDecodeError:
                pass
        if raw_m:
            try:
                sums = json.loads(raw_m).get("summaries", []) or []
                if sums:
                    latest = max(sums, key=lambda x: (x.get("actionDate") or "", x.get("updateDate") or ""))
                    text = _strip_html(latest.get("text"))
                    summary = {"text": text[:900] + ("…" if len(text) > 900 else ""),
                               "version": latest.get("actionDesc"), "date": latest.get("actionDate")}
            except json.JSONDecodeError:
                pass
        bills[key]["s"] = subjects
        bills[key]["sum"] = summary
        bills[key]["sAt"] = today.isoformat()
        if i % 200 == 0:
            log(f"  {i} bills tagged...")
            save_json(CACHE / "bills.json", bills)


FINAL_PATTERNS = re.compile(
    r"passage|suspend the rules and (pass|agree)|conference report|concur|objections of the president|veto"
    r"|^on the (bill|joint resolution|concurrent resolution|resolution)\b|agreeing to the resolution", re.I)


def is_final(v, title):
    """Final up-or-down vote on the measure itself (not a procedural step or an amendment)."""
    q = v.get("q") or ""
    if re.search(r"providing for consideration", title or "", re.I):
        return False  # a 'rule' for debating other bills
    if re.search(r"concur|conference report|objections of the president|suspend the rules and (pass|agree|concur)", q, re.I):
        return True   # accepting the other chamber's version / final compromise / veto override
    if re.search(r"amendment|cloture|proceed|previous question|recommit|table|quorum|adjourn", q, re.I):
        return False
    if re.search(r"providing for consideration", title or "", re.I):
        return False  # a 'rule' for debating other bills
    return bool(FINAL_PATTERNS.search(q))


def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:80]


def build_issues(members, house, senate, bills):
    """data/issues-index.json + one file per official CRS subject: bills, summaries and how Alabama voted."""
    import shutil
    vote_to_member = {(m["chamber"], m["voteId"]): m["id"] for m in members if m["voteId"]}
    by_bill = {}
    for v in house + senate:
        bk = v.get("bk")
        info = bills.get(bk or "") or {}
        if not bk or not info.get("s"):
            continue
        title = title_for(v, bills)
        al = {}
        for vid, (party, pos) in v["al"].items():
            mid = vote_to_member.get((v["ch"], vid))
            if mid:
                al[mid] = pos
        by_bill.setdefault(bk, []).append({
            "d": v["d"], "ch": v["ch"], "n": v["n"], "y": v["y"], "q": v["q"], "r": v["r"], "u": v["u"],
            "tot": v["tot"], "rm": v["rm"], "dm": v["dm"], "al": al, "fin": 1 if is_final(v, title) else 0,
            "vt": v.get("t") or "",
        })
    subjects = {}
    for bk, votes in by_bill.items():
        info = bills[bk]
        votes.sort(key=lambda x: (x["d"] or "", x["n"]), reverse=True)
        label = None
        m = re.match(r"(\d+)-([a-z]+)(\d+)$", bk)
        if m:
            label = f"{BILL_LABELS.get(m.group(2), m.group(2))} {m.group(3)}"
        entry = {
            "bk": bk, "b": label, "bl": bill_link(bk), "c": int(bk.split("-")[0]),
            "t": info.get("t") or (votes[0]["vt"] if votes else ""),
            "sum": info.get("sum"), "nsub": len(info["s"]), "votes": votes,
            "last": votes[0]["d"] if votes else None,
        }
        for subj in info["s"]:
            subjects.setdefault(subj, []).append(entry)
    out_dir = DATA / "issues"
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    index = []
    for subj, entries in subjects.items():
        entries.sort(key=lambda e: e["last"] or "", reverse=True)
        slug = slugify(subj)
        save_json(out_dir / f"{slug}.json", {"name": subj, "bills": entries})
        index.append({
            "name": subj, "slug": slug, "bills": len(entries),
            "votes": sum(len(e["votes"]) for e in entries),
            "finals": sum(1 for e in entries for x in e["votes"] if x["fin"]),
        })
    index.sort(key=lambda x: x["name"].lower())
    save_json(DATA / "issues-index.json", {"broad": BROAD_BILL, "subjects": index})
    log(f"Issues: {len(index)} official topics across {len(by_bill)} voted-on bills.")


def bill_link(bk):
    """'118-hr1234' -> Congress.gov bill page."""
    if not bk:
        return None
    congress, rest = bk.split("-", 1)
    m = re.match(r"([a-z]+)(\d+)$", rest)
    if not m or m.group(1) not in BILL_SLUGS:
        return None
    c = int(congress)
    suffix = "th" if 10 <= c % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(c % 10, "th")
    return f"https://www.congress.gov/bill/{c}{suffix}-congress/{BILL_SLUGS[m.group(1)]}/{m.group(2)}"


def title_for(v, bills):
    return v.get("t") or (bills.get(v.get("bk") or "", {}) or {}).get("t") or ""


def topic_for(v, bills):
    if v.get("tp"):
        return v["tp"]
    if v.get("bk"):
        info = bills.get(v["bk"])
        if info and info.get("p"):
            return info["p"]
        return "Not yet categorized" if not info else "Other"
    return "Procedural"


# ---------------------------------------------------------------- members + stats
def load_members():
    global LEGISLATORS_RAW
    raw = json.loads(fetch(LEGISLATORS_URL))
    LEGISLATORS_RAW = raw
    members = []
    for p in raw:
        t = p["terms"][-1]
        if t.get("state") != STATE:
            continue
        ids, nm = p["id"], p["name"]
        chamber = "senate" if t["type"] == "sen" else "house"
        party = t.get("party", "")
        members.append({
            "id": ids["bioguide"],
            "voteId": ids["bioguide"] if chamber == "house" else ids.get("lis"),
            "name": nm.get("official_full") or f"{nm.get('first', '')} {nm.get('last', '')}".strip(),
            "last": nm.get("last", ""),
            "chamber": chamber,
            "district": t.get("district") if chamber == "house" else None,
            "party": party,
            "partyLetter": {"Republican": "R", "Democrat": "D"}.get(party, party[:1]),
            "termStart": t.get("start"), "termEnd": t.get("end"),
            "website": t.get("url"),
            "photo": PHOTO_URL.format(ids["bioguide"]),
            "contact": {
                "phone": t.get("phone"), "address": t.get("address"),
                "contactForm": t.get("contact_form"),
            },
            "fec": ids.get("fec") or [],
        })
    members.sort(key=lambda m: (m["chamber"] != "senate", m["district"] or 0, m["last"]))
    return members


# ---------------------------------------------------------------- committees
def load_committees(member_ids):
    """Committee + subcommittee assignments for the given bioguide IDs."""
    comms = json.loads(fetch(COMMITTEES_URL))
    membership = json.loads(fetch(MEMBERSHIP_URL))
    names = {}
    for c in comms:
        names[c["thomas_id"]] = (c.get("name", c["thomas_id"]), None)
        for sc in c.get("subcommittees", []) or []:
            names[c["thomas_id"] + sc["thomas_id"]] = (sc.get("name", ""), c["thomas_id"])
    out = {}
    for mid in member_ids:
        tops, subs = {}, []
        for cid, roster in membership.items():
            for row in roster:
                if row.get("bioguide") != mid:
                    continue
                name, parent = names.get(cid, (cid, None))
                entry = {"name": name, "title": row.get("title")}
                if parent:
                    subs.append((parent, entry))
                else:
                    tops[cid] = {**entry, "subs": []}
        for parent, entry in subs:
            if parent in tops:
                tops[parent]["subs"].append(entry)
            else:
                pname = names.get(parent, (parent, None))[0]
                tops.setdefault(parent, {"name": pname, "title": None, "subs": []})["subs"].append(entry)
        out[mid] = sorted(tops.values(), key=lambda c: (c["title"] is None, c["name"]))
    return out


# ---------------------------------------------------------------- sponsored bills
def load_sponsored(bioguide):
    items = []
    for off in (0, 250, 500):
        raw = fetch(SPONSORED_API.format(id=bioguide, off=off, k=API_KEY))
        if raw is None:
            break
        batch = json.loads(raw).get("sponsoredLegislation", []) or []
        items += batch
        if len(batch) < 250:
            break
    out = []
    for it in items:
        if not it.get("type") or not it.get("number"):
            continue  # amendments have no bill type
        c = int(it.get("congress") or 0)
        if c < congress_session(START_YEAR)[0]:
            continue
        btype = it["type"].lower().replace(".", "")
        bk = f"{c}-{btype}{it['number']}"
        la = it.get("latestAction") or {}
        text = la.get("text") or ""
        out.append({
            "b": f"{BILL_LABELS.get(btype, it['type'])} {it['number']}", "bl": bill_link(bk),
            "t": it.get("title"), "d": it.get("introducedDate"),
            "tp": (it.get("policyArea") or {}).get("name") or "Not yet categorized",
            "la": text, "lad": la.get("actionDate"),
            "law": 1 if re.search(r"became (public|private) law", text, re.I) else 0,
        })
    out.sort(key=lambda r: r["d"] or "", reverse=True)
    return out


# ---------------------------------------------------------------- campaign money (FEC)
def load_fec(m):
    prefix = "S" if m["chamber"] == "senate" else "H"
    best = None
    for cid in m.get("fec", []):
        if not cid.startswith(prefix):
            continue
        raw = fetch(FEC_TOTALS_API.format(id=cid, k=API_KEY))
        if raw is None:
            continue
        # Two-year reporting periods; keep the newest one that has money in it (don't trust result order)
        for r in json.loads(raw).get("results", []) or []:
            cycle = r.get("cycle") or 0
            if (r.get("receipts") or 0) > 0 and (not best or cycle > (best["cycle"] or 0)):
                best = {"cycle": cycle or None, "candidateId": cid, "raw": r}
    if not best:
        return None
    r = best["raw"]
    num = lambda k: round(float(r.get(k) or 0), 2)
    receipts = num("receipts")
    sources = [
        ["Individual donors", num("individual_contributions")],
        ["PACs and other committees", num("other_political_committee_contributions")],
        ["Party committees", num("political_party_committee_contributions")],
        ["Candidate's own money", num("candidate_contribution")],
    ]
    other = round(receipts - sum(v for _, v in sources), 2)
    if other > 0:
        sources.append(["Other (transfers, loans, refunds, etc.)", other])
    return {
        "cycle": best["cycle"], "candidateId": best["candidateId"],
        "fecUrl": FEC_PAGE.format(id=best["candidateId"]),
        "raised": receipts, "spent": num("disbursements"),
        "cash": num("last_cash_on_hand_end_period"),
        "from": (r.get("coverage_start_date") or "")[:10] or None,
        "to": (r.get("coverage_end_date") or "")[:10] or None,
        "sources": sources,
    }



# ---------------------------------------------------------------- leadership chart
LEADER_ROLES = {   # key: (chamber, words that must all appear in the title, words that must not)
    "speaker": ("house", ["speaker"], ["pro tempore"]),
    "majorityLeader": ("both", ["majority", "leader"], ["deputy", "assistant"]),
    "minorityLeader": ("both", ["minority", "leader"], ["deputy", "assistant"]),
    "majorityWhip": ("both", ["majority", "whip"], ["deputy", "chief", "assistant"]),
    "minorityWhip": ("both", ["minority", "whip"], ["deputy", "chief", "assistant"]),
    "proTempore": ("senate", ["pro tempore"], ["emeritus"]),
}


def _active(term, today):
    return (term.get("start") or "0000") <= today and (not term.get("end") or term["end"] >= today)


def _person(p, t=None):
    t = t or p["terms"][-1]
    party = t.get("party", "")
    return {
        "id": p["id"]["bioguide"],
        "name": p["name"].get("official_full") or f"{p['name'].get('first', '')} {p['name'].get('last', '')}".strip(),
        "party": {"Republican": "R", "Democrat": "D"}.get(party, party[:1]),
        "state": t.get("state"),
        "al": t.get("state") == STATE,
    }


def build_leadership():
    """Who leads each chamber, from congress-legislators. Falls back to the last good copy."""
    today = dt.date.today().isoformat()
    raw = LEGISLATORS_RAW
    if raw is None:
        raise RuntimeError("member list not loaded")
    by_id = {p["id"]["bioguide"]: p for p in raw}

    # party counts per chamber
    counts = {"house": {}, "senate": {}}
    for p in raw:
        t = p["terms"][-1]
        ch = "senate" if t["type"] == "sen" else "house"
        if ch == "house" and t.get("state") in ("DC", "PR", "GU", "VI", "AS", "MP"):
            continue  # non-voting delegates
        letter = {"Republican": "R", "Democrat": "D"}.get(t.get("party", ""), "I")
        counts[ch][letter] = counts[ch].get(letter, 0) + 1

    # leadership titles
    leaders = {"house": {}, "senate": {}}
    for p in raw:
        for role in p.get("leadership_roles", []) or []:
            if not _active(role, today):
                continue
            title = (role.get("title") or "").lower()
            ch = (role.get("chamber") or "").lower()
            for key, (want_ch, must, never) in LEADER_ROLES.items():
                chambers = ["house", "senate"] if want_ch == "both" else [want_ch]
                if ch in chambers and all(w in title for w in must) and not any(w in title for w in never):
                    leaders[ch].setdefault(key, {**_person(p), "title": role.get("title")})

    # Vice President (President of the Senate)
    try:
        for e in json.loads(fetch(EXECUTIVE_URL)):
            for t in e.get("terms", []):
                if t.get("type") == "viceprez" and _active(t, today):
                    leaders["senate"]["vicePresident"] = {
                        "name": f"{e['name'].get('first', '')} {e['name'].get('last', '')}".strip(),
                        "party": {"Republican": "R", "Democrat": "D"}.get(t.get("party", ""), (t.get("party") or "")[:1]),
                        "state": None, "id": None, "al": False, "title": "Vice President",
                    }
    except Exception as e:
        log(f"Vice President lookup failed ({type(e).__name__})")

    # committee chairs and ranking members (full committees only)
    comms = json.loads(fetch(COMMITTEES_URL))
    membership = json.loads(fetch(MEMBERSHIP_URL))
    committees = {"house": [], "senate": [], "joint": []}
    for c in comms:
        cid = c["thomas_id"]
        ch = (c.get("type") or "").lower()
        if ch not in committees:
            continue
        chair = ranking = None
        for row in membership.get(cid, []) or []:
            title = (row.get("title") or "").lower()
            p = by_id.get(row.get("bioguide"))
            if not p:
                continue
            if title in ("chair", "chairman", "chairwoman") and not chair:
                chair = _person(p)
            elif title == "ranking member" and not ranking:
                ranking = _person(p)
        committees[ch].append({"name": c.get("name", cid), "chair": chair, "ranking": ranking})
    for ch in committees:
        committees[ch].sort(key=lambda x: x["name"])

    return {
        "asOf": today, "counts": counts, "leaders": leaders, "committees": committees,
        "sources": {
            "data": "https://github.com/unitedstates/congress-legislators",
            "house": "https://clerk.house.gov/Members/ViewLeadership",
            "senate": "https://www.senate.gov/senators/leadership.htm",
        },
    }


def refresh_leadership():
    path = DATA / "leadership.json"
    try:
        data = build_leadership()
        save_json(path, data, compact=False)
        log("Leadership chart updated.")
    except Exception as e:
        log(f"Leadership chart: kept last copy ({type(e).__name__}: {e})")

def refresh_member_extras(members):
    """Committees, sponsored bills and FEC totals. Each falls back to the last good copy."""
    extras = load_json(CACHE / "extras.json", {})
    try:
        comm = load_committees([m["id"] for m in members])
        for mid, rows in comm.items():
            extras.setdefault(mid, {})["committees"] = rows
        log("Committees updated.")
    except Exception as e:
        log(f"Committees: kept last copy ({type(e).__name__})")
    if not API_KEY:
        log("No API key - skipping sponsored bills and campaign money.")
    else:
        for m in members:
            ex = extras.setdefault(m["id"], {})
            try:
                ex["sponsored"] = load_sponsored(m["id"])
            except Exception as e:
                log(f"  sponsored bills for {m['name']}: kept last copy ({type(e).__name__})")
            try:
                ex["money"] = load_fec(m)
            except Exception as e:
                log(f"  FEC for {m['name']}: kept last copy ({type(e).__name__})")
        log("Sponsored bills and campaign money updated.")
    save_json(CACHE / "extras.json", extras)
    return extras


def compute_agreement(members, by_chamber):
    """How often each pair of same-chamber Alabama members cast the same Yea/Nay."""
    result = {m["id"]: [] for m in members}
    for chamber, votes in by_chamber.items():
        ms = [m for m in members if m["chamber"] == chamber and m["voteId"]]
        for a in ms:
            for b in ms:
                if a is b:
                    continue
                both = same = 0
                for v in votes:
                    pa, pb = v["al"].get(a["voteId"]), v["al"].get(b["voteId"])
                    if pa and pb and pa[1] in ("Yea", "Nay") and pb[1] in ("Yea", "Nay"):
                        both += 1
                        same += pa[1] == pb[1]
                if both:
                    result[a["id"]].append({"id": b["id"], "pct": round(100 * same / both, 1), "n": both})
        for m in ms:
            result[m["id"]].sort(key=lambda x: -x["pct"])
    return result


def write_feed(recent, members):
    """RSS feed of the latest votes (for feed readers or a Discord bot)."""
    from email.utils import format_datetime
    from xml.sax.saxutils import escape
    names = {m["id"]: f"{m['last']} ({m['partyLetter']})" for m in members}
    items = []
    for r in recent[:50]:
        ch = "House" if r["ch"] == "house" else "Senate"
        title = f"{ch}: {r['b'] + ' - ' if r.get('b') else ''}{r['t'] or r['q']} ({r['r']})"
        al = "; ".join(f"{names.get(mid, mid)}: {pos}" for mid, pos in r["al"].items())
        desc = f"{r['q']}. Result: {r['r']} ({r['tot'][0]}-{r['tot'][1]})." + (f" Alabama: {al}." if al else "")
        when = dt.datetime.fromisoformat(r["d"] + "T12:00:00+00:00") if r.get("d") else dt.datetime.now(dt.timezone.utc)
        items.append(
            f"<item><title>{escape(title)}</title><link>{escape(r['u'])}</link>"
            f"<guid isPermaLink=\"true\">{escape(r['u'])}</guid><pubDate>{format_datetime(when)}</pubDate>"
            f"<description>{escape(desc)}</description></item>")
    link = (SITE_URL + "/recent.html") if SITE_URL else "https://clerk.house.gov/Votes"
    feed = ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
            "<title>Alabama in Congress: Recent votes</title>"
            f"<link>{escape(link)}</link>"
            "<description>Latest House and Senate roll-call votes and how Alabama's members voted.</description>"
            + "".join(items) + "</channel></rss>")
    (DATA / "feed.xml").write_text(feed, encoding="utf-8")


def build_outputs(members, house, senate, bills, extras):
    by_chamber = {"house": house, "senate": senate}
    agree = compute_agreement(members, by_chamber)
    member_dir = DATA / "members"
    member_dir.mkdir(parents=True, exist_ok=True)
    out_members = []
    for m in members:
        vid = m["voteId"]
        total = missed = cast = unity = with_party = 0
        topics, rows = {}, []
        for v in by_chamber[m["chamber"]]:
            entry = v["al"].get(vid) if vid else None
            if not entry:
                continue
            party, pos = entry
            total += 1
            topic = topic_for(v, bills)
            pm = v["rm"] if party == "R" else v["dm"] if party == "D" else None
            if pos == "Not Voting":
                missed += 1
            else:
                cast += 1
                topics[topic] = topics.get(topic, 0) + 1
                if v["pu"] and pos in ("Yea", "Nay") and pm:
                    unity += 1
                    with_party += pos == pm
            rows.append({
                "d": v["d"], "ch": v["ch"], "n": v["n"], "y": v["y"], "q": v["q"], "t": title_for(v, bills),
                "b": v.get("b"), "bl": bill_link(v.get("bk")), "r": v["r"], "u": v["u"], "tp": topic, "pos": pos,
                "pm": pm, "pu": v["pu"], "tot": v["tot"],
            })
        rows.sort(key=lambda r: (r["d"] or "", r["n"]), reverse=True)
        save_json(member_dir / f"{m['id']}.json", rows)
        stats = {
            "total": total, "cast": cast, "missed": missed,
            "missedPct": round(100 * missed / total, 1) if total else None,
            "partyVotes": unity, "withParty": with_party,
            "partyLinePct": round(100 * with_party / unity, 1) if unity else None,
            "firstVote": rows[-1]["d"] if rows else None,
            "lastVote": rows[0]["d"] if rows else None,
            "topics": dict(sorted(topics.items(), key=lambda kv: -kv[1])),
        }
        ex = extras.get(m["id"], {})
        sponsored = ex.get("sponsored") or []
        save_json(member_dir / f"{m['id']}-bills.json", sponsored)
        public = {k: v for k, v in m.items() if k != "fec"}
        out_members.append({
            **public, "stats": stats, "agree": agree.get(m["id"], []),
            "committees": ex.get("committees") or [],
            "money": ex.get("money"),
            "billCounts": {"sponsored": len(sponsored), "law": sum(b["law"] for b in sponsored)},
        })
    # Recent votes across both chambers, with how each current Alabama member voted
    vote_to_member = {(m["chamber"], m["voteId"]): m["id"] for m in members if m["voteId"]}
    recent = []
    for v in sorted(house + senate, key=lambda v: (v["d"] or "", v["ch"], v["n"]), reverse=True)[:RECENT_COUNT]:
        al = {}
        for vid, (party, pos) in v["al"].items():
            mid = vote_to_member.get((v["ch"], vid))
            if mid:
                al[mid] = pos
        recent.append({
            "d": v["d"], "ch": v["ch"], "n": v["n"], "y": v["y"], "q": v["q"], "t": title_for(v, bills),
            "b": v.get("b"), "bl": bill_link(v.get("bk")), "r": v["r"], "u": v["u"],
            "tp": topic_for(v, bills), "tot": v["tot"], "rm": v["rm"], "dm": v["dm"], "al": al,
        })
    save_json(DATA / "recent.json", recent)
    write_feed(recent, members)
    build_issues(members, house, senate, bills)

    meta = {
        "updated": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"),
        "since": START_YEAR,
        "houseVotes": len(house), "senateVotes": len(senate),
        "members": out_members,
    }
    save_json(DATA / "members.json", meta, compact=False)


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    log("Loading current Alabama delegation...")
    try:
        members = load_members()
        save_json(CACHE / "members-last.json", members, compact=False)
    except Exception as e:
        log(f"Could not load members ({type(e).__name__}); using last saved list.")
        members = load_json(CACHE / "members-last.json", [])
    log(f"  {len(members)} members")

    house = update_chamber("House", fetch_house, CACHE / "house.json")
    senate = update_chamber("Senate", fetch_senate, CACHE / "senate.json", senate_vote_count)

    bills = load_json(CACHE / "bills.json", {})
    update_bills(bills, house + senate)
    update_subjects(bills, house + senate)
    save_json(CACHE / "bills.json", bills)

    extras = refresh_member_extras(members)
    refresh_leadership()
    build_outputs(members, house, senate, bills, extras)
    log(f"Done. {len(house)} House + {len(senate)} Senate votes on file.")


if __name__ == "__main__":
    sys.exit(main())
