import json
from datetime import date, datetime

from .ports import TicketSource

TICKETS_FILE = "/data/tickets.jsonl"


class JsonlTicketSource(TicketSource):
    def in_period(self, start: date, end: date) -> list[dict]:
        selected = []
        with open(TICKETS_FILE, encoding="utf-8") as file:
            for line in file:
                ticket = json.loads(line)
                day = datetime.fromisoformat(ticket["created_at"]).date()
                if start <= day <= end:
                    selected.append(ticket)
        return selected
