from .ports import TextGenerator
from .schemas import ReplySuggestion, TicketInput


def suggest(ticket: TicketInput, generator: TextGenerator) -> ReplySuggestion:
    text = generator.generate("reply-suggestion", "suggest", ticket.text)
    return ReplySuggestion(ticket_id=ticket.ticket_id, suggestion=text)
