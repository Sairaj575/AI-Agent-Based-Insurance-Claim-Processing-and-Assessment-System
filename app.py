import streamlit as st
import os
from dotenv import load_dotenv

load_dotenv()

try:
    if "GROQ_API_KEY" in st.secrets:
        os.environ["GROQ_API_KEY"] = st.secrets["GROQ_API_KEY"]
except FileNotFoundError:
    pass

from schemas.claim import InsuranceClaim
from workflow.graph import claim_workflow


# Page configuration
st.set_page_config(
    page_title="AI Insurance Claim Processing",
    page_icon="📄",
    layout="wide"
)


# Application title
st.title("AI-Based Insurance Claim Processing System")
st.write(
    "Automated insurance claim analysis using "
    "multiple AI agents and LangGraph."
)

st.divider()


# Claim details form
st.header("Enter Insurance Claim Details")

available_documents = [
    "identity_proof",
    "medical_bill",
    "hospital_report"
]

PRESETS = {
    "Approve (Low Risk)": {
        "claim_id": "CLM1001",
        "customer_name": "Rahul",
        "claim_amount": 40000.0,
        "policy_amount": 100000.0,
        "policy_active": "Yes",
        "incident_description": "Hospitalization due to accident",
        "documents": list(available_documents),
    },
    "Manual Review (High Amount)": {
        "claim_id": "CLM1002",
        "customer_name": "Priya",
        "claim_amount": 90000.0,
        "policy_amount": 100000.0,
        "policy_active": "Yes",
        "incident_description": "Major orthopedic surgery",
        "documents": list(available_documents),
    },
    "Reject (Inactive Policy)": {
        "claim_id": "CLM1003",
        "customer_name": "Amit",
        "claim_amount": 40000.0,
        "policy_amount": 100000.0,
        "policy_active": "No",
        "incident_description": "Emergency room visit",
        "documents": list(available_documents),
    },
    "Manual Review (Missing Docs)": {
        "claim_id": "CLM1004",
        "customer_name": "Sneha",
        "claim_amount": 40000.0,
        "policy_amount": 100000.0,
        "policy_active": "Yes",
        "incident_description": "Outpatient diagnostic tests",
        "documents": ["identity_proof", "medical_bill"],
    },
}

# Initialize default form state and history
for key, val in PRESETS["Approve (Low Risk)"].items():
    if key not in st.session_state:
        st.session_state[key] = val

if "claim_history" not in st.session_state:
    st.session_state.claim_history = []

st.caption("Quick Demo Presets:")
preset_cols = st.columns(len(PRESETS))
for col, (label, values) in zip(preset_cols, PRESETS.items()):
    if col.button(label, width="stretch"):
        for key, val in values.items():
            st.session_state[key] = val

with st.form("claim_form"):

    col1, col2 = st.columns(2)

    with col1:
        claim_id = st.text_input(
            "Claim ID",
            key="claim_id"
        )

        customer_name = st.text_input(
            "Customer Name",
            key="customer_name"
        )

        claim_amount = st.number_input(
            "Claim Amount (₹)",
            min_value=1.0,
            key="claim_amount"
        )

    with col2:
        policy_amount = st.number_input(
            "Policy Coverage Amount (₹)",
            min_value=1.0,
            key="policy_amount"
        )

        policy_active = st.selectbox(
            "Is the insurance policy active?",
            ["Yes", "No"],
            key="policy_active"
        )

        incident_description = st.text_area(
            "Incident Description",
            key="incident_description"
        )

    st.subheader("Document Verification")

    documents = st.multiselect(
        "Select submitted documents",
        available_documents,
        key="documents"
    )

    submitted = st.form_submit_button(
        "Process Insurance Claim",
        type="primary"
    )


# Process claim
if submitted:

    if not claim_id.strip() or not customer_name.strip():
        st.error("Claim ID and customer name are required.")

    else:

        try:
            claim = InsuranceClaim(
                claim_id=claim_id.strip(),
                customer_name=customer_name.strip(),
                claim_amount=claim_amount,
                policy_amount=policy_amount,
                policy_active=(policy_active == "Yes"),
                documents=documents,
                required_documents=available_documents,
                incident_description=incident_description
            )

            with st.spinner("Processing insurance claim..."):

                result = claim_workflow.invoke({
                    "claim": claim
                })

            st.success("Claim processing completed!")

            st.divider()

            # Document verification
            st.header("1. Document Verification")

            doc_result = result["document_result"]

            st.write(
                "Document Status:",
                doc_result["document_status"]
            )

            if doc_result["missing_documents"]:
                st.warning(
                    "Missing Documents: "
                    + ", ".join(doc_result["missing_documents"])
                )
            else:
                st.success("All required documents submitted.")

            # Eligibility and risk
            st.header("2. Eligibility and Risk Assessment")

            eligibility = result["eligibility_result"]

            col1, col2, col3 = st.columns(3)

            col1.metric(
                "Eligibility",
                eligibility["eligibility"]
            )

            col2.metric(
                "Risk Score",
                eligibility["risk_score"]
            )

            col3.metric(
                "Risk Level",
                eligibility["risk_level"]
            )

            if eligibility["risk_reasons"]:
                st.write("Risk Reasons:")
                for reason in eligibility["risk_reasons"]:
                    st.write("- " + reason)

            # Claim summary
            st.header("3. Claim Summary")

            summary_res = result["summary_result"]
            structured = summary_res.get("structured_summary")

            if structured:
                st.write(structured["overview"])

                if structured.get("key_risk_factors"):
                    st.markdown("**Key Risk Factors:**")
                    for factor in structured["key_risk_factors"]:
                        st.write("- " + factor)

                if structured.get("recommended_next_steps"):
                    st.markdown("**Recommended Next Steps:**")
                    for step in structured["recommended_next_steps"]:
                        st.write("- " + step)
            else:
                st.write(summary_res["claim_summary"])

            st.caption(
                "Summary method: "
                + summary_res["status"]
            )

            # Final decision
 
            st.header("4. Final Decision")

            decision = result["decision"]

            if decision == "approve":
                st.success("Claim Recommended for Approval")

            elif decision == "reject":
                st.error("Claim Recommended for Rejection")

            else:
                st.warning("Claim Requires Manual Review")

            st.write("Reason:", result["decision_reason"])

            st.caption(
                "This is a demonstration system. Final insurance "
                "decisions require appropriate human review."
            )

            st.session_state.claim_history.append({
                "Claim ID": claim.claim_id,
                "Customer": claim.customer_name,
                "Claim Amount (₹)": claim.claim_amount,
                "Documents": doc_result["document_status"],
                "Eligibility": eligibility["eligibility"],
                "Risk Level": eligibility["risk_level"],
                "Decision": decision,
                "Summary Mode": summary_res["status"],
            })

        except Exception as e:
            st.error(f"Error processing claim: {e}")


if st.session_state.claim_history:
    st.divider()
    hist_col1, hist_col2 = st.columns([5, 1])
    with hist_col1:
        st.header("Claim Processing History")
    with hist_col2:
        if st.button("Clear History"):
            st.session_state.claim_history = []
            st.rerun()

    st.dataframe(st.session_state.claim_history, width="stretch")
