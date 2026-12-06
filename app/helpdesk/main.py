from fastapi import FastAPI

from . import classification, extraction, report, suggestion
from .gateway_client import GatewayTextGenerator
from .schemas import Classification, OrderData, PeriodInput, TicketInput, TopicsReport
from .tickets import JsonlTicketSource

app = FastAPI(title="Helpdesk")
# Timeouts por modo de resposta: o gateway leva até cerca de 10 s tentando os destinos.
sync_generator = GatewayTextGenerator(timeout=12)  # F1 e F4 precisam responder em até 15 s
stream_generator = GatewayTextGenerator(timeout=10)  # em streaming, vale para o intervalo entre trechos
report_generator = GatewayTextGenerator(timeout=50)  # por lote; a tarefa precisa chegar a failed em até 60 s
ticket_source = JsonlTicketSource()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/tickets/classification")
def classify_ticket(ticket: TicketInput) -> Classification:
    return classification.classify(ticket, sync_generator)


@app.post("/tickets/reply-suggestion")
def suggest_reply(ticket: TicketInput):
    return suggestion.suggest(ticket, stream_generator)


@app.post("/tickets/extraction")
def extract_order_data(ticket: TicketInput) -> OrderData:
    return extraction.extract(ticket, sync_generator)


@app.post("/reports/topics", status_code=202)
def topics_report(period: PeriodInput):
    return report.topics(period, report_generator, ticket_source)


@app.get("/reports/topics/status/{task_id}")
def topics_report_status(task_id: str):
    return report.status(task_id)


@app.get("/reports/topics/{task_id}")
def topics_report_result(task_id: str) -> TopicsReport:
    return report.result(task_id)
