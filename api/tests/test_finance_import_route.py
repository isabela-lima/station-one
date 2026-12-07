"""A rota /finance/import/preview de ponta a ponta (multipart → JSON), sem banco real."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from database import get_db
from deps import get_current_user_id
from main import app
from test_ofx_import import BB, NUBANK_CARD


class _Result:
    def scalar_one_or_none(self):
        return None  # nenhuma carteira existente

    def scalars(self):
        return iter(())

    def scalar(self):
        return 0


class _FakeDB:
    async def execute(self, *_a, **_k):
        return _Result()


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user_id] = lambda: str(uuid4())
    app.dependency_overrides[get_db] = lambda: _FakeDB()
    yield TestClient(app)
    app.dependency_overrides.clear()


def _post(client, name, data):
    return client.post("/finance/import/preview", files={"file": (name, data)})


def test_preview_ofx_account_returns_json_with_suggestions(client):
    r = _post(client, "extrato.ofx", BB)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "ofx-account" and body["wallet"]["id"] is None
    assert body["ledger_balance"] == "74.50"  # Decimal vira texto no JSON
    assert body["ledger_date"] == "2027-01-10"
    assert {row["kind"] for row in body["rows"]} == {"expense", "transfer"}


def test_preview_card_ofx(client):
    body = _post(client, "cartao.ofx", NUBANK_CARD).json()
    assert body["source"] == "ofx-card" and body["wallet"]["type"] == "card"


@pytest.mark.parametrize("data", [b"nao e extrato", b"%PDF-1.4 quebrado", b""])
def test_preview_rejects_garbage_with_422_and_message(client, data):
    r = _post(client, "x.bin", data)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
