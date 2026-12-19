"""Transactional, fixture-only Direct and Partner walkthrough for the chat skill."""
import csv
import json
import re
from datetime import date
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "showcase"
JOBS = {j["bucket"]: j for j in json.loads((DATA / "jobs.json").read_text())}
POINTS = {"approve": 10, "edit": 3, "reject": -10}
THRESHOLD = 80


def register(parser):
    parser.add_argument("action", choices=["start", "next", "switch", "reset", "status",
        "ledger", "vrm", "pause", "resume", "takeover", "opt-out", "shipments",
        "thread", "practice", "day", "guide", *POINTS])
    parser.add_argument("id", nargs="?")
    parser.add_argument("--employee", choices=["alex", "jordan"], default="alex")
    parser.add_argument("--bucket", choices=list(JOBS))
    parser.add_argument("--text", default="")
    parser.add_argument("--reason", default="")
    parser.add_argument("--token", help="Run and draft version printed on the card")
    parser.add_argument("--days", type=int)
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--reply", choices=["interested", "spreadsheet", "no", "complex"])


def shipments(days):
    if days < 1:
        raise ValueError("Use a positive number of days")
    rows = json.loads((DATA / "orders.json").read_text())
    for order in rows:
        if not order.get("promised") or not order.get("status"):
            order["decision"] = "research"
            continue
        late = max(0, (date(2026, 12, 19) - date.fromisoformat(order["promised"])).days)
        order["days_late"] = late
        flag = late >= days and order["status"] == "in transit"
        order["decision"] = "flag" if flag else "skip"
        if flag:
            order["carrier_draft"] = (f"Hi, order {order['id']} is {late} days past its promised "
                                      "date. Could you confirm its location and revised delivery date?")
    return {"synthetic": True, "threshold_days": days, "orders": rows,
            "human_review_required": True, "inbox_access": False}


def classify(p, job):
    role, signal = p["role"].lower(), p["signal"].lower()
    if any(p.get(k, "").lower() in ("yes", "true", "1") for k in
           ("competitor", "existing_customer", "prior_outreach", "opt_out")):
        return "excluded"
    if p["company"].strip().casefold() == "field loom" or re.search(r'\b(student|intern|trainee)\b', role):
        return "excluded"
    if not all(p[k].strip() for k in ("name", "company", "signal", "role")):
        return "research"
    if p["role"] not in job["roles"]:
        return "excluded"
    if job["bucket"] == "Direct":
        match = ("competitor" in signal and re.search(r"pric|discount", signal)) or (
            "weekly" in signal and "price checks" in signal and "apparel" in signal)
    else:
        match = "part-time va" in signal and "ai" in signal and "ship" in signal
    return "qualified" if match else "research"


def compose(p, days, feedback):
    first = p["name"].split()[0]
    direct = p["bucket"] == "Direct"
    detail = {"D1": "your team checks prices manually across 40 apparel SKUs each week",
              "D2": "your merchandising team compares competitor discounts every Monday",
              "P1": "your VA ad asks for AI-assisted shipment checks and courier drafts",
              "P2": "your VA ad asks for weekly AI shipping exception summaries"}
    signal = detail.get(p["id"], p["signal"][:1].lower() + p["signal"][1:])
    greeting = f"Hi {first},"
    note = feedback.get("reason", "").lower()
    if feedback.get("action") == "edit":
        match = re.search(r"(?im)^(hey|hello|hi)\b", feedback["after"])
        if match:
            greeting = f"{match[1]} {first},"
    if direct:
        offer = "Would a weekly report showing only competitor price changes help?"
        if "sheet" in note:
            offer = "Would a weekly update in your current sheet help?"
        if "short" in note or "concise" in note:
            offer = "Would weekly price alerts help?"
        return f"{greeting} saw {signal}. {offer}"
    flags = [o["id"] for o in shipments(days)["orders"] if o["decision"] == "flag"]
    labels = " and ".join(flags)
    result = f"flagged orders {labels}" if len(flags) > 1 else (
        f"flagged only order {labels}" if flags else "flagged no orders")
    ask = "Could I show you a one-store pilot with carrier drafts for your review?"
    if "short" in note or "concise" in note:
        ask = "Can I show a one-store pilot with human review?"
    return (f"Subject: Late shipment checks for {p['company']}\n\n{greeting} saw {signal}. "
            f"In a three-order example, a {days}-day cutoff {result}. {ask}")


