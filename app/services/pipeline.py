from app.schemas import AnalyzeTicketRequest, AnalyzeTicketResponse
from app.services.fallback import analyze_ticket_fallback
from app.services.llm_service import analyze_ticket_with_llm
from app.services.preprocessor import preprocess_ticket
from app.services.sanitizer import sanitize_response


async def analyze_ticket_pipeline(
    ticket: AnalyzeTicketRequest,
) -> AnalyzeTicketResponse:
    evidence = preprocess_ticket(ticket)
    response = await analyze_ticket_with_llm(ticket, evidence)
    if response is None:
        response = analyze_ticket_fallback(ticket, evidence)
    else:
        response = response.model_copy(
            update={
                "ticket_id": ticket.ticket_id,
                "relevant_transaction_id": evidence.relevant_transaction_id,
                "evidence_verdict": evidence.evidence_verdict,
            }
        )
    return sanitize_response(response)