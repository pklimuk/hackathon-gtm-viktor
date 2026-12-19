# GTM brain intake

Ask for the information needed to decide whether a prospect will benefit from Viktor, not just a list of job titles. Clarify the buyer's market (B2B/B2C), industry, company size, pain points, motivation, and likely decision-maker. One job is created for each bucket; separate markets with different pitches or buyers.

Example JSON:
```json
{
  "buckets": [
    {
      "id": "agency-ops",
      "name": "Agency operations",
      "market": "B2B",
      "industries": ["marketing agency"],
      "min_size": 15,
      "max_size": 100,
      "roles": ["COO", "Founder", "Head of Operations"],
      "pain_points": ["recurring client reporting", "manual project updates"],
      "motivation": "Save operational time and grow without increasing headcount.",
      "cadence_minutes": 15
    }
  ]
}
```

Use the provided fictional company industries if the employee is testing the mock dataset. Hard exclusions always override fit: students/interns, competitors, existing VRM customers, opt-outs, role/market/industry/size mismatches, and another employee's acquired lead. When several active employees qualify, the strongest mock relationship wins before initial ownership is created. Do not reassign existing conversations automatically.

Match real pain from the fake enrichment facts and show the explanation rather than guessing. The numeric prioritization score is separate from messaging trust. Editing an ICP with existing history should create a fresh bucket ID and reset its confidence rather than recycling an unrelated score.
