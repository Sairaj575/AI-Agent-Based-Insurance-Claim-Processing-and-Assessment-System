import textwrap
from datetime import datetime
from typing import Any, Dict

import pymupdf

from schemas.claim import InsuranceClaim


def generate_claim_report_pdf(claim: InsuranceClaim, result: Dict[str, Any]) -> bytes:
    """Generate a formatted PDF assessment report for a processed insurance claim."""
    doc = pymupdf.open()
    page_width, page_height = 595, 842  # A4
    margin_x = 50
    margin_top = 50
    margin_bottom = 50
    max_chars = 88

    page = doc.new_page(width=page_width, height=page_height)
    y = margin_top

    def ensure_space(needed: int = 24):
        nonlocal page, y
        if y + needed > page_height - margin_bottom:
            page = doc.new_page(width=page_width, height=page_height)
            y = margin_top

    def add_heading(text: str):
        nonlocal y
        ensure_space(34)
        y += 8
        page.insert_text((margin_x, y), text, fontsize=13, fontname="hebo", color=(0.1, 0.25, 0.5))
        y += 6
        page.draw_line((margin_x, y), (page_width - margin_x, y), color=(0.8, 0.8, 0.8), width=0.8)
        y += 14

    def add_line(text: str, indent: int = 0, fontsize: int = 10):
        nonlocal y
        wrapped = textwrap.wrap(text, width=max(30, max_chars - indent)) or [""]
        for line in wrapped:
            ensure_space(16)
            page.insert_text((margin_x + indent * 6, y), line, fontsize=fontsize, fontname="helv")
            y += 14

    # Title
    page.insert_text(
        (margin_x, y),
        "Insurance Claim Assessment Report",
        fontsize=18,
        fontname="hebo",
        color=(0.05, 0.15, 0.35),
    )
    y += 18
    add_line(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", fontsize=9)

    # Claim Details
    add_heading("Claim Details")
    add_line(f"Claim ID: {claim.claim_id}")
    add_line(f"Customer Name: {claim.customer_name}")
    add_line(f"Claim Amount: Rs. {claim.claim_amount:,.2f}")
    add_line(f"Policy Coverage: Rs. {claim.policy_amount:,.2f}")
    add_line(f"Policy Active: {'Yes' if claim.policy_active else 'No'}")
    add_line(f"Incident Description: {claim.incident_description}")

    # 1. Document Verification
    doc_res = result["document_result"]
    add_heading("1. Document Verification")
    add_line(f"Document Status: {doc_res['document_status']}")
    missing = doc_res.get("missing_documents") or []
    add_line(f"Missing Documents: {', '.join(missing) if missing else 'None'}")

    extracted = doc_res.get("extracted_data")
    if extracted:
        add_line(f"Extracted Patient Name: {extracted.get('patient_name') or 'Not found'}")
        billed = extracted.get("billed_amount")
        billed_str = f"Rs. {billed:,.2f}" if billed is not None else "Not found"
        add_line(f"Extracted Billed Amount: {billed_str}")
        coverage = extracted.get("policy_coverage")
        coverage_str = f"Rs. {coverage:,.2f}" if coverage is not None else "Not found"
        add_line(f"Extracted Policy Coverage: {coverage_str}")
        add_line(f"Extraction Method: {doc_res.get('extraction_status', 'skipped')}")

    mismatches = doc_res.get("mismatches") or []
    if mismatches:
        add_line("Discrepancies Detected:")
        for m in mismatches:
            add_line(f"- {m.replace('₹', 'Rs. ')}", indent=2)

    # 2. Eligibility & Risk Assessment
    elig = result["eligibility_result"]
    add_heading("2. Eligibility & Risk Assessment")
    add_line(f"Eligibility: {elig['eligibility']}")
    add_line(f"Risk Score: {elig['risk_score']}")
    add_line(f"Risk Level: {elig['risk_level']}")
    risk_reasons = elig.get("risk_reasons") or []
    if risk_reasons:
        add_line("Risk Reasons:")
        for reason in risk_reasons:
            add_line(f"- {reason}", indent=2)

    # 3. Claim Summary
    summary_res = result["summary_result"]
    structured = summary_res.get("structured_summary")
    add_heading("3. Claim Summary")
    if structured:
        add_line(structured["overview"].replace("₹", "Rs. "))
        if structured.get("key_risk_factors"):
            add_line("Key Risk Factors:")
            for factor in structured["key_risk_factors"]:
                add_line(f"- {factor.replace('₹', 'Rs. ')}", indent=2)
        if structured.get("recommended_next_steps"):
            add_line("Recommended Next Steps:")
            for step in structured["recommended_next_steps"]:
                add_line(f"- {step.replace('₹', 'Rs. ')}", indent=2)
    else:
        add_line(summary_res["claim_summary"].replace("₹", "Rs. "))
    add_line(f"Summary Method: {summary_res['status']}", fontsize=9)

    # 4. Final Decision
    add_heading("4. Final Decision")
    add_line(f"Decision: {result['decision'].upper()}")
    add_line(f"Reason: {result['decision_reason']}")
    y += 10
    add_line(
        "Disclaimer: This is an automated demonstration report. Final insurance decisions require human review.",
        fontsize=8,
    )

    try:
        return doc.tobytes()
    finally:
        doc.close()
