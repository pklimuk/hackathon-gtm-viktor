---
name: outbound-autopilot
description: Run the fictional Viktor outbound sales agent in Codex. Use for “Run outbound demo”, Alex’s Direct or Partner walkthrough, mock LinkedIn connection, GTM/ICP onboarding, lead qualification, employee-voice outreach, review and confidence learning, autonomous reply handling, mock meeting bookings, human takeover, VRM sync, commission leaderboard, and pause/resume.
---

# Viktor outbound autopilot

Operate the demo through the bundled Python CLI; never contact real people, import real LinkedIn data, use real channel credentials, or call a real calendar. All contacts, companies, activity and commissions are fictional. The bundled engine is authoritative: do not directly mutate its database or bypass its checks.

## Default demo — Alex

For “Run outbound demo”, Direct, Partner, Alex, shipment checks, or continuing that walkthrough, follow [the showcase instructions](references/showcase.md) exclusively. Use the `showcase` CLI path with its own database. For short follow-ups such as “approve” or “next”, continue the active mode. Never use the legacy `demo` command for Alex. For separate live sourcing leave demo mode and follow the project sourcing instructions.

## Original simulation — Mia and Jordan

The rest of this file applies only when explicitly using the original agency/software simulation or its deterministic smoke run.

### Set up

Resolve this skill's directory and invoke `python3 <skill-directory>/scripts/outbound.py` from a fixed working directory. Reuse the same database for the employee's subsequent chat turns. For the project repo, run from its root; the default is `.outbound-state/vrm.sqlite3`. Use `--db <path>` before a subcommand to isolate demos/tests. CLI output is JSON.

Use only the fictional employee IDs `mia` and `jordan`. If not chosen, ask which to use. For a one-click mock demo: `connect mia` (optionally `--daily-limit 12`). Connecting imports no real account and sends nothing. Explain that this is a simulation.

## 1. GTM brain: onboarding and ICP jobs

Ask for each missing item in one compact message. Read [ICP guide](references/icp-guide.md) for the accepted JSON structure.

- Market: B2B or B2C.
- Industry and company size range.
- Relevant buyer roles.
- Specific pain points and what motivates the buyer.
- Optional cadence (default 15 simulated minutes).

Allow multiple buckets. If the employee asks to use the fictional demo preset, use the bundled `data/demo-icps.json` instead of asking the questions. Do not infer the employee's approval preferences or choose real targets.

Save validated configuration JSON in the repo's state directory. Run `configure <employee> --file <config>`. This creates one persistent Codex-side job per ICP bucket with new-message and reply trust both at zero. Show the jobs and trust scores. These are job definitions in the portable backend, not native Viktor jobs yet.

## 2. Run an autonomous job cycle

When asked to start or check autopilot, run `status <employee>` and `due <employee>`. If paused, do not resume without an explicit request. When due or explicitly asked to run now:

1. Run `qualify <employee>`, then summarize qualified and rejected leads with clear reasons. Use the actual JSON values, not invented counts.
2. Run `work <employee>`. Each item carries the verified fictional profile, company, ICP, employee voice examples, approval/edit history, full thread, and confidence. Prioritize replies over cold outreach.
3. For each task, read [voice and messaging](references/messaging-guide.md) and [reply policies](references/reply-guide.md). Generate a concise original message as the harness LLM. Use the returned facts, not the offline template function. For an incoming reply, select exactly one action: message, booking, escalate, or stop. For a first touch, use message. Run `draft <employee> <task_id> --action <action> --text <text>`.
4. Read `queue <employee>`. For review-state items, show the employee the contact, company, reason, exact draft, and confidence. **Never invoke approve or edit on their behalf without explicit instructions for those drafts.** A user may approve individual items or an explicitly identified batch. Adjust the text only as requested; show the revised draft and ask again before approval. An edit does not authorize sending.
5. Call `dispatch <employee>` for authorized ready messages. Report actual sent/block responses. The backend rechecks ownership, pause, daily cap, duplicates, trust, and thread state.
6. In an explicitly requested accelerated mock demo, call `advance 2` to deliver any scheduled fictional replies or booking confirmations, then repeat `work`/draft/review/dispatch. Stop when new items need employee approval or there is no more work. For a scheduled cycle, simply exit; a later run processes due events.
7. Run `mark-cycle <employee>` when a due cycle completes, and `status <employee>`. Do not claim a native scheduled automation exists unless it has actually been configured.

The harness should keep the user informed without forcing approval for items at or above the trust threshold. Cold-start approval is expected. Apply the review threshold independently for each employee, bucket, and message type. Do not pretend approval is customer conversion.

## 3. Employee controls

- Review: `queue <employee>`.
- Explicit approval: `approve <draft_id>`; then `dispatch <employee>`. A repeated approval is rejected. Approvals add 25 points, corrections subtract 35 points, clamped to 0–100; threshold 75. This is operational trust, not calibrated reply probability.
- Explicit edit: `edit <draft_id> --text <revised> --note <reason>`; keep in review. Use edits as style guidance for later drafts.
- Profile and thread: `inbox <employee> [contact_id]`. Show profile/company context alongside actual messages.
- Stop: `pause <employee>` immediately; no more autonomous sends until explicit `resume <employee>`.
- Take over: `takeover <employee> <contact_id>` disables agent sends on that thread and cancels unsent drafts.
- After takeover, a specifically authorized employee message can use `manual-send <employee> <contact_id> --text <exact_text> --request-id <stable_id>`. Never invent or auto-send manual replies.
- VRM: `vrm`; audit: `events --limit 30`; results: `leaderboard`. Label simulated bookings and closed-won commission separately.

## 4. Demo and automation

For a fully deterministic standalone demonstration, use a fresh database and run `demo`. It explicitly simulates three employee approvals for introductions and replies, then proves a new conversation goes from first touch to booking without review. The standalone fallback uses templates; the interactive skill uses the harness model. Never run this command against normal state or describe the synthetic approvals as real employee actions.

For recurring runs, a Codex automation can invoke this skill on the same repo and DB, run due jobs only, and report new review items. Set one up only if the user requests it. Simulated time is advanced explicitly; do not set up external LinkedIn, HeyReach or cal.com connections in this demo.
