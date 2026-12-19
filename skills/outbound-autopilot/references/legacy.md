# Original Mia and Jordan simulation

## Mock demo

**A chat-native, trust-gated outbound sales agent.** Connect a fictional employee, define ICP buckets, and let Codex qualify contacts, personalize messages, process replies, book meetings, and keep VRM in sync. Employees approve low-confidence drafts and teach the agent their voice. The next qualified conversation can run autonomously once trust is earned.

No frontend, API key, external database, or real social account is required. All data, messages, bookings, and customer conversions are simulated. No live LinkedIn, HeyReach or cal.com calls are made.

## Run in Codex (interactive)

Open this project folder in Codex and say:

> Read skills/outbound-autopilot/SKILL.md and start my fictional outbound autopilot as Mia. Use the demo ICP preset. Show the leads and draft the first three agency messages for my approval.

The skill uses Codex as the LLM and interface. It will show queued drafts when trust is low. Respond with explicit approvals, edits, or natural-language commands like:

- "Approve the three agency introductions shown above and send them in the simulation."
- "Advance simulated time by two minutes and handle replies."
- "Make Sarah's reply shorter; show me the revision before sending."
- "Run the next eligible agency conversation autonomously."
- "Show the VRM pipeline, explain why students and competitors were skipped, and pause Mia."
- "Take over Daniel's conversation."

No personal Marketplace installation was performed. The source skill lives at `skills/outbound-autopilot/`. The project-local `.agents/skills/outbound-autopilot` discovery link points to that same skill; alternatively invoke it explicitly as above. The project also has `AGENTS.md` for direct use. Viktor upload/integration is intentionally deferred.

## 90-second repeatable smoke demo

Requires Python 3.10+ and its standard library.

```bash
python3 skills/outbound-autopilot/scripts/outbound.py \
  --db .outbound-state/judge-demo.sqlite3 demo
```

Use a new database path every time. The demo refuses to overwrite an existing account's state. It uses deterministic offline templates and **explicitly synthetic approvals**, not a live model call. It trains the agency intro and reply trust scores with three fictional approvals each, then autonomously delivers both messages in the fourth agency conversation. It also shows an opt-out, security handoff, paused send, confirmed booking, and later simulated closed-won commission. The interactive Codex skill above generates actual fresh LLM copy rather than using the fallback templates.

Run automated assertions:
```bash
python3 -m unittest discover -s tests -v
```

## Manual CLI interface

All commands emit JSON. Use a single database per scenario by setting `OUTBOUND_DB` or passing `--db` before the command. From the project root:

```bash
CLI=skills/outbound-autopilot/scripts/outbound.py
python3 "$CLI" connect mia --daily-limit 12
python3 "$CLI" configure mia --file skills/outbound-autopilot/data/demo-icps.json
python3 "$CLI" qualify mia
python3 "$CLI" jobs mia
python3 "$CLI" work mia
# Codex chooses exact content and decision based on returned task data.
python3 "$CLI" draft mia intro:sarah --action message \
  --text "hey Sarah — how are you handling recurring client reports these days? we're building an AI teammate at Viktor that could help."
python3 "$CLI" queue mia
python3 "$CLI" approve intro:sarah
python3 "$CLI" dispatch mia
python3 "$CLI" advance 2
python3 "$CLI" work mia
python3 "$CLI" inbox mia sarah
python3 "$CLI" vrm
python3 "$CLI" pause mia
```

Use `edit <draft_id> --text <revised> --note <reason>` to teach the voice without approving; `takeover mia sarah` to stop agent messages on that thread; `manual-send mia sarah --text <exact_text> --request-id <stable_id>` for an explicit human reply; `resume mia` to re-enable employee autopilot; `leaderboard` for results. Incoming mock events are delivered via `advance`. `due` and `mark-cycle` store independent job cadence. `offline-cycle` is a test fallback, not an LLM.

## Design choices

```text
Codex chat / future Viktor chat
        |
        v
SKILL.md + ICP, voice, reply references
        |
        v
Python JSON commands -> SQLite transactional policy + mock VRM
        |
        +-- LinkedIn adapter (mock implementation)
        +-- Enrichment adapter (fictional profiles and companies)
        +-- Calendar adapter (simulated confirmations)
```

- **ICP:** one job per employee and bucket, starting with 0 trust both for introductions and replies.
- **Trust:** per employee/bucket/message kind, +25 points for explicit approval, -35 for an edit, clamped to 0–100. At 75 and above, new drafts become eligible for automatic send. This is an interpretable operational heuristic, not calibrated probability. Corrections persist as examples for the model. Already queued low-trust drafts stay in review; dispatch rechecks current trust for ready-auto drafts.
- **Ownership:** one connected mock account per employee, one global lead owner, strongest eligible relationship when initially allocated. Students, competitors, customers and non-ICP roles/companies are excluded; a fictional company pain signal must match the bucket.
- **Guardrails:** durable idempotency keys, no duplicate initial/reply tasks or identical outbound text, daily cap for all outbound, at most three automated messages per thread, no unsolicited follow-up, opt-out, pause, and human takeover. Each send, simulated receipt, message, CRM projection and audit event is committed together. Runtime state is retained across CLI invocations.
- **Replies:** app handles routine questions and meeting invitations when trusted; complex product, security, legal, pricing and contract questions go to a human sales rep; the employee can take over personal conversations or any lead. This retains autonomy while protecting relationships and preventing invented commitments. Explicit negative replies are suppressed.
- **Commission:** bookings and closed-won conversions are distinct. A fictional USD 150 is attributed only after a recorded paid-conversion event, not a calendar-link send.
- **Mocks:** all inbound scenarios and future booking events are deliberately fictional and out of the model's task context. Booking link is illustrative; do not navigate to it.

