# Viktor outbound autopilot

Open this repo in Codex and say **“Run outbound demo.”** Alex starts with a single prospect and a draft. The walkthrough runs offline with fictional records, a mock VRM and simulated bookings. Python 3.10+ is the only dependency.

## Two ways to find a buyer

| Bucket | Evidence | Offer | Channel |
| --- | --- | --- | --- |
| Direct | An apparel operations team checks competitor prices weekly, like the mock VRM customer Field Loom | A report of price changes | LinkedIn |
| Partner | A store advertises for a part-time VA to check late shipments with AI | A one-store pilot with human review of carrier drafts | Email |

Try “Make it shorter because Alex prefers one question”, “Approve”, “Next”, then “Show the ledger”. Switch with “Switch to Partner”. Ask “Show me the orders at four days late”. Orders A, B and C are 0, 2 and 5 days late. At two days B and C qualify. At four only C qualifies. A preview preserves the original draft. Request an edit to apply the new cutoff.

## Who acts on replies?

Alex reviews first touches until confidence reaches 80 per bucket. Approval adds 10, a submitted revision adds 3 and stays pending, rejection subtracts 10. The employee can pause, take over or opt out a prospect. The agent handles routine objections and offers Tuesday at 10am Warsaw time on interest. The simulation hands complex requests to a person and stops on a decline. This keeps commitments with the employee and routine scheduling with the agent. A whole scripted conversation completes within one CLI turn.

The four source prospects stay separate from optional fictional practice. To demonstrate automation, approve both Direct cards, then request one extra practice prospect at a time and approve six more. Ask for another practice prospect. The ninth progresses automatically. Already queued cards always require review. The limits are 25 pending across buckets and 10 initial touches per employee per simulated day.

## Run or package locally

```sh
python3 skills/outbound-autopilot/scripts/outbound.py --db .outbound-state/alex.sqlite3 showcase start
python3 scripts/package_demo.py
```

The [walkthrough commands](skills/outbound-autopilot/references/showcase.md) use the token on each card to prevent duplicate decisions. Each explicit reset starts a new fictional run. [Job definitions](skills/outbound-autopilot/data/showcase/jobs.json) are paused and run on demand. The package at `.outbound-state/outbound-autopilot.zip` contains only the offline skill. No marketplace installation or native Viktor scheduler is assumed. The [original Mia and Jordan simulation](skills/outbound-autopilot/references/legacy.md) remains available for commissions, leaderboard and the older trust model.

## Optional research outside the demo

The separate [sourcing skill](skills/viktor-sourcing/SKILL.md) uses signed-in Zynt results or public fallback research. Use the [Zynt API](https://app.getzynt.com/docs) with `ZYNT_API_KEY` in the environment. The first command reads live signals and previews enrichment. The second can spend [BetterContact](https://doc.bettercontact.rocks/api-reference/enrich_profile/lead) credits with `BETTERCONTACT_API_KEY`. Never paste secrets into chat or store them in Git.

```sh
python3 skills/viktor-sourcing/scripts/source.py --zynt --search "pipeline" --scan 10
python3 skills/viktor-sourcing/scripts/source.py --zynt --search "pipeline" --scan 10 --live --limit 1
```

The CLI ranks signals by Zynt score and checks employer names before selecting a buyer. If necessary it searches the first 100 employees returned for the company. Use `--bucket Direct` or `--bucket Partner` for campaign-specific checks. Missing evidence stays in research. Output is one JSON object per line. Each invocation fetches fresh data, so use normalized local JSON instead when you need fixed inputs.

Preview a fictional input offline with the following command.

```sh
python3 skills/viktor-sourcing/scripts/source.py skills/viktor-sourcing/example.json --bucket Direct
```

For real research use a separate ignored input file. Add `--live` with `BETTERCONTACT_API_KEY` set locally for profile-only API lookups. The default limit is three per invocation. Repeating a lookup may consume credits. Browser enrichment is also supported through the skill. No live data enters the mock VRM. No real messages are sent.

## What breaks first at 100 employees?

SQLite serializes writers and the demo saves an entire run per transaction. Move to indexed records with unique company and person ownership, scoped employee access, worker leases and a queue. Rate-limit each provider, keep opt-outs centralized, and reconcile delivery receipts before retrying uncertain sends.
