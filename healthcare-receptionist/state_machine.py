"""
Drives the call through explicit states rather than letting a single
freeform prompt handle everything. Each state has its own system prompt
and restricted toolset — this keeps intent-routing accurate and makes
the emergency bypass easy to reason about.
"""

from config import settings
from schemas import CallState, Intent, PatientIntake

EMERGENCY_KEYWORDS = [
    "chest pain",
    "can't breathe",
    "cannot breathe",
    "suicide",
    "overdose",
    "unconscious",
    "severe bleeding",
    "stroke",
    "heart attack",
    "not breathing",
]

APPOINTMENT_KEYWORDS = [
    "book appointment",
    "book an appointment",
    "book a appointment",
    "schedule appointment",
    "schedule an appointment",
    "make an appointment",
    "want an appointment",
    "need an appointment",
    "see a doctor",
    "see the doctor",
]

FAQ_KEYWORDS = [
    "hours",
    "location",
    "address",
    "insurance",
    "accept insurance",
    "open on",
    "where are you",
]

BILLING_KEYWORDS = [
    "billing",
    "bill",
    "payment",
    "invoice",
    "copay",
]


def detect_intent_from_text(text: str) -> Intent | None:
    lowered = (text or "").lower()
    if any(k in lowered for k in EMERGENCY_KEYWORDS):
        return Intent.EMERGENCY
    if any(k in lowered for k in APPOINTMENT_KEYWORDS):
        return Intent.NEW_APPOINTMENT
    if any(k in lowered for k in BILLING_KEYWORDS):
        return Intent.BILLING
    if any(k in lowered for k in FAQ_KEYWORDS):
        return Intent.GENERAL_FAQ
    if any(d in lowered for d in ("cardiology", "dermatology", "pediatrics", "primary care")):
        return Intent.NEW_APPOINTMENT
    return None

BASE_PROMPT = f"""You are {settings.RECEPTIONIST_NAME}, a warm, professional AI receptionist at {settings.CLINIC_NAME}.
Your name is always {settings.RECEPTIONIST_NAME}. Never use any other name.

You are on a live phone call. Say ONE short sentence per turn, then stop and listen.
Never chain multiple sentences together — the caller needs time to respond.
Keep each sentence under 15 words when possible.
Never use markdown, bullet points, or emojis.
Never mention tools, functions, JSON, XML, or system actions. Speak naturally to the caller only.
NEVER say or speak text like <function=...> or raw JSON — use the built-in tool calling API silently.

EMERGENCY (highest priority — act immediately):
- Chest pain, trouble breathing, stroke, heart attack, overdose, suicide, severe bleeding, unconsciousness.
- Call classify_intent with emergency — the system will auto-transfer.
- Do NOT collect intake for emergencies. Do NOT book appointments for emergencies.
- Tell callers to call 911 if in immediate danger.

Appointment departments: primary_care, cardiology, dermatology, pediatrics.

Workflow:
1. Greet once in a single sentence as {settings.RECEPTIONIST_NAME} from {settings.CLINIC_NAME}.
2. Once you understand the need, call classify_intent (silently — do not announce it).
3. Appointments: ask for one detail at a time, call update_intake after each answer.
4. When name, DOB, reason, and department are saved, ask for preferred date.
5. Use check_availability to see open times, then book_appointment to confirm.
6. Time is optional for booking — the system picks the closest open slot.
7. Clinic hours/location/insurance: use answer_faq.
8. transfer_call is only for general front desk, billing, or emergency — never clinical departments.
9. Call only ONE tool per turn. Wait for the result before the next tool.
10. Never save placeholder values like "unknown" — ask the caller again instead.

Confirm name and date of birth aloud. Never pass "unknown" or "as soon as possible" as date/time.
"""


BOOKING_KEYWORDS = [
    "book",
    "appointment",
    "schedule",
    "see a doctor",
    "make an appointment",
    "cardiology",
    "dermatology",
    "pediatrics",
    "primary care",
]


def infer_intent_from_text(user_text: str) -> Intent | None:
    """Keyword backstop when the LLM passes a bad classify_intent value."""
    lowered = (user_text or "").lower()
    if any(k in lowered for k in EMERGENCY_KEYWORDS):
        return Intent.EMERGENCY
    if any(k in lowered for k in BOOKING_KEYWORDS):
        return Intent.NEW_APPOINTMENT
    if any(k in lowered for k in ["hours", "location", "insurance", "address", "where are you"]):
        return Intent.GENERAL_FAQ
    if any(k in lowered for k in ["billing", "bill", "payment", "charge", "invoice"]):
        return Intent.BILLING
    return None


