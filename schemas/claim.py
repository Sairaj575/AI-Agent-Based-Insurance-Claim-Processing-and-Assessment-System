from pydantic import BaseModel, Field
from typing import Dict, List


class InsuranceClaim(BaseModel):

    claim_id: str

    customer_name: str

    claim_amount: float = Field(gt=0)

    policy_amount: float = Field(gt=0)

    policy_active: bool

    documents: List[str]

    required_documents: List[str]

    incident_description: str

    document_texts: Dict[str, str] = Field(default_factory=dict)