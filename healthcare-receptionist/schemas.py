from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class CallState(str, Enum):
    GREETING = "GREETING"
    INTENT_CLASSIFICATION = "INTENT_CLASSIFICATION"
    INTAKE = "INTAKE"
    BOOKING = "BOOKING"
    FAQ = "FAQ"
    TRANSFER = "TRANSFER"
    CONFIRMATION = "CONFIRMATION"
    END = "END"
    BILLING_DEPT = "BILLING_DEPT"
    EMERGENCY_DEPT = "EMERGENCY_DEPT"
    GENERAL_DEPT = "GENERAL_DEPT"


class Intent(str, Enum):
    NEW_APPOINTMENT = "new_appointment"
    EXISTING_PATIENT_QUESTION = "existing_patient_question"
    BILLING = "billing"
    EMERGENCY = "emergency"
    GENERAL_FAQ = "general_faq"
    OTHER = "other"


class PatientIntake(BaseModel):
    full_name: Optional[str] = None
    date_of_birth: Optional[str] = None
    reason_for_visit: Optional[str] = None
    insurance_provider: Optional[str] = None
    callback_number: Optional[str] = None
    preferred_department: Optional[str] = None
    preferred_date: Optional[str] = None
    preferred_time: Optional[str] = None

    def missing_fields(self) -> list[str]:
        required = ["full_name", "date_of_birth", "reason_for_visit"]
        return [f for f in required if getattr(self, f) is None]


class AppointmentRequest(BaseModel):
    department: str
    preferred_date: str
    preferred_time: str
    patient_name: str
    reason: str


class TransferRequest(BaseModel):
    department: str = Field(description="general | billing | emergency")
    call_summary: str = Field(description="Short summary of the call for the human agent")
