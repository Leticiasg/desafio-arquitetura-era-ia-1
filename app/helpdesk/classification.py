import json

from fastapi import HTTPException

from .ports import GenerationError, TextGenerator
from .schemas import Classification, TicketInput

CATEGORIES = {"delivery", "payment", "exchange_return", "product_defect", "other"}
PRIORITIES = {"low", "medium", "high"}


def classify(ticket: TicketInput, generator: TextGenerator) -> Classification:
    try:
        text = generator.generate("ticket-classification", "classify", ticket.text)
    except GenerationError:
        raise HTTPException(status_code=503, detail="Não foi possível classificar o ticket agora")
    data = json.loads(text)
    if data.get("category") not in CATEGORIES or data.get("priority") not in PRIORITIES:
        raise HTTPException(status_code=502, detail="Classificação fora dos valores permitidos")
    return Classification(ticket_id=ticket.ticket_id, **data)
