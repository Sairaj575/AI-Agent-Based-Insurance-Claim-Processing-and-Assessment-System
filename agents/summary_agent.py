
import json
import logging
import os
from typing import List

from dotenv import load_dotenv
from langchain_groq import ChatGroq
from pydantic import BaseModel, Field

load_dotenv()

logger = logging.getLogger(__name__)


class ClaimSummaryOutput(BaseModel):
    overview: str = Field(
        description="Concise 2-3 sentence summary of the claim, document status, and eligibility."
    )
    key_risk_factors: List[str] = Field(
        default_factory=list,
        description="Missing documents or risk reasons identified; empty if none."
    )
    recommended_next_steps: List[str] = Field(
        default_factory=list,
        description="Actionable next steps for the claim reviewer."
    )


def claim_summary_agent(claim, document_result, eligibility_result):
    model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    model = ChatGroq(
        model=model_name,
        temperature=0.2,
    ).with_structured_output(ClaimSummaryOutput)

    # Prepare claim and agent outputs for Groq
    claim_data = claim.model_dump()

    prompt = f"""
    You are an insurance claim summary assistant.

    Analyze the following insurance claim information.

    Claim Information:
    {json.dumps(claim_data, indent=2)}

    Document Verification Result:
    {json.dumps(document_result, indent=2)}

    Eligibility and Risk Assessment:
    {json.dumps(eligibility_result, indent=2)}

    Instructions:
    1. Summarize the insurance claim.
    2. Explain the document verification result.
    3. Explain the eligibility and risk assessment.
    4. Mention any missing documents or risk reasons.
    5. Do not invent information.
    6. Do not make the final approval or rejection decision.

    Generate a clear and professional summary.
    """

    try:
        response: ClaimSummaryOutput = model.invoke(prompt)

        return {
            "claim_summary": response.overview,
            "structured_summary": response.model_dump(),
            "status": "success"
        }

    except Exception as e:
        logger.warning("Groq API error; falling back to Python summary: %s", e)

        risk_factors = list(eligibility_result.get("risk_reasons", []))
        if document_result.get("missing_documents"):
            risk_factors.append(
                "Missing documents: " + ", ".join(document_result["missing_documents"])
            )

        next_steps = []
        if document_result.get("missing_documents"):
            next_steps.append("Request missing documents from the customer.")
        if eligibility_result.get("eligibility") == "Not Eligible":
            next_steps.append("Notify customer of policy ineligibility.")
        elif eligibility_result.get("risk_level") in ["Medium", "High"]:
            next_steps.append("Escalate claim for manual underwriter review.")
        else:
            next_steps.append("Proceed with standard claim approval.")

        fallback_output = ClaimSummaryOutput(
            overview=(
                f"Claim {claim.claim_id} for {claim.customer_name} (₹{claim.claim_amount:,.2f} "
                f"against ₹{claim.policy_amount:,.2f} coverage) has document status "
                f"'{document_result['document_status']}', eligibility "
                f"'{eligibility_result['eligibility']}', and {eligibility_result['risk_level']} risk "
                f"(score: {eligibility_result['risk_score']})."
            ),
            key_risk_factors=risk_factors,
            recommended_next_steps=next_steps,
        )

        return {
            "claim_summary": fallback_output.overview,
            "structured_summary": fallback_output.model_dump(),
            "status": "fallback"
        }