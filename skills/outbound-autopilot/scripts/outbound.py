#!/usr/bin/env python3
"""JSON command interface for the Codex skill. All channels and records are simulated."""
import argparse
import json
import os
import sys
from pathlib import Path
from engine import Engine, ROOT
import showcase

DEFAULT_DB = Path(os.environ.get("OUTBOUND_DB", Path.cwd() / ".outbound-state" / "vrm.sqlite3"))
PRESET = ROOT / "data" / "demo-icps.json"

def offline_compose(task):
    """Deterministic fallback for zero-LLM smoke tests; Codex should draft live."""
    contact,company=task["contact"],task["company"]
    first=contact["name"].split()[0]
    casual=task["employee"]["id"]=="mia"
    if task["kind"]=="intro":
        pain=company["needs"][0] if company["needs"] else "repetitive operational work"
        if casual:
            return "message",f"hey {first}! quick question — how is your team handling {pain} at {company['name']}? we're building Viktor, an AI teammate that can take recurring workflows off people's plates. thought it might be relevant."
        return "message",f"Hi {first}! I thought of {company['name']} while working on Viktor. It helps teams automate recurring operational work like {pain}. Is that something your team deals with today?"
    body=task["incoming"]["body"].lower()
    if any(w in body for w in ("security","residency","tenant","contractually")):
        return "escalate","Requires an authorized sales or security specialist; no invented assurances."
    if "interested" in body and "not interested" in body:
        return "stop","Prospect declined."
    if any(w in body for w in ("slack","existing tools","useful","short call","book","see what")):
        pre="yep, it works across tools your team already uses, including Slack. " if "slack" in body else "happy to show you what that could look like for your team. "
        if not casual: pre=pre[0].upper()+pre[1:]
        return "booking",pre+"want to grab 15 minutes? "+task["booking_link"]
    return "escalate","Uncertain incoming intent"

def create_offline(e, employee, task):
    action,text=offline_compose(task)
    return e.draft(employee,task["task_id"],action,text)

def offline_cycle(e, employee):
    due=e.due_jobs(employee)
    if not due:
        return {"jobs_completed":[],"note":"No due active jobs"}
    e.qualify(employee)
    drafted=[create_offline(e,employee,t) for t in e.work(employee) if t["job"] in {j["id"] for j in due}]
    sent=e.dispatch(employee)
    cycle=e.mark_cycle(employee)
    return {"drafted":drafted,"dispatch":sent,"cycle":cycle,"composer":"offline template; use Codex for live messages"}

def demo(e):
    if e.one("SELECT 1 FROM accounts LIMIT 1"):
        raise ValueError("Demo requires an empty database. Use --db /path/to/fresh-demo.sqlite3; never wipes existing records.")
    config=json.loads(PRESET.read_text())
    for emp in ("mia","jordan"):
        e.connect(emp); e.configure(emp,config)
    e.qualify("mia"); e.qualify("jordan")
    trained=[]
    target_ids=("sarah","alex","nina")
    # These are explicitly simulated human approvals, not silent auto-approval of a user's queue.
    for cid in target_ids:
        task=next(t for t in e.work("mia") if t["contact"]["id"]==cid)
        d=create_offline(e,"mia",task)
        approval=e.approve(d["id"])
        sent=e.dispatch("mia")
        trained.append({"contact":cid,"kind":"intro","simulated_human_approval":approval,"sent":sent["sent"]})
    e.advance(2)
    for cid in target_ids:
        task=next(t for t in e.work("mia") if t["contact"]["id"]==cid and t["kind"]=="reply")
        d=create_offline(e,"mia",task)
        approval=e.approve(d["id"])
        sent=e.dispatch("mia")
        trained.append({"contact":cid,"kind":"reply","simulated_human_approval":approval,"sent":sent["sent"]})
    e.advance(2)
    auto=[]
    task=next(t for t in e.work("mia") if t["contact"]["id"]=="leo")
    d=create_offline(e,"mia",task); auto.append({"draft":d,"dispatch":e.dispatch("mia")})
    e.advance(2)
    task=next(t for t in e.work("mia") if t["contact"]["id"]=="leo")
    d=create_offline(e,"mia",task); auto.append({"draft":d,"dispatch":e.dispatch("mia")})
    e.advance(2)
    # Negative reply and handoff exercise on independent mock leads.
    for emp,cid in (("mia","dan"),("jordan","eva")):
        t=next(t for t in e.work(emp) if t["contact"]["id"]==cid)
        d=create_offline(e,emp,t)
        if d["state"]=="review": e.approve(d["id"])
        e.dispatch(emp)
    e.advance(2)
    dan=next(t for t in e.work("mia") if t["contact"]["id"]=="dan")
    handoff=create_offline(e,"mia",dan)
    e.set_active("mia",False)
    pause_proof=e.dispatch("mia")
    e.advance(1440)  # Simulated closed-won event; booking alone never earns commission.
    e.set_active("mia",True)
    return {"simulation":True,"note":"Cold-start approvals are explicitly fictional; warm sends require no review.",
            "training":trained,"warm_autopilot":auto,"handoff":handoff,"pause_proof":pause_proof,
            "status":e.status("mia"),"leaderboard":e.leaderboard(),"vrm":e.vrm(),"audit":e.events(18)}

