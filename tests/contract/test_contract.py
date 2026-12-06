"""Testes do contrato novo: F1 e F4 síncronas, F2 em streaming por SSE, F3 assíncrona.

Usam os casos gravados em tests/characterization/cases/ só como valores esperados.
Rodam pela borda, com tests/characterization/requirements.txt.
"""
import json
import os
import pathlib
import time

import httpx
import pytest

EDGE = os.environ.get("EDGE_URL", "http://localhost:8000")
PROVIDER = os.environ.get("PROVIDER_URL", "http://localhost:8090")
CASES_DIR = pathlib.Path(__file__).parent.parent / "characterization" / "cases"
REPORT_LIMIT_SECONDS = 60


def load_cases(prefix):
    files = sorted(CASES_DIR.glob(f"{prefix}_*.json"))
    return [json.loads(p.read_text(encoding="utf-8")) for p in files], [p.stem for p in files]


def case(name):
    return json.loads((CASES_DIR / f"{name}.json").read_text(encoding="utf-8"))


def reset_provider():
    httpx.post(f"{PROVIDER}/admin/reset", timeout=10).raise_for_status()


def set_failure(**failure):
    httpx.post(f"{PROVIDER}/admin/failures", json=failure, timeout=10).raise_for_status()


def parse_sse(text):
    events = []
    for block in text.strip().split("\n\n"):
        name, data = "message", None
        for line in block.split("\n"):
            if line.startswith("event: "):
                name = line[len("event: "):]
            elif line.startswith("data: "):
                data = json.loads(line[len("data: "):])
        events.append((name, data))
    return events


@pytest.fixture
def client():
    # Cada teste começa e termina com o provider em modo normal.
    reset_provider()
    with httpx.Client(base_url=EDGE, timeout=90) as c:
        yield c
    reset_provider()


SYNC_CASES, SYNC_IDS = load_cases("f1")
F4_CASES, F4_IDS = load_cases("f4")


@pytest.mark.parametrize("recorded", SYNC_CASES + F4_CASES, ids=SYNC_IDS + F4_IDS)
def test_f1_f4_iguais_aos_casos_gravados(client, recorded):
    response = client.post(recorded["path"], json=recorded["request"])
    assert response.status_code == recorded["status"]
    assert response.json() == recorded["body"]


@pytest.mark.parametrize("name", ["f2_tk00002", "f2_tk00023"])
def test_f2_streaming_reproduz_a_sugestao(client, name):
    recorded = case(name)
    response = client.post(recorded["path"], json=recorded["request"])
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")

    events = parse_sse(response.text)
    chunks = [data["chunk"] for event, data in events if event == "message"]
    assert "".join(chunks) == recorded["body"]["suggestion"]
    assert events[-1] == ("end", {"ticket_id": recorded["body"]["ticket_id"]})


def test_f2_erro_de_entrada_continua_422(client):
    recorded = case("f2_erro_sem_ticket_id")
    response = client.post(recorded["path"], json=recorded["request"])
    assert response.status_code == recorded["status"]
    assert response.json() == recorded["body"]


def start_report(client, request):
    response = client.post("/reports/topics", json=request)
    assert response.status_code == 202
    body = response.json()
    assert body["state"] == "pending"
    assert response.headers["location"] == f"/reports/topics/status/{body['id']}"
    assert int(response.headers["retry-after"]) > 0
    return response


def poll_status(client, accepted, done):
    """Consulta o status, seguindo o Retry-After, até done(resposta) ou o limite total."""
    deadline = time.monotonic() + REPORT_LIMIT_SECONDS
    wait = int(accepted.headers["retry-after"])
    while True:
        response = client.get(accepted.headers["location"])
        if done(response):
            return response
        assert response.status_code == 200
        assert response.json()["state"] in {"pending", "running"}
        assert time.monotonic() + wait < deadline, "relatório não terminou dentro do limite"
        time.sleep(wait)


def test_f3_assincrona_reproduz_o_relatorio(client):
    recorded = case("f3_dois_dias")
    accepted = start_report(client, recorded["request"])

    finished = poll_status(client, accepted, lambda r: r.status_code == 303)
    report_id = accepted.json()["id"]
    assert finished.headers["location"] == f"/reports/topics/{report_id}"

    result = client.get(finished.headers["location"])
    assert result.status_code == 200
    assert result.json() == recorded["body"]


@pytest.mark.parametrize("name", ["f3_erro_data_invalida", "f3_erro_periodo_invertido"])
def test_f3_erros_de_entrada_continuam_422(client, name):
    recorded = case(name)
    response = client.post(recorded["path"], json=recorded["request"])
    assert response.status_code == recorded["status"]
    assert response.json() == recorded["body"]


def test_f3_status_de_id_inexistente_da_404(client):
    assert client.get("/reports/topics/status/naoexiste").status_code == 404


def test_modelos_grandes_fora_f4_503_e_f1_200(client):
    set_failure(provider="openai", model="gpt-fake-large", mode="error_500")
    set_failure(provider="anthropic", model="claude-fake-large", mode="error_500")

    f4 = case("f4_tk00030_pedido_e_produto")
    response = client.post(f4["path"], json=f4["request"])
    assert response.status_code == 503
    assert response.json()["detail"]

    f1 = case("f1_tk00002_product_defect")
    response = client.post(f1["path"], json=f1["request"])
    assert response.status_code == 200


def test_f2_erro_no_meio_do_stream_termina_com_evento_error(client):
    set_failure(provider="anthropic", mode="midstream_error")
    recorded = case("f2_tk00002")
    response = client.post(recorded["path"], json=recorded["request"])
    assert response.status_code == 200

    events = parse_sse(response.text)
    assert any(event == "message" for event, _ in events[:-1])
    assert events[-1] == ("error", {"ticket_id": recorded["body"]["ticket_id"],
                                    "message": "A geração foi interrompida"})


def test_f3_providers_fora_chega_a_failed(client):
    set_failure(provider="openai", mode="error_500")
    set_failure(provider="anthropic", mode="error_500")
    accepted = start_report(client, case("f3_dois_dias")["request"])

    finished = poll_status(client, accepted, lambda r: r.status_code == 200 and r.json()["state"] == "failed")
    assert finished.json()["reason"]
