from fastapi.testclient import TestClient

from app.main import app
from app.services import pipeline


client = TestClient(app)


def test_health_returns_ok() -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_analyze_ticket_returns_pipeline_response(monkeypatch) -> None:
    async def no_llm(_ticket, _evidence):
        return None

    monkeypatch.setattr(pipeline, "analyze_ticket_with_llm", no_llm)
    response = client.post(
        "/analyze-ticket",
        json={"ticket_id": "TKT-123", "complaint": "A payment failed."},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["ticket_id"] == "TKT-123"
    assert body["case_type"] == "payment_failed"
    assert body["evidence_verdict"] == "insufficient_data"


def test_analyze_ticket_returns_400_for_malformed_or_missing_fields() -> None:
    malformed = client.post(
        "/analyze-ticket",
        content='{"ticket_id":',
        headers={"content-type": "application/json"},
    )
    missing = client.post("/analyze-ticket", json={"ticket_id": "TKT-123"})

    assert malformed.status_code == 400
    assert missing.status_code == 400


def test_analyze_ticket_returns_422_for_invalid_complaints() -> None:
    empty = client.post(
        "/analyze-ticket",
        json={"ticket_id": "TKT-123", "complaint": "  \n"},
    )
    invalid_enum = client.post(
        "/analyze-ticket",
        json={
            "ticket_id": "TKT-123",
            "complaint": "A payment failed.",
            "language": "fr",
        },
    )

    assert empty.status_code == 422
    assert invalid_enum.status_code == 422


def test_unexpected_error_returns_safe_500(monkeypatch) -> None:
    async def fail_analysis(ticket) -> dict[str, str]:
        raise RuntimeError("sensitive internal details")

    route = next(
        route for route in app.routes if getattr(route, "path", None) == "/analyze-ticket"
    )
    monkeypatch.setattr(route.dependant, "call", fail_analysis)
    safe_client = TestClient(app, raise_server_exceptions=False)

    response = safe_client.post(
        "/analyze-ticket",
        json={"ticket_id": "TKT-123", "complaint": "A payment failed."},
    )

    assert response.status_code == 500
    assert response.json() == {
        "error": "An internal error occurred while processing the ticket."
    }
    assert "sensitive internal details" not in response.text