"""Preview or enrich a short list of Zynt decision makers. No outbound actions."""
import argparse
import json
import os
import re
import zynt
from pathlib import Path
from urllib import request, error, parse

API = "https://app.bettercontact.rocks/api/v2/enrich_profile/lead"


def person_url(value):
    value = value.strip()
    u = parse.urlsplit(value if "://" in value else "https://" + value)
    if (u.scheme in ("https", "http") and
            re.fullmatch(r"(?:(?:www|[a-z]{2})\.)?linkedin\.com", u.netloc.lower()) and
            re.fullmatch(r"/in/[\w%.-]+/?", u.path)):
        return "https://www.linkedin.com" + u.path.rstrip("/")
    return ""


def domain(value):
    return value.strip().lower().removeprefix("www.")


def enrich(payload, key):
    req = request.Request(API, json.dumps(payload).encode(),
                          {"X-API-Key": key, "Content-Type": "application/json"})
    try:
        with zynt.HTTP.open(req, timeout=20) as response:
            result = json.load(response)
    except error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise SystemExit(f"BetterContact HTTP {exc.code}. Stopped without retrying.") from None
    except (OSError, ValueError):
        raise SystemExit("BetterContact connection or response error. Check prior rows before retrying.") from None
    if not isinstance(result, dict) or not result.get("success") or not isinstance(result.get("data"), dict):
        raise SystemExit("Unexpected BetterContact response")
    return result["data"]


def review_bucket(bucket, row, profile):
    """Return research gaps, never an outreach authorization."""
    role = (profile.get("contact_job_title") or "").lower()
    signal = row["signal"].lower()
    gaps = []
    if not row.get("source_url"):
        gaps.append("missing public evidence")
    if bucket == "Direct":
        if not re.search(r"operations|\bcoo\b|founder|owner", role):
            gaps.append("confirm pricing ownership")
        if not re.search(r"competitor|competitive", signal) or not re.search(r"pric|discount", signal):
            gaps.append("confirm competitor price checks")
        if not row.get("dtc_apparel_verified"):
            gaps.append("verify DTC apparel business")
    elif bucket == "Partner":
        if not re.search(r"e-?commerce|owner|founder|operations", role):
            gaps.append("confirm store ownership")
        for pattern, reason in [(r"part[ -]time", "part-time requirement"),
                                (r"virtual assistant|\bva\b", "VA posting"),
                                (r"\bai\b", "AI requirement"),
                                (r"ship|carrier|courier|delivery", "shipment workflow")]:
            if not re.search(pattern, signal):
                gaps.append(reason)
    return gaps


def main():
    parser = argparse.ArgumentParser()
    sources = parser.add_mutually_exclusive_group(required=True)
    sources.add_argument("input", nargs="?", type=Path, help="Normalized JSON input")
    sources.add_argument("--zynt", action="store_true", help="Read live Zynt signals")
    parser.add_argument("--search", help="Zynt signal search text")
    parser.add_argument("--scan", type=int, default=10, help="Maximum Zynt signals to inspect")
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--bucket", choices=["Direct", "Partner"], help="Check campaign-specific evidence")
    args = parser.parse_args()
    key = os.getenv("BETTERCONTACT_API_KEY")
    if args.live and not key:
        parser.error("Set BETTERCONTACT_API_KEY in the local environment first")
    if not 1 <= args.scan <= 200 or args.limit < 1:
        parser.error("Use --scan 1–200 and a positive --limit")
    if args.zynt:
        zkey = os.getenv("ZYNT_API_KEY")
        if not zkey:
            parser.error("Set ZYNT_API_KEY in the local environment first")
        rows = zynt.discover(zkey, args.search, args.scan, args.bucket, person_url)
    else:
        if args.search:
            parser.error("--search requires --zynt")
        rows = json.loads(args.input.read_text())
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            parser.error("Expected an array of objects")
    found = False
    seen_people, seen_domains = set(), set()
    for row in rows:
        found = True
        company = domain(row.get("company_domain") or "")
        url = person_url(row.get("linkedin_url") or "")
        first, last = [(row.get(k) or "").strip() for k in ("first_name", "last_name")]
        summary = {k: row.get(k) for k in ("company", "company_domain", "signal", "source_url", "signal_id", "title", "received_at", "zynt_score")}
        def emit(status, **extra):
            print(json.dumps(dict(summary, status=status, **extra), ensure_ascii=False), flush=True)

        if args.bucket:
            summary["bucket"] = args.bucket
        if any(row.get(k) for k in ("existing_customer", "competitor", "prior_outreach", "opt_out")):
            emit("excluded")
            continue
        if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", company) or not row.get("signal"):
            emit("needs_domain_or_signal")
            continue
        if not url and not (first and last):
            emit("needs_person")
            continue
        if args.zynt and args.bucket:
            gaps = review_bucket(args.bucket, row, {"contact_job_title": row.get("title")})
            # Profile data can help a reviewer verify industry after enrichment.
            if any(gap != "verify DTC apparel business" for gap in gaps):
                emit("research", gaps=gaps, linkedin_url=url)
                continue
        if url:
            payload = {"linkedin_url": url}
        else:
            payload = dict(first_name=first, last_name=last, company_domain=company)
        identity = url.casefold() or (first.casefold(), last.casefold(), company)
        if company in seen_domains or identity in seen_people:
            emit("duplicate")
            continue
        if len(seen_domains) >= args.limit:
            emit("over_limit")
            continue
        seen_domains.add(company)
        seen_people.add(identity)
        if not args.live:
            emit("preview", request=payload)
            continue
        if company.endswith((".example", ".invalid", ".test")):
            emit("fictional_input")
            continue
        data = enrich(payload, key)
        if data is None:
            emit("no_match")
            continue
        resolved = person_url(data.get("contact_linkedin_profile_url") or "")
        if domain(data.get("company_domain") or "") != company or not resolved or (
                url and url.casefold() != resolved.casefold()):
            emit("verify_identity_or_company")
            continue
        if not url and resolved.casefold() in seen_people:
            emit("duplicate")
            continue
        seen_people.add(resolved.casefold())
        gaps = review_bucket(args.bucket, row, data) if args.bucket else []
        emit("research" if gaps else "review", gaps=gaps, linkedin_url=resolved, confidence=0, profile={
            k: data.get(k) for k in ("contact_full_name", "contact_job_title",
            "contact_linkedin_headline", "company_name", "company_domain", "company_industry",
            "company_employees_range_start", "company_employees_range_end")})
    if not found:
        print(json.dumps({"status": "no_results"}))


if __name__ == "__main__":
    main()
