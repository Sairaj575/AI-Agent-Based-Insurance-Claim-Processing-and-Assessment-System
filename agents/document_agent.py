import io
import logging
import os
import re
from typing import Dict, List, Optional

import pymupdf
import pytesseract
from dotenv import load_dotenv
from langchain_groq import ChatGroq
from PIL import Image
from pydantic import BaseModel, Field

load_dotenv()

logger = logging.getLogger(__name__)


class DocumentExtractionResult(BaseModel):
    patient_name: Optional[str] = Field(
        default=None,
        description="Patient, customer, or policyholder full name found in this document, or null if not found."
    )
    billed_amount: Optional[float] = Field(
        default=None,
        description="Total billed or claimed monetary amount found in this document, or null if not found."
    )
    policy_coverage: Optional[float] = Field(
        default=None,
        description="Policy coverage or sum insured amount found in this document, or null if not found."
    )
    policy_active_status: Optional[bool] = Field(
        default=None,
        description="True if this document states the policy is active, False if inactive/expired, or null if not stated."
    )
    document_type_detected: Optional[str] = Field(
        default=None,
        description="Detected document type, e.g., medical_bill, hospital_report, identity_proof, insurance_document."
    )
    notes: str = Field(
        default="",
        description="Brief 1-sentence note about what was extracted from the document."
    )


IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff")


def _ocr_image(image: Image.Image) -> str:
    """Run Tesseract OCR on a PIL Image, returning empty string on failure."""
    try:
        return pytesseract.image_to_string(image).strip()
    except Exception as e:
        logger.warning("Tesseract OCR failed: %s", e)
        return ""


def extract_text_from_upload(file_bytes: bytes, filename: str) -> str:
    """Extract plain text from an uploaded PDF (with OCR fallback), image, or TXT file."""
    lower_name = filename.lower()
    if lower_name.endswith(".pdf"):
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
        try:
            pages = []
            for page in doc:
                text = page.get_text("text").strip()
                if not text:
                    pix = page.get_pixmap(dpi=200)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    text = _ocr_image(img)
                if text:
                    pages.append(text)
            return "\n".join(pages).strip()
        finally:
            doc.close()
    if lower_name.endswith(IMAGE_EXTENSIONS):
        img = Image.open(io.BytesIO(file_bytes))
        return _ocr_image(img)
    if lower_name.endswith(".txt"):
        return file_bytes.decode("utf-8", errors="replace").strip()
    return ""


def _fallback_extract(text: str, doc_type: str = "uploaded_document") -> DocumentExtractionResult:
    """Regex-based fallback extractor when the Groq LLM is unavailable."""
    name_match = re.search(
        r"(?:Patient(?:\s*Name)?|Policyholder(?:\s*Name)?|Customer(?:\s*Name)?|Insured(?:\s*Name)?|Name)\s*:\s*([A-Za-z .]+)",
        text,
        re.IGNORECASE,
    )
    amount_match = re.search(
        r"(?:Total(?:\s*Amount)?|Claim(?:\s*Amount)?|Bill(?:ed)?(?:\s*Amount)?|Amount)\s*:\s*(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    coverage_match = re.search(
        r"(?:Policy\s*Coverage|Coverage(?:\s*Amount)?|Sum\s*Insured)\s*:\s*(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)",
        text,
        re.IGNORECASE,
    )
    status_match = re.search(
        r"(?:Policy\s*Status|Status)\s*:\s*(Active|Inactive|Expired)",
        text,
        re.IGNORECASE,
    )

    patient_name = name_match.group(1).strip() if name_match else None
    billed_amount = float(amount_match.group(1).replace(",", "")) if amount_match else None
    policy_coverage = float(coverage_match.group(1).replace(",", "")) if coverage_match else None
    policy_active_status = None
    if status_match:
        policy_active_status = status_match.group(1).strip().lower() == "active"

    return DocumentExtractionResult(
        patient_name=patient_name,
        billed_amount=billed_amount,
        policy_coverage=policy_coverage,
        policy_active_status=policy_active_status,
        document_type_detected=doc_type,
        notes="Extracted using Python fallback parser because the Groq LLM was unavailable.",
    )


