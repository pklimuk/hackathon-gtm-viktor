import json
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "outbound-autopilot" / "scripts"
sys.path.insert(0,str(SCRIPTS))
from engine import Engine
from outbound import PRESET, create_offline, demo

class OutboundTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.e=Engine(Path(self.temp.name)/"test.sqlite")
        self.e.db.execute("BEGIN IMMEDIATE")
        self.cfg=json.loads(PRESET.read_text())
    def tearDown(self):
        self.e.db.rollback()
        self.e.close()
        self.temp.cleanup()
    def prepare(self,limit=12,both=False):
        for emp in (("mia","jordan") if both else ("mia",)):
            self.e.connect(emp,limit); self.e.configure(emp,self.cfg)
        self.e.qualify("mia")
        if both: self.e.qualify("jordan")
    def draft(self,cid,emp="mia"):
        t=next(t for t in self.e.work(emp) if t["contact"]["id"]==cid)
        return create_offline(self.e,emp,t)
    def authorize(self,cid,emp="mia"):
        d=self.draft(cid,emp)
        if d["state"]=="review": self.e.approve(d["id"])
        return d
    def stage(self,cid):
        return self.e.one("SELECT stage FROM vrm WHERE contact=?",(cid,))[0]
    def test_icp_jobs_and_exclusions(self):
        self.prepare(both=True)
        self.assertEqual(len(self.e.jobs("mia")),2)
        self.assertTrue(all(x["score"]==0 for j in self.e.jobs("mia") for x in j["trust"]))
        verdicts={x["contact"]["id"]:x for x in self.e.leads("mia")}
        for c in ("student","competitor","customer","wrongrole","retail"):
            self.assertEqual(verdicts[c]["verdict"],"skipped")
        self.assertEqual(verdicts["sarah"]["verdict"],"qualified")
        self.assertEqual(verdicts["eva"]["verdict"],"skipped")
        self.assertEqual(self.e.one("SELECT employee FROM leads WHERE contact='eva'")[0],"jordan")
        self.e.qualify("mia")
        self.assertEqual(self.e.one("SELECT COUNT(*) FROM leads WHERE contact='sarah'")[0],1)
    def test_review_edit_approval_and_trust_scope(self):
        self.prepare()
        d=self.draft("sarah")
        self.assertEqual(d["state"],"review")
        self.assertEqual(self.e.dispatch("mia")["sent"],[])
        self.assertEqual(self.e.approve(d["id"])["trust"],.25)
        with self.assertRaises(ValueError): self.e.approve(d["id"])
        second=self.draft("alex")
        fixed="hey Alex — curious how Paperkite handles recurring reports. Viktor might help."
        self.assertEqual(self.e.edit(second["id"],fixed,"less salesy")["trust"],0)
        self.assertEqual(self.e.get_draft(second["id"])["state"],"review")
        self.assertEqual(self.e.approve(second["id"])["trust"],.25)
        self.assertEqual(self.e.trust("mia:agency-ops","reply"),0)
        self.assertEqual(self.e.trust("mia:saas-ops","intro"),0)
        task=next(t for t in self.e.work("mia") if t["contact"]["id"]=="nina")
        self.assertTrue(any(f["note"]=="less salesy" for f in task["feedback"]))
    def test_dispatch_pause_daily_limit_dedupe_and_crm(self):
        self.prepare(limit=1)
        self.authorize("sarah"); self.authorize("alex")
        self.e.set_active("mia",False)
        self.assertEqual(self.e.dispatch("mia")["sent"],[])
        self.e.set_active("mia",True)
        r=self.e.dispatch("mia")
        self.assertEqual(len(r["sent"]),1)
        self.assertTrue(any(b["reason"]=="Daily limit reached" for b in r["blocked"]))
        self.assertEqual(len(self.e.dispatch("mia")["sent"]),0)
        self.assertEqual(self.stage("sarah"),"WAITING_REPLY")
        self.e.advance(1440)
        r=self.e.dispatch("mia")
        self.assertEqual(len(r["sent"]),1)
        self.assertEqual(self.e.one("SELECT COUNT(*) FROM messages WHERE direction='out'")[0],2)
        self.assertEqual(self.e.dispatch("mia")["sent"],[])
    def test_takeover_cancels_and_manual_is_idempotent(self):
        self.prepare()
        d=self.authorize("sarah")
        self.e.takeover("mia","sarah")
        self.assertEqual(self.e.get_draft(d["id"])["state"],"cancelled")
        self.assertFalse(self.e.dispatch("mia")["sent"])
        self.assertEqual(self.stage("sarah"),"MANUAL")
        self.e.manual_send("mia","sarah","hey Sarah, quick personal check-in","human-1")
        duplicate=self.e.manual_send("mia","sarah","hey Sarah, quick personal check-in","human-1")
        self.assertTrue(duplicate["idempotent"])
        self.e.advance(2)
        self.assertEqual(self.stage("sarah"),"MANUAL")
        self.assertFalse(any(t["contact"]["id"]=="sarah" for t in self.e.work("mia")))
    def test_opt_out_and_booking_credit(self):
        self.prepare(both=True)
        self.authorize("eva","jordan"); self.e.dispatch("jordan"); self.e.advance(2)
        self.assertEqual(self.stage("eva"),"OPTED_OUT")
        self.assertFalse(any(t["contact"]["id"]=="eva" for t in self.e.work("jordan")))
        with self.assertRaises(ValueError): self.e.takeover("jordan","eva")
        self.authorize("sarah"); self.e.dispatch("mia"); self.e.advance(2)
        self.assertEqual(self.stage("sarah"),"NEEDS_REPLY")
        self.authorize("sarah"); self.e.dispatch("mia"); self.e.advance(2)
        self.assertEqual(self.stage("sarah"),"BOOKED")
        self.assertEqual(self.e.leaderboard()[0]["commission_earned_usd"],0)
        self.e.advance(1440)
        self.assertEqual(self.stage("sarah"),"CLOSED_WON")
        self.assertEqual(self.e.leaderboard()[0]["commission_earned_usd"],150)
    def test_full_warm_autopilot_demo(self):
        r=demo(self.e)
        for a in r["warm_autopilot"]:
            self.assertEqual(a["draft"]["state"],"ready_auto")
            self.assertEqual(len(a["dispatch"]["sent"]),1)
        self.assertEqual(r["leaderboard"][0]["bookings"],4)
        self.assertEqual(self.stage("dan"),"HANDOFF")
        self.assertEqual(self.stage("eva"),"OPTED_OUT")
        self.assertEqual(self.stage("leo"),"BOOKED")
        self.assertEqual(r["pause_proof"]["sent"],[])
    def test_due_jobs(self):
        self.prepare()
        self.assertEqual(len(self.e.due_jobs("mia")),2)
        self.e.mark_cycle("mia")
        self.assertEqual(len(self.e.due_jobs("mia")),0)
        self.e.advance(15)
        self.assertEqual(len(self.e.due_jobs("mia")),2)
        self.e.set_active("mia",False)
        self.assertEqual(len(self.e.due_jobs("mia")),0)
    def test_trust_drop_rechecks_ready_auto(self):
        self.prepare()
        for cid in ("sarah","alex","nina"): self.authorize(cid)
        warm=self.draft("leo")
        self.assertEqual(warm["state"],"ready_auto")
        # Editing a ready auto draft lowers trust and requires explicit review.
        self.e.edit(warm["id"],"hey Leo — how is Cinder handling client handoffs?","shorter")
        self.assertLess(self.e.trust("mia:agency-ops","intro"),.75)
        self.assertEqual(self.e.get_draft(warm["id"])["state"],"review")
        self.assertNotIn("leo",[a["contact"] for a in self.e.dispatch("mia")["sent"]])

if __name__=="__main__":
    unittest.main()
