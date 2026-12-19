"""Read-only Zynt discovery. See https://app.getzynt.com/docs."""
import json
import re
from urllib import error, parse, request


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


HTTP = request.build_opener(NoRedirect())


def get(key, path, **params):
    url = "https://app.getzynt.com/api/v1/" + path
    if params:
        url += "?" + parse.urlencode(params)
    req = request.Request(url, headers={"Authorization": "Bearer " + key})
    try:
        with HTTP.open(req, timeout=20) as response:
            payload = json.load(response)
    except error.HTTPError as exc:
        raise SystemExit(f"Zynt HTTP {exc.code} on {path}. No retry attempted.") from None
    except (OSError, ValueError):
        raise SystemExit("Zynt connection or response error") from None
    if not isinstance(payload, dict):
        raise SystemExit("Unexpected Zynt response")
    return payload


def records(page, field):
    rows = page.get(field)
    if not isinstance(rows, list) or not all(isinstance(p, dict) for p in rows):
        raise SystemExit(f"Invalid Zynt {field} list")
    return rows


def identifier(record):
    value = record.get("id") or ""
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
        raise SystemExit("Invalid Zynt record ID")
    return value


def signals(key, search, scan):
    params = dict(limit=min(scan, 100), sort="highest-score", one_per_company="true")
    if search:
        params["search"] = search
    seen, cursors = set(), set()
    for _ in range(10):
        page = get(key, "signals", **params)
        for item in records(page, "data"):
            sid = identifier(item)
            if sid in seen:
                continue
            seen.add(sid)
            yield get(key, "signals/" + sid)
            if len(seen) >= scan:
                return
        cursor = page.get("next_cursor")
        if cursor is None:
            return
        if cursor in cursors:
            raise SystemExit("Zynt repeated a page cursor")
        cursors.add(cursor)
        params["cursor"] = cursor


def buyer(person, bucket):
    title = (person.get("title") or "").lower()
    if re.search(r"\b(student|intern|trainee|former|retired)\b", title):
        return False
    roles = {"Direct": r"operations|merchandis|pricing|\bcoo\b",
             "Partner": r"e-?commerce|operations",
             None: r"operations|revops|\bcoo\b"}
    return bool(re.search(roles[bucket] + r"|founder|owner|\bceo\b", title))


def subject_companies(title, companies):
    """Hold ambiguous multi-company signals before spending lookup credits."""
    if len(companies) <= 1:
        return companies
    def words(value):
        return re.sub(r"[^\w\s]", "", value.casefold()).split()
    headline = " " + " ".join(words(title or "")) + " "
    matches = []
    for company in companies:
        name = " ".join(words(company.get("name") or ""))
        name = re.sub(r" (?:sp z oo|ltd|inc|llc|corp|gmbh|plc)$", "", name)
        if name and f" {name} " in headline:
            matches.append(company)
    return matches if len(matches) == 1 else []


def preference(person):
    title = (person.get("title") or "").lower()
    if re.search(r"operations|revops|merchandis|pricing|e-?commerce|\bcoo\b", title):
        return 0
    return 1


def discover(key, search, scan, bucket, normalize):
    for signal in signals(key, search, scan):
        people = records(signal, "people")
        companies = records(signal, "companies")
        subjects = subject_companies(signal.get("title"), companies)
        if not subjects:
            yield {"signal_id": identifier(signal), "signal": signal.get("title"),
                   "source_url": signal.get("source_url"), "received_at": signal.get("received_at"),
                   "company_candidates": [c.get("name") for c in companies]}
            continue
        people.sort(key=preference)
        for company in subjects:
            name = (company.get("name") or "").strip()
            site = company.get("website_url") or ""
            host = parse.urlsplit(site if "://" in site else "//" + site).hostname
            row = dict(company=name, company_domain=host, signal_id=identifier(signal),
                       signal=" ".join(filter(None, [signal.get("title"), signal.get("summary")])),
                       source_url=signal.get("source_url"), received_at=signal.get("received_at"),
                       zynt_score=signal.get("score"))
            if not name or not host:
                yield row
                continue
            # Watchlist membership (is_target) does not establish employment.
            matches = [p for p in people if (p.get("company_name") or "").strip().casefold()
                       == name.casefold() and buyer(p, bucket)]
            best = next((p for p in matches if normalize(p.get("linkedin_url") or "")), None)
            row["employer_evidence"] = "signal employer" if best else None
            # A person attached to a single company signal can be checked against
            # its domain. Never guess which of several companies employs them.
            if not best and len(companies) == 1:
                best = next((p for p in people if not (p.get("company_name") or "").strip()
                             and buyer(p, bucket) and normalize(p.get("linkedin_url") or "")), None)
                if best:
                    row["employer_evidence"] = "unverified signal association"
            if not best:
                employees = get(key, f"companies/{identifier(company)}/employees", limit=100)
                staff = sorted(records(employees, "data"), key=preference)
                best = next((p for p in staff if buyer(p, bucket)
                             and normalize(p.get("linkedin_url") or "")), None)
                if best:
                    row["employer_evidence"] = "company employee list"
            if not best:
                best = next((p for p in matches if p.get("first_name") and p.get("last_name")), {})
                if best:
                    row["employer_evidence"] = "signal employer"
            row.update({field: best.get(field) for field in
                        ("linkedin_url", "first_name", "last_name", "title")})
            yield row
