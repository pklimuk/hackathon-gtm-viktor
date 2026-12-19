"""Provider boundary; the only active implementation is intentionally network-free."""
from typing import Protocol

class LinkedInAdapter(Protocol):
    def connect(self, employee_id: str) -> str: ...
    def connections(self, employee_id: str) -> list[dict]: ...
    def send(self, account_id: str, contact_id: str, text: str, action: str,
             idempotency_key: str, message_number: int) -> dict: ...

class EnrichmentAdapter(Protocol):
    def lookup(self, contact_id: str) -> dict: ...

class MockEnrichment:
    def __init__(self, fixtures):
        self.contacts = {x["id"]: x for x in fixtures["contacts"]}
        self.companies = {x["id"]: x for x in fixtures["companies"]}

    def lookup(self, contact_id):
        contact = dict(self.contacts[contact_id])
        contact.pop("scenario", None)  # The agent must never see future prospect behavior.
        return {"contact": contact, "company": self.companies[contact["company_id"]]}

class MockLinkedIn:
    def __init__(self, fixtures):
        self.fixtures = fixtures
        self.contacts = {x["id"]: x for x in fixtures["contacts"]}
        self.employees = {x["id"]: x for x in fixtures["employees"]}

    def connect(self, employee_id):
        if employee_id not in self.employees:
            raise ValueError("Unknown fictional employee")
        return f"mock-linkedin:{employee_id}"

    def connections(self, employee_id):
        return [{"contact_id": c["id"], "strength": c["relationships"][employee_id]}
                for c in self.contacts.values() if employee_id in c["relationships"]]

    def send(self, account_id, contact_id, text, action, idempotency_key, message_number):
        if not account_id.startswith("mock-linkedin:") or contact_id not in self.contacts:
            raise ValueError("Only fictional mock accounts and contacts are supported")
        scenario = self.contacts[contact_id]["scenario"]
        events = []
        if message_number == 1:
            replies = {
                "interested": "This actually sounds useful. Could we see what it looks like?",
                "integrations": "Oh interesting! Would it work with Slack and our existing tools?",
                "security": "How do you isolate enterprise tenant data and which data residency guarantees can you contractually offer?",
                "not_interested": "Thanks, but not interested. Please do not contact me again."
            }
            if scenario in replies:
                events.append({"kind":"reply","delay":2,"body":replies[scenario]})
        elif action == "booking" and scenario in {"interested", "integrations"}:
            events.append({"kind":"booking","delay":2,"body":"Fictional 15-minute meeting booked."})
            if contact_id == "sarah":
                events.append({"kind":"closed_won","delay":1440,"body":"Simulated paid conversion."})
        elif scenario in {"interested","integrations"} and message_number == 2:
            events.append({"kind":"reply","delay":2,"body":"Sounds good — can you send a link to book a short call?"})
        return {"provider":"mock","receipt_id":f"mock:{idempotency_key}","events":events}

class MockCalendar:
    def __init__(self, fixtures):
        self.booking_link = fixtures["booking_link"]

    def confirm(self, contact_id, employee_id, now):
        return {"id":f"mock-booking:{contact_id}","contact_id":contact_id,
                "employee_id":employee_id,"at":now,"simulated":True}