def _analyze_single_document(doc_type: str, text: str):
    """Extract structured fields from a single uploaded document with Python fallback."""
    model_name = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    prompt = f"""
    You are an insurance document verification assistant.
    Extract structured fields from the following '{doc_type}' document.
    Only extract values explicitly present in the text; return null if missing.

    Document ({doc_type}):
    {text[:4000]}
    """

    try:
        model = ChatGroq(
            model=model_name,
            temperature=0.0,
        ).with_structured_output(DocumentExtractionResult)
        extracted: DocumentExtractionResult = model.invoke(prompt)
        return extracted, "success"
    except Exception as e:
        logger.warning("Groq document extraction error for %s; using fallback parser: %s", doc_type, e)
        return _fallback_extract(text, doc_type=doc_type), "fallback"


def _find_mismatches_for_doc(claim, doc_type: str, extracted: DocumentExtractionResult) -> List[str]:
    """Cross-check one document's extracted fields against the submitted claim form."""
    mismatches = []
    label = doc_type.replace("_", " ").title()

    if extracted.patient_name:
        if extracted.patient_name.strip().lower() != claim.customer_name.strip().lower():
            mismatches.append(
                f"[{label}] Name in document ('{extracted.patient_name}') does not match "
                f"customer name ('{claim.customer_name}')."
            )

    if extracted.billed_amount is not None:
        if abs(extracted.billed_amount - claim.claim_amount) > 1.0:
            mismatches.append(
                f"[{label}] Claim/Billed amount in document (₹{extracted.billed_amount:,.2f}) does not match "
                f"claimed amount (₹{claim.claim_amount:,.2f})."
            )

    if extracted.policy_coverage is not None:
        if abs(extracted.policy_coverage - claim.policy_amount) > 1.0:
            mismatches.append(
                f"[{label}] Policy coverage in document (₹{extracted.policy_coverage:,.2f}) does not match "
                f"entered policy coverage (₹{claim.policy_amount:,.2f})."
            )

    if extracted.policy_active_status is not None:
        if extracted.policy_active_status != claim.policy_active:
            doc_status_str = "Active" if extracted.policy_active_status else "Inactive"
            form_status_str = "Active" if claim.policy_active else "Inactive"
            mismatches.append(
                f"[{label}] Policy status in document ('{doc_status_str}') does not match "
                f"entered policy status ('{form_status_str}')."
            )

    return mismatches


def document_verification_agent(claim):
    submitted_documents = set(claim.documents)
    required_documents = set(claim.required_documents)
    missing_documents = required_documents - submitted_documents

    document_texts: Dict[str, str] = getattr(claim, "document_texts", {}) or {}
    all_mismatches: List[str] = []
    statuses: List[str] = []
    merged_extracted: Dict[str, Optional[object]] = {
        "patient_name": None,
        "billed_amount": None,
        "policy_coverage": None,
        "policy_active_status": None,
        "document_type_detected": None,
        "notes": "",
    }
    has_any_extraction = False

    for doc_type, text in document_texts.items():
        if not text or not text.strip():
            continue

        extracted, status = _analyze_single_document(doc_type, text)
        statuses.append(status)
        has_any_extraction = True

        all_mismatches.extend(_find_mismatches_for_doc(claim, doc_type, extracted))

        for field in ("patient_name", "billed_amount", "policy_coverage", "policy_active_status"):
            val = getattr(extracted, field)
            if val is not None:
                merged_extracted[field] = val
        merged_extracted["document_type_detected"] = doc_type
        merged_extracted["notes"] = extracted.notes

    if not has_any_extraction:
        extraction_status = "skipped"
        extracted_data = None
    else:
        extraction_status = "success" if all(s == "success" for s in statuses) else "fallback"
        extracted_data = merged_extracted

    document_status = "Incomplete" if missing_documents else "Complete"

    return {
        "document_status": document_status,
        "missing_documents": list(missing_documents),
        "extracted_data": extracted_data,
        "mismatches": all_mismatches,
        "extraction_status": extraction_status,
    }
