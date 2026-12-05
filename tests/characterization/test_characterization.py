"""Testes de caracterização: fixam o que a aplicação recebida (v1) responde hoje.

Cada arquivo em cases/ guarda uma requisição e a resposta observada na v1, pela borda.
O teste repete a requisição e exige o mesmo status e o mesmo corpo, campo a campo.
"""
import json
import os
import pathlib

import httpx
import pytest

EDGE = os.environ.get("EDGE_URL", "http://localhost:8000")
PROVIDER = os.environ.get("PROVIDER_URL", "http://localhost:8090")
CASES = sorted((pathlib.Path(__file__).parent / "cases").glob("*.json"))


@pytest.fixture(scope="session")
def client():
    # O provider precisa estar em modo normal: um modo de falha deixado por outro teste mudaria as respostas.
    httpx.post(f"{PROVIDER}/admin/reset", timeout=10).raise_for_status()
    # A borda corta em 30 s; o timeout aqui só evita que o teste fique preso se algo mudar.
    with httpx.Client(base_url=EDGE, timeout=60) as c:
        yield c


@pytest.mark.parametrize("case_file", CASES, ids=[p.stem for p in CASES])
def test_resposta_igual_a_v1(client, case_file):
    case = json.loads(case_file.read_text(encoding="utf-8"))
    response = client.post(case["path"], json=case["request"])
    assert response.status_code == case["status"]
    assert response.json() == case["body"]


def test_todas_as_features_estao_cobertas():
    paths = {json.loads(p.read_text(encoding="utf-8"))["path"] for p in CASES}
    assert paths == {"/tickets/classification", "/tickets/reply-suggestion",
                     "/tickets/extraction", "/reports/topics"}