def progress(state, employee, lead, reply, automatic=False):
    if state["paused"].get(employee) or lead["stage"] not in ("review", "new"):
        raise ValueError("Paused or ineligible lead")
    if lead.get("sent_day") is not None or touches(state, employee) >= 10:
        raise ValueError("Already contacted or daily limit reached")
    lead.update(sent_day=state["day"], automatic=automatic, stage="contacted")
    thread = lead["thread"] = [{"from": employee, "body": lead["draft"]}]
    if reply == "no":
        thread.append({"from": lead["name"], "body": "No thanks, please stop."})
        lead["stage"] = "opt-out"
        return
    if reply == "complex":
        thread.append({"from": lead["name"], "body": "Can you guarantee our data residency?"})
        lead["stage"] = "takeover"
        return
    if reply == "spreadsheet":
        thread.extend([{"from": lead["name"], "body": "We already use a spreadsheet."},
                       {"from": employee, "body": "Could we keep your sheet and automate just the updates?"}])
    slot = "Tuesday 10:00 Europe/Warsaw"
    thread.extend([{"from": lead["name"], "body": "Interested. Can you show me?"},
                   {"from": employee, "body": f"How about Tuesday at 10am Warsaw time? https://cal.com/mock-viktor/{employee}"},
                   {"from": lead["name"], "body": "Tuesday works for me."}])
    lead.update(stage="booked", mock_slot=slot)


def touches(state, employee):
    return sum(l["employee"] == employee and l.get("sent_day") == state["day"]
               for l in state["leads"].values())


