"""Deterministic policy. LLM judgments cannot override these constraints."""
import re

TRUST_THRESHOLD = .75
MAX_OUTGOING_PER_THREAD = 3

def evaluate(profile, bucket):
    c, co = profile["contact"], profile["company"]
    role = c["role"].lower()
    if any(x in role for x in ("student", "intern", "trainee")):
        return False, "Student or early-career role", 0
    if co["competitor"]:
        return False, "Competitor", 0
    if co["existing_customer"]:
        return False, "Existing VRM customer", 0
    if co["market"].upper() != bucket["market"].upper():
        return False, "Outside B2B/B2C target", 0
    if co["industry"].lower() not in [i.lower() for i in bucket["industries"]]:
        return False, "Industry outside ICP", 0
    if not bucket["min_size"] <= co["size"] <= bucket["max_size"]:
        return False, "Company size outside ICP", 0
    if role not in [r.lower() for r in bucket["roles"]]:
        return False, "Role outside ICP", 0
    def tokens(value):
        return {re.sub(r"(ing|s)$", "", w) for w in re.findall(r"[a-z]+",value.lower()) if len(w)>3}
    target=set().union(*(tokens(p) for p in bucket["pain_points"]))
    matched=[need for need in co["needs"] if tokens(need) & target]
    if not matched:
        return False, "No explicit company pain signal matches this ICP", 0
    pain_score=min(20,12+4*(len(matched)-1))
    return True, f"Matches {bucket['name']}: {co['industry']}, {co['size']} employees, {c['role']}; matched pain: {', '.join(matched)}", 60+pain_score

def update_trust(score, action):
    """Operational trust score, not a statistically calibrated likelihood."""
    return round(max(0, min(1, score + (0.25 if action == "approve" else -0.35))), 2)

def looks_like_opt_out(text):
    text = text.lower()
    return any(s in text for s in ("not interested", "do not contact", "don't contact", "unsubscribe", "stop messaging", "no thanks"))
