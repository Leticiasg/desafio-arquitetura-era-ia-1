import json
import re

from fastapi import HTTPException

from .ports import GenerationError, TextGenerator
from .schemas import OrderData, TicketInput

ORDER_FORMAT = re.compile(r"^#\d{6}$")


def extract(ticket: TicketInput, generator: TextGenerator) -> OrderData:
    try:
        text = generator.generate("order-extraction", "extract", ticket.text)
    except GenerationError:
        raise HTTPException(
            status_code=503,
            detail="Não foi possível extrair os dados do pedido agora; tente a extração de novo mais tarde",
        )
    data = json.loads(text)
    order_number = data.get("order_number")
    if order_number is not None and not ORDER_FORMAT.match(order_number):
        raise HTTPException(status_code=502, detail="Número de pedido em formato inválido")
    return OrderData(ticket_id=ticket.ticket_id, order_number=order_number, product=data.get("product"))
