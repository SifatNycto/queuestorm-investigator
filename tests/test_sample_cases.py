import json
from pathlib import Path

import pytest

from app.schemas import AnalyzeTicketRequest, AnalyzeTicketResponse
from app.services import pipeline
from app.services.preprocessor import preprocess_ticket

_ROOT = Path(__file__).parents[1]
_SAMPLE_PACK_PATH = _ROOT / "docs" / "SUST_Preli_Sample_Cases.json"
_OUTPUT_PATH = _ROOT / "outputs" / "sample_outputs.json"


@pytest.mark.asyncio
async def test_all_sample_cases_run_offline_and_write_outputs(monkeypatch) -> None:
    sample_pack = json.loads(_SAMPLE_PACK_PATH.read_text(encoding="utf-8"))

    async def no_llm(_ticket, _evidence):
        return None

    monkeypatch.setattr(pipeline, "analyze_ticket_with_llm", no_llm)
    outputs: list[dict[str, object]] = []

    for case in sample_pack["cases"]:
        ticket = AnalyzeTicketRequest.model_validate(case["input"])
        response = await pipeline.analyze_ticket_pipeline(ticket)
        expected = case["expected_output"]
        result = AnalyzeTicketResponse.model_validate(response.model_dump())

        assert result.ticket_id == expected["ticket_id"]
        assert result.relevant_transaction_id == expected["relevant_transaction_id"]
        assert result.evidence_verdict.value == expected["evidence_verdict"]
        assert result.case_type.value == expected["case_type"]
        assert result.severity.value == expected["severity"]
        assert result.department.value == expected["department"]
        assert result.customer_reply.strip()

        outputs.append(
            {
                "case_id": case["id"],
                "output": result.model_dump(mode="json"),
            }
        )

    _OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    _OUTPUT_PATH.write_text(
        json.dumps(outputs, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    assert json.loads(_OUTPUT_PATH.read_text(encoding="utf-8")) == outputs


@pytest.mark.asyncio
async def test_pipeline_preserves_preprocessor_evidence(monkeypatch) -> None:
    sample_pack = json.loads(_SAMPLE_PACK_PATH.read_text(encoding="utf-8"))
    ticket = AnalyzeTicketRequest.model_validate(sample_pack["cases"][0]["input"])

    async def wrong_llm_result(_ticket, _evidence):
        return AnalyzeTicketResponse(
            ticket_id="wrong-ticket",
            relevant_transaction_id="wrong-transaction",
            evidence_verdict="insufficient_data",
            case_type="wrong_transfer",
            severity="high",
            department="dispute_resolution",
            agent_summary="LLM result.",
            recommended_next_action="Review.",
            customer_reply="Please use official support channels.",
            human_review_required=True,
        )

    monkeypatch.setattr(pipeline, "analyze_ticket_with_llm", wrong_llm_result)

    response = await pipeline.analyze_ticket_pipeline(ticket)
    evidence = preprocess_ticket(ticket)

    assert response.ticket_id == ticket.ticket_id
    assert response.relevant_transaction_id == evidence.relevant_transaction_id
    assert response.evidence_verdict == evidence.evidence_verdict