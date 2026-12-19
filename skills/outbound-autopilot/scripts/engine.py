"""Transactional outbound engine. JSON fixtures in, SQLite state and audit trail out."""
import json
import sqlite3
from pathlib import Path
from adapters import MockLinkedIn, MockEnrichment, MockCalendar
from policy import evaluate, looks_like_opt_out, update_trust, TRUST_THRESHOLD, MAX_OUTGOING_PER_THREAD

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "data" / "fixtures.json"
SCHEMA = """
CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS accounts (employee TEXT PRIMARY KEY, account_id TEXT UNIQUE NOT NULL, active INTEGER NOT NULL, daily_limit INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, employee TEXT REFERENCES accounts(employee), bucket TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1, next_run INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS trust (job TEXT REFERENCES jobs(id), kind TEXT, score REAL NOT NULL DEFAULT 0, approvals INTEGER NOT NULL DEFAULT 0, edits INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(job,kind));
CREATE TABLE IF NOT EXISTS qualifications (employee TEXT, contact TEXT, verdict TEXT, reason TEXT, score INTEGER, PRIMARY KEY(employee,contact));
CREATE TABLE IF NOT EXISTS leads (contact TEXT PRIMARY KEY, employee TEXT REFERENCES accounts(employee), job TEXT REFERENCES jobs(id), stage TEXT NOT NULL, score INTEGER NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vrm (contact TEXT PRIMARY KEY, employee TEXT, stage TEXT NOT NULL, updated_at INTEGER NOT NULL, version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS messages (id TEXT PRIMARY KEY, contact TEXT REFERENCES leads(contact), direction TEXT, body TEXT, sent_at INTEGER, handled INTEGER NOT NULL DEFAULT 0, receipt TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS drafts (id TEXT PRIMARY KEY, contact TEXT REFERENCES leads(contact), job TEXT REFERENCES jobs(id), employee TEXT REFERENCES accounts(employee), kind TEXT NOT NULL, inbound_id TEXT UNIQUE REFERENCES messages(id), action TEXT NOT NULL, body TEXT NOT NULL, state TEXT NOT NULL, queued_trust REAL NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, draft TEXT, job TEXT, kind TEXT, action TEXT, before_text TEXT, after_text TEXT, note TEXT, old_score REAL, new_score REAL, at INTEGER);
CREATE TABLE IF NOT EXISTS incoming (id TEXT PRIMARY KEY, contact TEXT REFERENCES leads(contact), kind TEXT, body TEXT, due INTEGER, delivered INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS bookings (id TEXT PRIMARY KEY, contact TEXT UNIQUE REFERENCES leads(contact), employee TEXT, booked_at INTEGER);
CREATE TABLE IF NOT EXISTS commissions (contact TEXT PRIMARY KEY REFERENCES leads(contact), employee TEXT, amount_usd REAL, earned_at INTEGER);
CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY AUTOINCREMENT, at INTEGER, event TEXT, employee TEXT, contact TEXT, details TEXT);
"""

def dicts(rows):
    return [dict(r) for r in rows]