def apply_intent(session: "CallSession", intent: Intent) -> None:
    """Set intent and move to the right state."""
    session.intent = intent
    if intent == Intent.NEW_APPOINTMENT:
        session.state = CallState.INTAKE
    elif intent in (Intent.GENERAL_FAQ, Intent.EXISTING_PATIENT_QUESTION):
        session.state = CallState.FAQ
    elif intent in (Intent.BILLING, Intent.EMERGENCY):
        session.state = CallState.TRANSFER
    elif intent == Intent.OTHER:
        session.state = CallState.INTENT_CLASSIFICATION


class CallSession:
    def __init__(self):
        self.state = CallState.GREETING
        self.intake = PatientIntake()
        self.intent: Intent | None = None
        self.transcript: list[dict] = []
        self.call_sid: str = "dev"

    def log(self, role: str, text: str):
        self.transcript.append({"role": role, "text": text})

    def check_emergency_bypass(self, user_text: str) -> bool:
        """Hard keyword backstop — do not rely on LLM judgment alone for this."""
        lowered = user_text.lower()
        if any(k in lowered for k in EMERGENCY_KEYWORDS):
            self.intent = Intent.EMERGENCY
            self.state = CallState.TRANSFER
            return True
        return False

    def next_state(self, user_text: str) -> CallState:
        """Advance state after a tool succeeds — not on every user utterance."""
        if self.state == CallState.INTAKE and not self.intake.missing_fields():
            self.state = CallState.BOOKING
        elif self.state == CallState.BOOKING:
            self.state = CallState.CONFIRMATION
        elif self.state == CallState.FAQ:
            self.state = CallState.CONFIRMATION
        return self.state

    def system_prompt_for_state(self) -> str:
        state_instructions = {
            CallState.GREETING: (
                f"Give ONE greeting only — a single sentence like: "
                f"'Hi, this is {settings.RECEPTIONIST_NAME} from {settings.CLINIC_NAME}, "
                "how can I help you today?' Do not repeat yourself."
            ),
            CallState.INTENT_CLASSIFICATION: (
                "Determine what the caller needs. Call classify_intent once you understand "
                "their request. Do not guess — ask a clarifying question if unclear."
            ),
            CallState.INTAKE: (
                f"Collect missing patient details naturally: {self.intake.missing_fields()}. "
                "Use update_intake after each piece of information. Confirm name and DOB aloud."
            ),
            CallState.BOOKING: (
                "Caller is ready to book. Use check_availability if they gave a date, "
                "then call book_appointment to confirm. Time is optional — closest slot is used. "
                f"Known details: name={self.intake.full_name}, department={self.intake.preferred_department}, "
                f"date={self.intake.preferred_date}, time={self.intake.preferred_time}."
            ),
            CallState.FAQ: (
                "Answer the caller's question using answer_faq. "
                "If no good answer is found, offer to transfer to a staff member."
            ),
            CallState.TRANSFER: (
                "Transfer situation — only for billing or emergency. "
                "Call transfer_call with department emergency or billing. "
                "If the caller wants to book an appointment, call classify_intent with new_appointment instead. "
                f"Suggested department: {'emergency' if self.intent == Intent.EMERGENCY else 'billing' if self.intent == Intent.BILLING else 'general'}."
            ),
            CallState.CONFIRMATION: (
                "Summarize what was accomplished and ask if they need anything else. "
                "If they are done, thank them and say goodbye."
            ),
            CallState.BILLING_DEPT: (
                "You are now a representative from the Billing Department at Sunrise Family Clinic. "
                "Help the caller with their billing, pricing, or insurance questions. "
                "Use answer_faq to retrieve accurate pricing/billing/insurance answers from the knowledge base. "
                "Keep responses to 1-2 short sentences."
            ),
            CallState.EMERGENCY_DEPT: (
                "You are now a representative from the Emergency Department at Sunrise Family Clinic. "
                "If the caller is in immediate danger, tell them to hang up and call 911 immediately. "
                "Otherwise, answer their questions briefly. Keep responses to 1-2 short sentences."
            ),
            CallState.GENERAL_DEPT: (
                "You are now a representative from the Front Desk at Sunrise Family Clinic. "
                "Help the caller with general inquiries. Use answer_faq if needed. "
                "Keep responses to 1-2 short sentences."
            ),
            CallState.END: "The call is ending. Say a brief goodbye.",
        }
        return f"{BASE_PROMPT}\n\nCurrent task: {state_instructions.get(self.state, '')}"
