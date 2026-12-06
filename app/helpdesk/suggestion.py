import json
from collections.abc import Iterator

from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from .ports import GenerationError, TextGenerator
from .schemas import TicketInput


def suggest(ticket: TicketInput, generator: TextGenerator) -> StreamingResponse:
    try:
        chunks = generator.stream("reply-suggestion", "suggest", ticket.text)
    except GenerationError:
        raise HTTPException(status_code=503, detail="Não foi possível gerar a sugestão de resposta agora")
    return StreamingResponse(
        _events(ticket.ticket_id, chunks),
        media_type="text/event-stream",
        # X-Accel-Buffering: no faz o nginx repassar cada trecho sem segurar.
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def _events(ticket_id: str, chunks: Iterator[str]) -> Iterator[str]:
    try:
        for chunk in chunks:
            yield _event({"chunk": chunk})
    except GenerationError:
        yield _event({"ticket_id": ticket_id, "message": "A geração foi interrompida"}, "error")
        return
    yield _event({"ticket_id": ticket_id}, "end")


def _event(data: dict, name: str | None = None) -> str:
    prefix = f"event: {name}\n" if name else ""
    return f"{prefix}data: {json.dumps(data, ensure_ascii=False)}\n\n"