def build_parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db",type=Path,default=DEFAULT_DB,help="Persistent state database (default .outbound-state/vrm.sqlite3)")
    s=p.add_subparsers(dest="command",required=True)
    def command(name,employee=False):
        a=s.add_parser(name)
        if employee: a.add_argument("employee")
        return a
    showcase.register(command("showcase"))
    a=command("connect",True); a.add_argument("--daily-limit",type=int,default=12)
    a=command("configure",True); a.add_argument("--file",type=Path,required=True)
    for n in ("qualify","leads","work","status","pause","resume","due","mark-cycle","offline-cycle"): command(n,True)
    a=command("jobs"); a.add_argument("employee",nargs="?")
    a=command("queue"); a.add_argument("employee",nargs="?")
    a=command("draft",True); a.add_argument("task_id"); a.add_argument("--action",choices=("message","booking","stop","escalate"),required=True); a.add_argument("--text",default="")
    a=command("approve"); a.add_argument("draft_id")
    a=command("edit"); a.add_argument("draft_id"); a.add_argument("--text",required=True); a.add_argument("--note",default="")
    a=command("dispatch",True); a.add_argument("--limit",type=int,default=100)
    a=command("advance"); a.add_argument("minutes",type=int)
    a=command("inbox",True); a.add_argument("contact",nargs="?")
    a=command("takeover",True); a.add_argument("contact")
    a=command("manual-send",True); a.add_argument("contact"); a.add_argument("--text",required=True); a.add_argument("--request-id",required=True)
    a=command("events"); a.add_argument("--limit",type=int,default=30)
    for n in ("leaderboard","vrm","demo"): command(n)
    return p

def execute(e,a):
    c=a.command
    if c=="showcase": return showcase.run(e,a)
    if c=="connect": return e.connect(a.employee,a.daily_limit)
    if c=="configure": return e.configure(a.employee,json.loads(a.file.read_text()))
    if c=="qualify": return e.qualify(a.employee)
    if c=="leads": return e.leads(a.employee)
    if c=="jobs": return e.jobs(a.employee)
    if c=="work": return e.work(a.employee)
    if c=="queue": return e.queue(a.employee)
    if c=="draft": return e.draft(a.employee,a.task_id,a.action,a.text)
    if c=="approve": return e.approve(a.draft_id)
    if c=="edit": return e.edit(a.draft_id,a.text,a.note)
    if c=="dispatch": return e.dispatch(a.employee,a.limit)
    if c=="advance": return e.advance(a.minutes)
    if c=="inbox": return e.inbox(a.employee,a.contact)
    if c=="takeover": return e.takeover(a.employee,a.contact)
    if c=="manual-send": return e.manual_send(a.employee,a.contact,a.text,a.request_id)
    if c=="pause": return e.set_active(a.employee,False)
    if c=="resume": return e.set_active(a.employee,True)
    if c=="status": return e.status(a.employee)
    if c=="due": return e.due_jobs(a.employee)
    if c=="mark-cycle": return e.mark_cycle(a.employee)
    if c=="offline-cycle": return offline_cycle(e,a.employee)
    if c=="vrm": return e.vrm()
    if c=="leaderboard": return e.leaderboard()
    if c=="events": return e.events(a.limit)
    if c=="demo": return demo(e)
    raise ValueError("Unknown command")

def main():
    a=build_parser().parse_args()
    e=None
    try:
        e=Engine(a.db)
        # One process-safe transaction per invocation. Mock sends and VRM updates commit together.
        e.db.execute("BEGIN IMMEDIATE")
        r=execute(e,a)
        e.db.commit()
        print(json.dumps(r,ensure_ascii=False,indent=2))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        if e: e.db.rollback()
        print(json.dumps({"error":str(exc),"simulation":True}),file=sys.stderr)
        return 2
    finally:
        if e: e.close()
    return 0

if __name__=="__main__":
    sys.exit(main())