def run(engine, args):
    # The CLI holds BEGIN IMMEDIATE across selection, decisions, receipts and audit.
    db = engine.db
    db.execute("CREATE TABLE IF NOT EXISTS showcase_runs (id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
    row = engine.one("SELECT * FROM showcase_runs ORDER BY id DESC LIMIT 1")
    if not row or args.action == "reset":
        state = dict(day=1, paused={}, selected={}, jobs={}, leads={}, ledger=[], skipped=[])
        run_id = db.execute("INSERT INTO showcase_runs(body) VALUES ('{}')").lastrowid
    else:
        state, run_id = json.loads(row["body"]), row["id"]
    employee, action = args.employee, args.action
    leads = state["leads"]
    if args.days is not None and action not in ("shipments", "edit"):
        raise ValueError("Use shipments --days to preview or edit --days to revise")
    if action == "edit" and args.days is not None and args.text.strip():
        raise ValueError("Change the cutoff first so the sample and generated email agree")
    if action == "switch" and not args.bucket:
        raise ValueError("Choose --bucket Direct or Partner")
    if action == "pause":
        state["paused"][employee] = True
    if action == "resume":
        state["paused"][employee] = False
    paused = state["paused"].get(employee, False)
    if paused and action in (*POINTS, "practice", "guide"):
        raise ValueError("Paused. Resume explicitly first.")
    if action == "day":
        state["day"] += 1
    selected = state["selected"]
    bucket = args.bucket or selected.get(employee, "Direct")
    selected[employee] = bucket
    for name in JOBS:
        key = f"{employee}/{name}"
        state["jobs"].setdefault(key, dict(JOBS[name], employee=employee, confidence=0, days=2))
    job = state["jobs"][f"{employee}/{bucket}"]
    owned = lambda p: p["employee"] == employee
    matching = lambda p: owned(p) and p["bucket"] == bucket
    pending = lambda: [p for p in leads.values() if owned(p) and p["stage"] == "review"]
    token = lambda p: f"{run_id}-{p['id']}-{p['version']}"
    result = {"demo": True, "run": run_id, "employee": employee, "bucket": bucket}
    if action == "shipments":
        result["sample"] = shipments(args.days if args.days is not None else job["days"])
    if action in ("start", "reset", "switch", "next", "practice") and not paused:
        practice = action == "practice"
        if practice and not 1 <= args.count <= 25:
            raise ValueError("Choose 1–25 practice prospects")
        added = []
        with (DATA / ("practice.csv" if practice else "prospects.csv")).open() as f:
            for p in csv.DictReader(f):
                if p["bucket"] != bucket or p["id"] in leads:
                    continue
                verdict = classify(p, job)
                if any(l["company"].strip().casefold() == p["company"].strip().casefold()
                       for l in leads.values()):
                    verdict = "duplicate company"
                if verdict != "qualified":
                    skip = {"id": p["id"], "reason": verdict}
                    if skip not in state["skipped"]:
                        state["skipped"].append(skip)
                    continue
                auto = job["confidence"] >= THRESHOLD
                if (auto and touches(state, employee) >= 10) or (not auto and len(pending()) >= 25):
                    result["limit"] = "daily cap" if auto else "queue full"
                    break
                p.update(employee=employee, stage="new" if auto else "review", version=1,
                         practice=practice, channel=job["channel"], fit=verdict,
                         evidence=job["source"], days=job["days"])
                p["draft"] = compose(p, p["days"], job.get("feedback", {}))
                leads[p["id"]] = p
                if auto:
                    progress(state, employee, p, args.reply or "interested", True)
                added.append(p["id"])
                if practice and len(added) >= args.count:
                    break
        result["added"] = added
        result["automatic_threads"] = [leads[i] for i in added if leads[i].get("automatic")]
    if action in (*POINTS, "takeover", "opt-out", "thread", "guide"):
        p = leads.get(args.id)
        if not p or not owned(p):
            raise ValueError("Unknown prospect for this employee")
        if action in ("takeover", "opt-out"):
            if p["stage"] not in ("opt-out", "reject"):
                p["stage"] = action
        elif action != "thread":
            if (not matching(p) or p["stage"] != "review" or args.token != token(p)
                    or next(filter(matching, pending())) != p):
                raise ValueError("Stale, duplicate or wrong-bucket decision. Check next.")
            reason, text = args.reason.strip(), args.text.strip()
            if action in ("edit", "reject") and not reason:
                raise ValueError("A reason is required")
            old, before = job["confidence"], p["draft"]
            if action in ("edit", "guide"):
                if args.days is not None:
                    if bucket != "Partner" or action != "edit":
                        raise ValueError("Only a Partner edit may change the threshold")
                    shipments(args.days)
                    p["days"] = job["days"] = args.days
                    text = text or compose(p, p["days"], job.get("feedback", {}))
                if not text or text == before:
                    raise ValueError("Submit a changed draft")
                if action == "guide" and (not job.get("feedback") or p.get("edited")
                                          or p.get("change") or not reason):
                    raise ValueError("Guide requires previous feedback, an explanation and an unedited card")
                p["draft"] = text
                p["edited"] = action == "edit"
                p["change"] = reason
            elif action == "reject":
                p["stage"] = "reject"
            else:
                progress(state, employee, p, args.reply or ("spreadsheet" if p["id"] == "D1" else "interested"))
                reason = reason or "accepted as written"
            job["confidence"] = max(0, min(100, old + POINTS.get(action, 0)))
            entry = dict(employee=employee, bucket=bucket, prospect=p["id"], action=action,
                         token=token(p), before=before, after=p["draft"], reason=reason,
                         old_score=old, new_score=job["confidence"], delta=job["confidence"]-old)
            p["version"] += 1
            if action != "guide":
                state["ledger"].append(entry)
                if action in ("edit", "reject"):
                    job["feedback"] = entry
            result["decision"] = entry
            # Recompose only untouched cards. A change in trust never releases queued drafts.
            if action in ("edit", "reject"):
                for other in pending():
                    if matching(other) and other != p and not other.get("edited"):
                        revised = compose(other, job["days"], entry)
                        if (other["draft"], other["days"]) != (revised, job["days"]):
                            other.update(days=job["days"], draft=revised, version=other["version"] + 1)
                        other.pop("change", None)
        result["prospect"] = p
    if action == "ledger":
        result["ledger"] = [x for x in state["ledger"] if owned(x)]
    if action == "vrm":
        result.update(seed={"company":"Field Loom","stage":"existing customer"},
                      records=list(leads.values()), skipped=state["skipped"])
    if action == "status":
        result["jobs"] = [j for j in state["jobs"].values() if owned(j)]
    queue = [p for p in pending() if matching(p)]
    result.update(paused=paused, day=state["day"], touches_today=touches(state, employee),
                  pending_total=len(pending()), confidence=job["confidence"], threshold=THRESHOLD)
    if action in ("start","reset","switch","next","practice","resume","edit","guide") and queue and not paused:
        p = queue[0]
        all_cards = [l for l in leads.values() if matching(l)]
        result["card"] = dict(p, token=token(p), position=all_cards.index(p)+1, total=len(all_cards),
                              choices=["Approve","Edit","Reject"])
        if job.get("feedback") and job["feedback"]["prospect"] != p["id"]:
            result["prior_feedback"] = job["feedback"]
            result["original_template"] = compose(p, 2, {})
        if bucket == "Partner":
            result["sample"] = shipments(p["days"])
    db.execute("UPDATE showcase_runs SET body=? WHERE id=?", (json.dumps(state), run_id))
    engine.audit("showcase_"+action, employee, args.id, run=run_id, bucket=bucket)
    return result
