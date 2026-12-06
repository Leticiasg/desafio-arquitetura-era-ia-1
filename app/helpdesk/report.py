import json
import threading
from uuid import uuid4

from fastapi import HTTPException
from fastapi.responses import JSONResponse, RedirectResponse

from .ports import GenerationError, TextGenerator, TicketSource
from .schemas import PeriodInput, Topic, TopicsReport

TICKETS_PER_CALL = 150

# shortcut: estado só em memória e nunca limpo; some num restart e cresce sem limite. Trocar por um armazenamento com expiração se houver mais de uma réplica ou muito volume.
_tasks: dict[str, dict] = {}
_lock = threading.Lock()


def topics(period: PeriodInput, generator: TextGenerator, source: TicketSource) -> JSONResponse:
    if period.start > period.end:
        raise HTTPException(status_code=422, detail="A data inicial é posterior à data final")

    task_id = uuid4().hex
    _set(task_id, {"state": "pending"})
    threading.Thread(target=_run, args=(task_id, period, generator, source), daemon=True).start()
    return JSONResponse(
        status_code=202,
        content={"id": task_id, "state": "pending"},
        headers={"Location": f"/reports/topics/status/{task_id}", "Retry-After": "5"},
    )


def status(task_id: str) -> JSONResponse | RedirectResponse:
    task = _get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Tarefa de relatório não encontrada")
    if task["state"] == "done":
        return RedirectResponse(f"/reports/topics/{task_id}", status_code=303)
    return JSONResponse(task)


def result(task_id: str) -> TopicsReport:
    task = _get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Relatório não encontrado")
    if task["state"] != "done":
        raise HTTPException(status_code=404, detail="O relatório ainda não está pronto")
    return task["report"]


def _run(task_id: str, period: PeriodInput, generator: TextGenerator, source: TicketSource) -> None:
    batch_number, batch_total = 0, 0
    try:
        selected = source.in_period(period.start, period.end)
        batch_total = -(-len(selected) // TICKETS_PER_CALL)
        _set(task_id, {"state": "running", "progress": f"0/{len(selected)}"})

        # O mês inteiro não cabe numa chamada: processa em lotes, um depois do outro.
        totals: dict[str, dict] = {}
        for first in range(0, len(selected), TICKETS_PER_CALL):
            batch_number += 1
            batch = selected[first:first + TICKETS_PER_CALL]
            content = "\n".join(f"[{t['id']}] {t['text']}" for t in batch)
            answer = json.loads(generator.generate("topics-report", "topics", content))
            for item in answer["topics"]:
                current = totals.setdefault(item["topic"], {"count": 0, "examples": []})
                current["count"] += item["count"]
                current["examples"] = (current["examples"] + item["examples"])[:3]
            _set(task_id, {"state": "running", "progress": f"{first + len(batch)}/{len(selected)}"})

        items = [Topic(topic=name, **data) for name, data in totals.items()]
        items.sort(key=lambda t: (-t.count, t.topic))
        report = TopicsReport(start=period.start, end=period.end, total_tickets=len(selected), topics=items)
        _set(task_id, {"state": "done", "report": report})
    except GenerationError:
        reason = f"Os modelos não responderam ao processar o lote {batch_number} de {batch_total}"
        _set(task_id, {"state": "failed", "reason": reason})
    # Qualquer outro erro também encerra a tarefa, para ela nunca ficar presa em running.
    except Exception:
        _set(task_id, {"state": "failed", "reason": "Erro interno ao gerar o relatório"})


def _set(task_id: str, task: dict) -> None:
    with _lock:
        _tasks[task_id] = task


def _get(task_id: str) -> dict | None:
    with _lock:
        return _tasks.get(task_id)
