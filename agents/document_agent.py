import logging
import os
import re
from typing import Dict, List, Optional

import pymupdf
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from pydantic import BaseModel, Field

load_dotenv()

logger = logging.getLogger(__name__)


class DocumentExtractionResult(BaseModel):
    patient_name: Optional[str] = Field(
        default=None,
        description="Patient or policyholder full name found in the documents, or null if not found."
    )
    billed_amount: Optional[float] = Field(
        default=None,
        description="Total billed or claimed monetary amount found in the medical bill/documents, or null if not found."
    )
    document_type_detected: Optional[str] = Field(
        default=None,
        description="Detected document type(s), e.g., medical_bill, hospital_report, identity_proof."
    )
    notes: str = Field(
        default="",
        description="Brief 1-sentence note about what was extracted from the documents."
    )


def extract_text_from_upload(file_bytes: bytes, filename: str) -> str:
    """Extract plain text from an uploaded PDF or TXT file."""
    lower_name = filename.lower()
    if lower_name.endswith(".pdf"):
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
        try:
            pages = [page.get_text("text") for page in doc]
            return "\n".join(pages).strip()
        finally:
            doc.close()
    if lower_name.endswith(".txt"):
        return file_bytes.decode("utf-8", errors="replace").strip()
    return ""


def _fallback_extract(combined_text: str) -> DocumentExtractionResult:
    """Regex-based fallback extractor when the Groq LLM is unavailable."""
    name_match = re.search(r"(?:Patient|Name)\s*:\s*([A-Za-z ]+)", combined_text, re.IGNORECASE)
    amount_match = re.search(
        r"(?:Total|Amount|Bill(?:ed)?(?:\s*Amount)?)\s*:\s*(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)",
        combined_text,
        re.IGNORECASE,
    )
    patient_name = name_match.group(1).strip() if name_match else None
    billed_amount = float(amount_match.group(1).replace(",", "")) if amount_match else None

    return DocumentExtractionResult(
        patient_name=patient_name,
        billed_amount=billed_amount,
        document_type_detected="uploaded_document",
        notes="Extracted using Python fallback parser because the Groq LLM was unavailable.",
    )


def _analyze_document_texts(document_texts: Dict[str, str]):
    """Run structured AI extraction over uploaded document texts with a Python fallback."""
    combined_sections = [
        f"--- {doc_type} ---\n{text[:4000]}"
        for doc_type, text in document_texts.items()
        if text and text.strip()
    ]
    if not combined_sections:
        return None, "skipped"

    combined_text = "\n\n".join(combined_sections)
    model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    prompt = f"""
    You are an insurance document verification assistant.
    Extract structured fields from the following uploaded claim documents.
    Only extract values explicitly present in the text; return null if missing.

    Documents:
    {combined_text}
    """

    try:
        model = ChatGroq(
            model=model_name,
            temperature=0.0,
        ).with_structured_output(DocumentExtractionResult)
        extracted: DocumentExtractionResult = model.invoke(prompt)
        return extracted, "success"
    except Exception as e:
        logger.warning("Groq document extraction error; using fallback parser: %s", e)
        return _fallback_extract(combined_text), "fallback"


def _find_mismatches(claim, extracted: Optional[DocumentExtractionResult]) -> List[str]:
    """Cross-check extracted document fields against the submitted claim form."""
    if not extracted:
        return []

    mismatches = []
    if extracted.patient_name:
        if extracted.patient_name.strip().lower() != claim.customer_name.strip().lower():
            mismatches.append(
                f"Patient name in document ('{extracted.patient_name}') does not match "
                f"customer name ('{claim.customer_name}')."
            )

    if extracted.billed_amount is not None:
        if abs(extracted.billed_amount - claim.claim_amount) > 1.0:
            mismatches.append(
                f"Billed amount in document (₹{extracted.billed_amount:,.2f}) does not match "
                f"claimed amount (₹{claim.claim_amount:,.2f})."
            )

    return mismatches


def document_verification_agent(claim):
    submitted_documents = set(claim.documents)
    required_documents = set(claim.required_documents)
    missing_documents = required_documents - submitted_documents

    extracted, extraction_status = _analyze_document_texts(
        getattr(claim, "document_texts", {}) or {}
    )
    mismatches = _find_mismatches(claim, extracted)

    document_status = "Incomplete" if missing_documents else "Complete"

    return {
        "document_status": document_status,
        "missing_documents": list(missing_documents),
        "extracted_data": extracted.model_dump() if extracted else None,
        "mismatches": mismatches,
        "extraction_status": extraction_status,
    }