class Engine:
    def __init__(self, path, fixtures=FIXTURES):
        self.fixtures = json.loads(Path(fixtures).read_text())
        if self.fixtures.get("simulation") is not True:
            raise ValueError("This hackathon build only accepts simulated fixtures.")
        self.employees = {x["id"]: x for x in self.fixtures["employees"]}
        self.channel = MockLinkedIn(self.fixtures)
        self.enrichment = MockEnrichment(self.fixtures)
        self.calendar = MockCalendar(self.fixtures)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA busy_timeout=10000")
        self.db.executescript(SCHEMA)
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO metadata VALUES ('clock','0')")
            for c in self.fixtures["contacts"]:
                if self.enrichment.lookup(c["id"])["company"]["existing_customer"]:
                    self.db.execute("INSERT OR IGNORE INTO vrm(contact,stage,updated_at) VALUES (?, 'EXISTING_CUSTOMER',0)", (c["id"],))

    def close(self):
        self.db.close()

    def one(self, sql, args=()):
        return self.db.execute(sql, args).fetchone()

    @property
    def now(self):
        return int(self.one("SELECT value FROM metadata WHERE key='clock'")[0])

    def audit(self, event, employee=None, contact=None, **details):
        self.db.execute("INSERT INTO audit(at,event,employee,contact,details) VALUES (?,?,?,?,?)",
                        (self.now,event,employee,contact,json.dumps(details,ensure_ascii=False)))

    def account(self, employee):
        row = self.one("SELECT * FROM accounts WHERE employee=?", (employee,))
        if not row:
            raise ValueError("Connect a fictional LinkedIn employee first")
        return row

    def stage(self, contact, stage):
        lead = self.one("SELECT * FROM leads WHERE contact=?", (contact,))
        if not lead:
            raise ValueError("Unknown allocated lead")
        self.db.execute("UPDATE leads SET stage=? WHERE contact=?", (stage,contact))
        self.db.execute("""INSERT INTO vrm(contact,employee,stage,updated_at) VALUES (?,?,?,?)
            ON CONFLICT(contact) DO UPDATE SET employee=excluded.employee,stage=excluded.stage,
            updated_at=excluded.updated_at,version=vrm.version+1""",
            (contact,lead["employee"],stage,self.now))
        self.audit("vrm_synced", lead["employee"], contact, stage=stage)

    def connect(self, employee, daily_limit=12):
        if not 1 <= daily_limit <= 30:
            raise ValueError("Mock daily limit must be 1–30; no claim of real-provider safety")
        account_id = self.channel.connect(employee)
        self.db.execute("INSERT OR IGNORE INTO accounts VALUES (?,?,1,?)", (employee,account_id,daily_limit))
        self.audit("mock_connected",employee,account_id=account_id)
        return {"simulation":True,"account":dict(self.account(employee)),"voice":self.employees[employee]["voice"]}

    def configure(self, employee, config):
        self.account(employee)
        buckets = config.get("buckets")
        if not isinstance(buckets,list) or not buckets:
            raise ValueError("Provide at least one ICP bucket")
        ids=[]
        for b in buckets:
            required = {"id","name","market","industries","min_size","max_size","roles","pain_points","motivation","cadence_minutes"}
            if not isinstance(b,dict) or not required <= b.keys():
                raise ValueError(f"Every ICP bucket needs {sorted(required)}")
            if not isinstance(b["id"],str) or not b["id"] or not all(c.isalnum() or c in "-_" for c in b["id"]):
                raise ValueError("Bucket ID must be a nonempty slug")
            if b["market"] not in ("B2B","B2C") or not 1 <= b["min_size"] <= b["max_size"]:
                raise ValueError("Provide a valid market and company size range")
            for key in ("industries","roles","pain_points"):
                if not isinstance(b[key],list) or not b[key] or not all(isinstance(s,str) and s.strip() for s in b[key]):
                    raise ValueError(f"{key} must be a nonempty list of strings")
            if not isinstance(b["motivation"],str) or not b["motivation"].strip() or not 5 <= b["cadence_minutes"] <= 1440:
                raise ValueError("Provide motivation and a mock cadence of 5–1440 minutes")
            job = f"{employee}:{b['id']}"
            old = self.one("SELECT bucket FROM jobs WHERE id=?", (job,))
            canonical = json.dumps(b,sort_keys=True)
            if old and old["bucket"] != canonical:
                raise ValueError(f"ICP {job} already exists with different criteria. Use a new bucket ID to reset trust.")
            self.db.execute("INSERT OR IGNORE INTO jobs(id,employee,bucket,next_run) VALUES (?,?,?,?)",(job,employee,canonical,self.now))
            for kind in ("intro","reply"):
                self.db.execute("INSERT OR IGNORE INTO trust(job,kind) VALUES (?,?)",(job,kind))
            self.audit("icp_job_configured",employee,job=job,bucket=b["name"])
            ids.append(job)
        return {"simulation":True,"jobs":ids,"confidence_starts_at":0,"threshold":TRUST_THRESHOLD}

    def jobs(self, employee=None):
        rows = self.db.execute("SELECT * FROM jobs"+(" WHERE employee=?" if employee else "")+" ORDER BY id", (employee,) if employee else ())
        result = []
        for j in rows:
            d=dict(j); d["bucket"]=json.loads(d["bucket"])
            d["trust"]=dicts(self.db.execute("SELECT kind,score,approvals,edits FROM trust WHERE job=? ORDER BY kind",(j["id"],)))
            result.append(d)
        return result

    def qualify(self, employee):
        self.account(employee)
        jobs = self.jobs(employee)
        if not jobs:
            raise ValueError("Configure ICP buckets first")
        active = [j for j in self.jobs() if j["active"] and self.account(j["employee"])["active"]]
        for x in self.channel.connections(employee):
            cid=x["contact_id"]; profile=self.enrichment.lookup(cid)
            old=self.one("SELECT * FROM leads WHERE contact=?",(cid,))
            if old:
                verdict="qualified" if old["employee"]==employee else "skipped"
                reason=old["reason"] if verdict=="qualified" else f"Already owned by {old['employee']}; company-wide dedup"
                self.db.execute("INSERT OR REPLACE INTO qualifications VALUES (?,?,?,?,?)",(employee,cid,verdict,reason,old["score"] if verdict=="qualified" else 0))
                continue
            crm=self.one("SELECT stage FROM vrm WHERE contact=?",(cid,))
            if crm and crm["stage"] in ("EXISTING_CUSTOMER","CLOSED_WON","OPTED_OUT"):
                self.db.execute("INSERT OR REPLACE INTO qualifications VALUES (?,?,?,?,0)",(employee,cid,"skipped",f"VRM exclusion: {crm['stage']}"))
                continue
            candidates=[]
            rejection=[]
            for j in active:
                strength=profile["contact"]["relationships"].get(j["employee"])
                if strength is None:
                    continue
                ok,reason,score=evaluate(profile,j["bucket"])
                if ok:
                    candidates.append((strength,j["id"],j,reason,min(100,score+round(strength*20))))
                elif j["employee"]==employee:
                    rejection.append(reason)
            if not candidates:
                reason="; ".join(dict.fromkeys(rejection)) or "No active matching ICP job"
                self.db.execute("INSERT OR REPLACE INTO qualifications VALUES (?,?,?,?,0)",(employee,cid,"skipped",reason))
                continue
            strength,_,job,reason,score=sorted(candidates,key=lambda x:(-x[0],x[1]))[0]
            if job["employee"]!=employee:
                self.db.execute("INSERT OR REPLACE INTO qualifications VALUES (?,?,?,?,0)",(employee,cid,"skipped",f"Better relationship: {job['employee']} ({strength:.2f}); reserved for their job"))
                continue
            reason+=f"; strongest eligible employee relationship {strength:.2f}"
            self.db.execute("INSERT INTO leads VALUES (?,?,?,?,?,?)",(cid,employee,job["id"],"QUALIFIED",score,reason))
            self.db.execute("INSERT OR REPLACE INTO qualifications VALUES (?,?,?,?,?)",(employee,cid,"qualified",reason,score))
            self.stage(cid,"QUALIFIED")
            self.audit("lead_qualified",employee,cid,job=job["id"],score=score,reason=reason)
        return self.leads(employee)

    def leads(self, employee):
        self.account(employee)
        rows=self.db.execute("""SELECT q.*,l.job,l.stage FROM qualifications q LEFT JOIN leads l
            ON q.contact=l.contact WHERE q.employee=? ORDER BY q.verdict,q.score DESC,q.contact""",(employee,))
        return [dict(r)|self.enrichment.lookup(r["contact"]) for r in rows]

    def trust(self, job, kind):
        return float(self.one("SELECT score FROM trust WHERE job=? AND kind=?",(job,kind))[0])

    def task_context(self, lead, kind, inbound=None):
        j=self.one("SELECT bucket FROM jobs WHERE id=?",(lead["job"],))
        feedback=dicts(self.db.execute("""SELECT action,before_text,after_text,note,new_score
            FROM feedback WHERE job=? AND kind=? ORDER BY id DESC LIMIT 8""",(lead["job"],kind)))
        tid=f"intro:{lead['contact']}" if kind=="intro" else f"reply:{inbound['id']}"
        thread=dicts(self.db.execute("SELECT id,direction,body,sent_at FROM messages WHERE contact=? ORDER BY rowid",(lead["contact"],)))
        return {"task_id":tid,"kind":kind,"job":lead["job"],"employee":self.employees[lead["employee"]],
                "lead":dict(lead),**self.enrichment.lookup(lead["contact"]),"icp":json.loads(j["bucket"]),
                "trust":self.trust(lead["job"],kind),"threshold":TRUST_THRESHOLD,"feedback":feedback,
                "thread":thread,"incoming":dict(inbound) if inbound else None,"booking_link":self.calendar.booking_link}

    def work(self, employee):
        acc=self.account(employee)
        if not acc["active"]:
            return []
        rows=self.db.execute("""SELECT l.* FROM leads l JOIN jobs j ON l.job=j.id
            WHERE l.employee=? AND j.active=1 AND l.stage IN ('QUALIFIED','NEEDS_REPLY')
            ORDER BY CASE l.stage WHEN 'NEEDS_REPLY' THEN 0 ELSE 1 END,l.score DESC,l.contact""",(employee,))
        tasks=[]
        for l in rows:
            inbound=None; kind="intro"
            if l["stage"]=="NEEDS_REPLY":
                inbound=self.one("SELECT * FROM messages WHERE contact=? AND direction='in' AND handled=0 ORDER BY rowid DESC LIMIT 1",(l["contact"],))
                if not inbound: continue
                kind="reply"
            t=self.task_context(l,kind,inbound)
            if not self.one("SELECT 1 FROM drafts WHERE id=?",(t["task_id"],)):
                tasks.append(t)
        return tasks

    def queue(self, employee=None):
        query="SELECT * FROM drafts WHERE state IN ('review','ready_auto','ready_approved')"
        rows=self.db.execute(query+(" AND employee=?" if employee else "")+" ORDER BY created_at,rowid",(employee,) if employee else ())
        return [dict(r)|{"current_trust":self.trust(r["job"],r["kind"]),**self.enrichment.lookup(r["contact"])} for r in rows]

    def draft(self, employee, task_id, action, text=""):
        existing=self.one("SELECT * FROM drafts WHERE id=?",(task_id,))
        if existing:
            if existing["employee"]!=employee:
                raise ValueError("Task belongs to another employee")
            return dict(existing)|{"idempotent":True}
        task=next((x for x in self.work(employee) if x["task_id"]==task_id),None)
        if not task:
            raise ValueError("Task unavailable, already handled, or autopilot paused")
        kind=task["kind"]; cid=task["contact"]["id"]
        if action in ("stop","escalate"):
            if kind!="reply":
                raise ValueError("Only incoming replies may be stopped or escalated")
            state="OPTED_OUT" if action=="stop" else "HANDOFF"
            self.cancel(cid)
            self.db.execute("UPDATE messages SET handled=1 WHERE contact=? AND direction='in'",(cid,))
            self.stage(cid,state)
            self.audit("reply_"+action,employee,cid,note=text)
            return {"task_id":task_id,"stage":state,"simulation":True}
        if action not in ("message","booking") or (kind=="intro" and action!="message"):
            raise ValueError("Initial outreach must be a message; reply can message, book, stop, or escalate")
        self.validate_body(text, action)
        score=task["trust"]
        state="ready_auto" if score>=TRUST_THRESHOLD else "review"
        self.db.execute("INSERT INTO drafts VALUES (?,?,?,?,?,?,?,?,?,?,?)",
             (task_id,cid,task["job"],employee,kind,task["incoming"]["id"] if task["incoming"] else None,
              action,text.strip(),state,score,self.now))
        self.audit("draft_queued",employee,cid,draft=task_id,state=state,confidence=score)
        return dict(self.one("SELECT * FROM drafts WHERE id=?",(task_id,)))

    def validate_body(self,text,action):
        if not isinstance(text,str) or not text.strip() or len(text)>1200:
            raise ValueError("Message must have 1–1200 characters")
        if action=="booking" and self.calendar.booking_link not in text:
            raise ValueError("Booking reply must include the configured simulated calendar link")
        if action=="message" and "cal.com/" in text:
            raise ValueError("Use booking action for a calendar link")

    def get_draft(self, draft_id):
        row=self.one("SELECT * FROM drafts WHERE id=?",(draft_id,))
        if not row:
            raise ValueError("Unknown draft")
        return row

    def feedback(self, draft, action, after, note):
        old=self.trust(draft["job"],draft["kind"])
        new=update_trust(old,action)
        self.db.execute("UPDATE trust SET score=?,approvals=approvals+?,edits=edits+? WHERE job=? AND kind=?",
             (new,int(action=="approve"),int(action=="edit"),draft["job"],draft["kind"]))
        self.db.execute("""INSERT INTO feedback(draft,job,kind,action,before_text,after_text,note,old_score,new_score,at)
            VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (draft["id"],draft["job"],draft["kind"],action,draft["body"],after,note,old,new,self.now))
        self.audit("trust_changed",draft["employee"],draft["contact"],kind=draft["kind"],old=old,new=new,action=action)
        return new

    def approve(self,draft_id):
        d=self.get_draft(draft_id)
        if d["state"]!="review":
            raise ValueError("Only a pending-review draft can be approved; approval cannot be counted twice")
        score=self.feedback(d,"approve",d["body"],"Employee explicitly approved")
        self.db.execute("UPDATE drafts SET state='ready_approved' WHERE id=?",(draft_id,))
        return {"draft":draft_id,"state":"ready_approved","trust":score,"job":d["job"],"kind":d["kind"]}

    def edit(self,draft_id,text,note=""):
        d=self.get_draft(draft_id)
        if d["state"] not in ("review","ready_auto","ready_approved"):
            raise ValueError("Only unsent pending drafts can be edited")
        self.validate_body(text,d["action"])
        if text.strip()==d["body"]:
            raise ValueError("No edit detected")
        score=self.feedback(d,"edit",text.strip(),note)
        self.db.execute("UPDATE drafts SET body=?,state='review' WHERE id=?",(text.strip(),draft_id))
        return {"draft":draft_id,"state":"review","trust":score,"note":note}

    def set_active(self,employee,active):
        self.account(employee)
        self.db.execute("UPDATE accounts SET active=? WHERE employee=?",(int(active),employee))
        self.audit("autopilot_resumed" if active else "autopilot_paused",employee)
        return {"employee":employee,"active":active}

    def cancel(self,contact):
        self.db.execute("UPDATE drafts SET state='cancelled' WHERE contact=? AND state IN ('review','ready_auto','ready_approved')",(contact,))

    def takeover(self,employee,contact):
        lead=self.one("SELECT * FROM leads WHERE contact=? AND employee=?",(contact,employee))
        if not lead:
            raise ValueError("Not your lead")
        if lead["stage"] in ("OPTED_OUT","CLOSED_WON"):
            raise ValueError("Cannot take over an opted-out or converted contact")
        self.cancel(contact); self.stage(contact,"MANUAL")
        self.audit("human_takeover",employee,contact)
        return {"contact":contact,"stage":"MANUAL","pending_agent_drafts":"cancelled"}

    def manual_send(self,employee,contact,text,request_id):
        """Explicit employee reply after takeover; never called automatically."""
        acc=self.account(employee)
        l=self.one("SELECT * FROM leads WHERE contact=? AND employee=?",(contact,employee))
        if not l or l["stage"]!="MANUAL":
            raise ValueError("Take over this lead before explicitly sending a manual reply")
        if not acc["active"]:
            raise ValueError("Outreach is paused; resume before sending manually")
        if not request_id or len(request_id)>100:
            raise ValueError("Provide a stable explicit request ID")
        action="booking" if self.calendar.booking_link in text else "message"
        self.validate_body(text,action)
        mid=f"manual:{employee}:{contact}:{request_id}"
        existing=self.one("SELECT * FROM messages WHERE id=?",(mid,))
        if existing:
            return dict(existing)|{"idempotent":True,"simulation":True}
        if self.today_count(employee)>=acc["daily_limit"]:
            raise ValueError("Daily limit reached")
        if self.one("SELECT 1 FROM messages WHERE contact=? AND body=? AND direction='out'",(contact,text.strip())):
            raise ValueError("Duplicate outbound")
        n=self.one("SELECT COUNT(*) FROM messages WHERE contact=? AND direction='out'",(contact,))[0]
        receipt=self.channel.send(acc["account_id"],contact,text.strip(),action,mid,n+1)
        self.db.execute("INSERT INTO messages(id,contact,direction,body,sent_at,receipt) VALUES (?,?,?,?,?,?)",
                        (mid,contact,"out",text.strip(),self.now,receipt["receipt_id"]))
        self.db.execute("UPDATE messages SET handled=1 WHERE contact=? AND direction='in'",(contact,))
        for i,event in enumerate(receipt["events"]):
            self.db.execute("INSERT OR IGNORE INTO incoming(id,contact,kind,body,due) VALUES (?,?,?,?,?)",
                            (f"{mid}:{i}",contact,event["kind"],event["body"],self.now+event["delay"]))
        self.stage(contact,"MANUAL")
        self.audit("mock_manual_sent",employee,contact,receipt=receipt["receipt_id"])
        return dict(self.one("SELECT * FROM messages WHERE id=?",(mid,)))|{"simulation":True}

    def today_count(self,employee):
        return self.one("""SELECT COUNT(*) FROM messages m JOIN leads l ON l.contact=m.contact
             WHERE l.employee=? AND m.direction='out' AND m.sent_at>=? AND m.sent_at<?""",
             (employee,(self.now//1440)*1440,(self.now//1440+1)*1440))[0]

    def dispatch(self,employee,limit=100):
        acc=self.account(employee)
        if not acc["active"]:
            return {"sent":[],"blocked":[{"reason":"Autopilot paused"}]}
        result={"sent":[],"blocked":[]}
        ready=list(self.db.execute("SELECT * FROM drafts WHERE employee=? AND state IN ('ready_auto','ready_approved') ORDER BY created_at,rowid",(employee,)))
        for d in ready:
            if len(result["sent"])>=limit: break
            cid=d["contact"]; lead=self.one("SELECT * FROM leads WHERE contact=?",(cid,))
            j=self.one("SELECT * FROM jobs WHERE id=?",(d["job"],))
            crm=self.one("SELECT stage FROM vrm WHERE contact=?",(cid,))
            reason=None
            if not self.account(employee)["active"] or not j["active"]: reason="Paused"
            elif not lead or lead["employee"]!=employee: reason="Ownership mismatch"
            elif crm["stage"] in ("EXISTING_CUSTOMER","CLOSED_WON","OPTED_OUT","MANUAL","HANDOFF"): reason=f"VRM blocked stage {crm['stage']}"
            elif (d["kind"]=="intro" and lead["stage"]!="QUALIFIED") or (d["kind"]=="reply" and lead["stage"]!="NEEDS_REPLY"): reason=f"Wrong lead stage {lead['stage']}"
            elif d["state"]=="ready_auto" and self.trust(d["job"],d["kind"])<TRUST_THRESHOLD:
                self.db.execute("UPDATE drafts SET state='review' WHERE id=?",(d["id"],)); reason="Trust fell below threshold"
            elif self.today_count(employee)>=acc["daily_limit"]: reason="Daily limit reached"
            elif self.one("SELECT 1 FROM messages WHERE id=? OR (contact=? AND direction='out' AND body=?)",("out:"+d["id"],cid,d["body"])): reason="Duplicate outbound"
            elif d["kind"]=="reply" and self.one("SELECT handled FROM messages WHERE id=?",(d["inbound_id"],))[0]: reason="Incoming reply already handled"
            n=self.one("SELECT COUNT(*) FROM messages WHERE contact=? AND direction='out'",(cid,))[0]
            if not reason and n>=MAX_OUTGOING_PER_THREAD: reason="Three-message cap; escalate to human"
            if reason:
                result["blocked"].append({"draft":d["id"],"reason":reason})
                self.audit("send_blocked",employee,cid,draft=d["id"],reason=reason)
                if reason.startswith("Three-message"):
                    self.cancel(cid); self.stage(cid,"HANDOFF")
                continue
            receipt=self.channel.send(acc["account_id"],cid,d["body"],d["action"],d["id"],n+1)
            self.db.execute("INSERT INTO messages(id,contact,direction,body,sent_at,receipt) VALUES (?,?,?,?,?,?)",
                ("out:"+d["id"],cid,"out",d["body"],self.now,receipt["receipt_id"]))
            self.db.execute("UPDATE drafts SET state='sent' WHERE id=?",(d["id"],))
            if d["inbound_id"]:
                self.db.execute("UPDATE messages SET handled=1 WHERE id=?",(d["inbound_id"],))
            self.stage(cid,"BOOKING_LINK_SENT" if d["action"]=="booking" else "WAITING_REPLY")
            for index,e in enumerate(receipt["events"]):
                eid=f"{d['id']}:{index}"
                self.db.execute("INSERT OR IGNORE INTO incoming(id,contact,kind,body,due) VALUES (?,?,?,?,?)",
                    (eid,cid,e["kind"],e["body"],self.now+e["delay"]))
            self.audit("mock_message_sent",employee,cid,draft=d["id"],mode=d["state"],receipt=receipt["receipt_id"])
            result["sent"].append({"draft":d["id"],"contact":cid,"body":d["body"],"mode":d["state"],"receipt":receipt["receipt_id"]})
        return result

    def advance(self, minutes):
        if not 0<=minutes<=10080:
            raise ValueError("Advance simulated time by 0–10080 minutes")
        self.db.execute("UPDATE metadata SET value=? WHERE key='clock'",(str(self.now+minutes),))
        delivered=[]
        for e in list(self.db.execute("SELECT * FROM incoming WHERE delivered=0 AND due<=? ORDER BY due,rowid",(self.now,))):
            cid=e["contact"]; l=self.one("SELECT * FROM leads WHERE contact=?",(cid,))
            kind=e["kind"]
            if kind=="reply":
                self.db.execute("INSERT OR IGNORE INTO messages(id,contact,direction,body,sent_at) VALUES (?,?,?,?,?)",
                    ("in:"+e["id"],cid,"in",e["body"],e["due"]))
                if looks_like_opt_out(e["body"]):
                    self.cancel(cid)
                    self.db.execute("UPDATE messages SET handled=1 WHERE contact=? AND direction='in'",(cid,))
                    self.stage(cid,"OPTED_OUT")
                elif l["stage"]=="WAITING_REPLY":
                    self.stage(cid,"NEEDS_REPLY")
            elif kind=="booking" and l["stage"] in ("BOOKING_LINK_SENT","MANUAL","HANDOFF"):
                b=self.calendar.confirm(cid,l["employee"],e["due"])
                self.db.execute("INSERT OR IGNORE INTO bookings VALUES (?,?,?,?)",(b["id"],cid,l["employee"],b["at"]))
                self.stage(cid,"BOOKED")
            elif kind=="closed_won" and l["stage"]=="BOOKED":
                self.db.execute("INSERT OR IGNORE INTO commissions VALUES (?,?,150,?)",(cid,l["employee"],e["due"]))
                self.stage(cid,"CLOSED_WON")
            self.db.execute("UPDATE incoming SET delivered=1 WHERE id=?",(e["id"],))
            self.audit("mock_"+kind,l["employee"],cid,body=e["body"])
            delivered.append({"contact":cid,"kind":kind,"body":e["body"]})
        return {"clock_minutes":self.now,"delivered":delivered,"simulation":True}

    def inbox(self, employee, contact=None):
        self.account(employee)
        rows=self.db.execute("SELECT * FROM leads WHERE employee=?"+(" AND contact=?" if contact else "")+" ORDER BY score DESC,contact",
                             (employee,contact) if contact else (employee,))
        result=[]
        for l in rows:
            result.append(dict(l)|self.enrichment.lookup(l["contact"])|{"contact_id":l["contact"],"thread":dicts(self.db.execute(
                "SELECT id,direction,body,sent_at FROM messages WHERE contact=? ORDER BY rowid",(l["contact"],)))})
        return result

    def status(self, employee):
        acc=self.account(employee)
        return {"simulation":True,"clock_minutes":self.now,"account":dict(acc),"sent_today":self.today_count(employee),
            "jobs":self.jobs(employee),"pipeline":dicts(self.db.execute("SELECT stage,COUNT(*) AS count FROM leads WHERE employee=? GROUP BY stage",(employee,))),
            "pending_review":sum(1 for d in self.queue(employee) if d["state"]=="review"),
            "ready":sum(1 for d in self.queue(employee) if d["state"]!="review")}

    def leaderboard(self):
        result=[]
        for employee in self.employees:
            meetings=self.one("SELECT COUNT(*) FROM bookings WHERE employee=?",(employee,))[0]
            wins,amount=self.one("SELECT COUNT(*),COALESCE(SUM(amount_usd),0) FROM commissions WHERE employee=?",(employee,))
            result.append({"employee":employee,"name":self.employees[employee]["name"],"bookings":meetings,"closed_won":wins,"commission_earned_usd":amount})
        return sorted(result,key=lambda r:(-r["commission_earned_usd"],-r["bookings"],r["name"]))

    def vrm(self):
        return dicts(self.db.execute("SELECT * FROM vrm ORDER BY contact"))

    def events(self, limit=50):
        return [dict(r)|{"details":json.loads(r["details"])} for r in self.db.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?",(limit,))]

    def due_jobs(self,employee):
        self.account(employee)
        return [j for j in self.jobs(employee) if j["active"] and j["next_run"]<=self.now and self.account(employee)["active"]]

    def mark_cycle(self,employee):
        due=self.due_jobs(employee)
        for j in due:
            self.db.execute("UPDATE jobs SET next_run=? WHERE id=?",(self.now+j["bucket"]["cadence_minutes"],j["id"]))
            self.audit("job_cycle_completed",employee,job=j["id"])
        return {"jobs_completed":[j["id"] for j in due],"next_runs":self.jobs(employee)}
