"""Pipecat-compatible async tool handlers for the healthcare receptionist."""

from __future__ import annotations

from typing import Literal

import aiohttp
from loguru import logger
from pipecat.services.llm_service import FunctionCallParams

from config import settings
from schemas import CallState, Intent
from state_machine import (
    CallSession,
    EMERGENCY_KEYWORDS,
    apply_intent,
    detect_intent_from_text,
)
from tools.booking import handle_book_appointment, handle_check_availability
from tools.faq import handle_answer_faq
from tools.routing import get_transfer_number
from tools.validators import (
    extract_date_time_from_speech,
    is_valid_field,
    sanitize_date,
    sanitize_time,
)

TRANSFER_DEPARTMENTS = frozenset({"general", "billing", "emergency"})
CLINIC_DEPARTMENTS = frozenset({"primary_care", "cardiology", "dermatology", "pediatrics"})


def _is_emergency_text(text: str) -> bool:
    lowered = (text or "").lower()
    return any(k in lowered for k in EMERGENCY_KEYWORDS)


def _normalize_intent(raw_intent: str) -> Intent:
    normalized = (raw_intent or "").strip().lower().replace(" ", "_").replace("-", "_")
    alias_map = {
        "new_appointment": Intent.NEW_APPOINTMENT,
        "book_appointment": Intent.NEW_APPOINTMENT,
        "book": Intent.NEW_APPOINTMENT,
        "appointment": Intent.NEW_APPOINTMENT,
        "schedule_appointment": Intent.NEW_APPOINTMENT,
        "schedule": Intent.NEW_APPOINTMENT,
        "existing_patient_question": Intent.EXISTING_PATIENT_QUESTION,
        "patient_question": Intent.EXISTING_PATIENT_QUESTION,
        "billing": Intent.BILLING,
        "billing_question": Intent.BILLING,
        "emergency": Intent.EMERGENCY,
        "urgent": Intent.EMERGENCY,
        "general_faq": Intent.GENERAL_FAQ,
        "faq": Intent.GENERAL_FAQ,
        "answer_faq": Intent.GENERAL_FAQ,
        "other": Intent.OTHER,
        "transfer_call": Intent.OTHER,
    }
    if normalized in alias_map:
        return alias_map[normalized]
    return detect_intent_from_text(raw_intent) or Intent.OTHER


def _normalize_clinic_department(raw_department: str) -> str:
    normalized = (raw_department or "").strip().lower().replace(" ", "_")
    alias_map = {
        "primary_care": "primary_care",
        "general": "primary_care",
        "cardiology": "cardiology",
        "dermatology": "dermatology",
        "pediatrics": "pediatrics",
        "pediatric": "pediatrics",
    }
    return alias_map.get(normalized, "primary_care")


def _normalize_date(raw_date: str) -> str:
    return sanitize_date(raw_date) or ""


def _apply_intent_to_state(session: CallSession, intent: Intent) -> None:
    apply_intent(session, intent)


async def _execute_transfer(call_sid: str, department: str, call_summary: str) -> dict:
    dept = (department or "general").strip().lower()
    if dept in CLINIC_DEPARTMENTS:
        dept = "general"
    if dept not in TRANSFER_DEPARTMENTS:
        dept = "general"

    number = get_transfer_number(dept)
    if settings.DEMO_MODE or not number or call_sid == "dev":
        if dept == "emergency":
            return {
                "success": True,
                "transferred": False,
                "simulated": True,
                "demo_mode": True,
                "department": dept,
                "spoken_instruction": (
                    "Tell the caller you are transferring them to our emergency department simulator. "
                    "The system will transition your role automatically. Please hold briefly."
                ),
                "call_summary": call_summary,
            }

        if dept == "billing":
            return {
                "success": True,
                "transferred": False,
                "simulated": True,
                "demo_mode": True,
                "department": dept,
                "spoken_instruction": (
                    "Tell the caller you are transferring them to our billing department simulator. "
                    "The system will transition your role automatically. Please hold briefly."
                ),
                "call_summary": call_summary,
            }

        return {
            "success": True,
            "transferred": False,
            "simulated": True,
            "demo_mode": True,
            "department": dept,
            "spoken_instruction": (
                "Tell the caller you are transferring them to the front desk simulator. "
                "The system will transition your role automatically. Please hold briefly."
            ),
            "call_summary": call_summary,
        }

    transferred = await _twilio_transfer(call_sid, number)
    return {
        "success": transferred,
        "transferred": transferred,
        "department": dept,
        "dial_number": number,
        "spoken_instruction": "Tell the caller you are connecting them now. Please hold.",
        "call_summary": call_summary,
    }


def create_tools(session: CallSession, context_holder: list, llm_holder: list = None, call_sid: str = "dev"):
    """Return tool functions bound to the current call session."""
    all_handlers: list = []
    _prompt_key: dict = {"value": None}

    def refresh() -> None:
        ctx = context_holder[0] if context_holder else None
        if ctx is None:
            return
        key = (
            session.state.value,
            session.intent.value if session.intent else None,
            tuple(session.intake.missing_fields()),
            session.intake.preferred_date,
            session.intake.preferred_department,
        )
        if key == _prompt_key["value"]:
            return
        _prompt_key["value"] = key
        new_prompt = session.system_prompt_for_state()
        ctx.add_message(
            {"role": "developer", "content": new_prompt}
        )
        if llm_holder and len(llm_holder) > 0 and llm_holder[0]:
            try:
                llm_holder[0]._settings.system_instruction = new_prompt
                logger.info(f"Updated active LLM system instruction for state: {session.state.value}")
            except Exception as exc:
                logger.warning(f"Could not update active LLM settings: {exc}")

    async def classify_intent(
        params: FunctionCallParams,
        intent: str,
    ):
        """Classify what the caller needs. Use new_appointment for booking, emergency for urgent symptoms. intent must be one of: new_appointment, existing_patient_question, billing, emergency, general_faq, other."""
        try:
            mapped = _normalize_intent(intent)
            if _is_emergency_text(session.intake.reason_for_visit or ""):
                mapped = Intent.EMERGENCY

            if mapped == Intent.EMERGENCY:
                session.intent = mapped
                session.state = CallState.TRANSFER
                refresh()
                transfer = await _execute_transfer(
                    call_sid,
                    "emergency",
                    session.intake.reason_for_visit or "Emergency reported by caller",
                )
                await params.result_callback(
                    {
                        "intent": mapped.value,
                        "state": session.state.value,
                        "transfer": transfer,
                        "message": transfer["spoken_instruction"],
                    }
                )
                return

            _apply_intent_to_state(session, mapped)
            refresh()
            await params.result_callback(
                {"intent": mapped.value, "state": session.state.value}
            )
        except Exception as exc:
            logger.exception(f"classify_intent failed: {exc}")
            await params.result_callback(
                {"success": False, "message": "Could not classify intent. Please ask again."}
            )

    async def update_intake(
        params: FunctionCallParams,
        full_name: str = "",
        date_of_birth: str = "",
        reason_for_visit: str = "",
        insurance_provider: str = "",
        callback_number: str = "",
        preferred_department: str = "",
        preferred_date: str = "",
        preferred_time: str = "",
    ):
        """Save patient details from the conversation. Call after each new detail."""
        try:
            if session.intent == Intent.EMERGENCY:
                transfer = await _execute_transfer(
                    call_sid,
                    "emergency",
                    reason_for_visit or "Emergency reported by caller",
                )
                await params.result_callback(
                    {
                        "success": False,
                        "emergency": True,
                        "transfer": transfer,
                        "message": transfer["spoken_instruction"],
                    }
                )
                return

            updates = {
                k: v
                for k, v in {
                    "full_name": full_name if is_valid_field(full_name) else "",
                    "date_of_birth": date_of_birth if is_valid_field(date_of_birth) else "",
                    "reason_for_visit": reason_for_visit if is_valid_field(reason_for_visit) else "",
                    "insurance_provider": insurance_provider if is_valid_field(insurance_provider) else "",
                    "callback_number": callback_number if is_valid_field(callback_number) else "",
                    "preferred_department": _normalize_clinic_department(preferred_department)
                    if preferred_department
                    else "",
                    "preferred_date": sanitize_date(preferred_date) if preferred_date else "",
                    "preferred_time": sanitize_time(preferred_time) if preferred_time else "",
                }.items()
                if v
            }
            if not updates:
                await params.result_callback(
                    {
                        "success": False,
                        "message": (
                            "No valid details to save. Ask the caller again — "
                            "never use placeholder values like unknown."
                        ),
                    }
                )
                return
            session.intake = session.intake.model_copy(update=updates)

            if reason_for_visit and _is_emergency_text(reason_for_visit):
                session.intent = Intent.EMERGENCY
                session.state = CallState.TRANSFER
                refresh()
                transfer = await _execute_transfer(
                    call_sid, "emergency", reason_for_visit
                )
                await params.result_callback(
                    {
                        "saved": updates,
                        "emergency": True,
                        "transfer": transfer,
                        "message": transfer["spoken_instruction"],
                    }
                )
                return

            if session.intent != Intent.NEW_APPOINTMENT:
                session.intent = Intent.NEW_APPOINTMENT
            if session.state in (CallState.INTENT_CLASSIFICATION, CallState.TRANSFER):
                session.state = CallState.INTAKE

            missing = session.intake.missing_fields()
            if not missing:
                session.state = CallState.BOOKING
                refresh()
            else:
                refresh()
            await params.result_callback({"saved": updates, "missing_fields": missing})
        except Exception as exc:
            logger.exception(f"update_intake failed: {exc}")
            await params.result_callback({"success": False, "message": str(exc)})

    async def book_appointment(
        params: FunctionCallParams,
        department: str = "",
        date: str = "",
        patient_name: str = "",
        time: str = "",
        reason: str = "",
    ):
        """Book an appointment. All fields optional if already collected via update_intake."""
        try:
            visit_reason = reason or session.intake.reason_for_visit or ""
            if session.intent == Intent.EMERGENCY or _is_emergency_text(visit_reason):
                session.intent = Intent.EMERGENCY
                session.state = CallState.TRANSFER
                refresh()
                transfer = await _execute_transfer(
                    call_sid, "emergency", visit_reason or "Emergency"
                )
                await params.result_callback(
                    {
                        "success": False,
                        "emergency": True,
                        "transfer": transfer,
                        "message": transfer["spoken_instruction"],
                    }
                )
                return

            department = _normalize_clinic_department(
                department or session.intake.preferred_department or "primary_care"
            )
            slot_date = _normalize_date(date or session.intake.preferred_date or "")
            slot_time = sanitize_time(time or session.intake.preferred_time or "")
            name = patient_name or session.intake.full_name or ""
            if not name:
                await params.result_callback(
                    {"success": False, "message": "Need patient full name before booking."}
                )
                return
            if not slot_date:
                await params.result_callback(
                    {"success": False, "message": "Need a preferred date before booking."}
                )
                return

            result = handle_book_appointment(
                {
                    "department": department,
                    "date": slot_date,
                    "time": slot_time,
                    "patient_name": name,
                    "reason": visit_reason,
                }
            )
            if result.get("success"):
                session.state = CallState.CONFIRMATION
                refresh()
            await params.result_callback(result)
        except Exception as exc:
            logger.exception(f"book_appointment failed: {exc}")
            await params.result_callback(
                {"success": False, "message": f"Booking failed: {exc}"}
            )

    async def check_availability(
        params: FunctionCallParams,
        date: str = "",
        department: str = "",
        time: str = "",
    ):
        """Check open appointment times on a date. Use before booking if the caller asks about availability."""
        try:
            department = _normalize_clinic_department(
                department or session.intake.preferred_department or "primary_care"
            )
            result = handle_check_availability(
                {
                    "department": department,
                    "date": date or session.intake.preferred_date or "",
                    "time": time or session.intake.preferred_time or "",
                }
            )
            if result.get("success") and result.get("suggested_time"):
                session.intake = session.intake.model_copy(
                    update={
                        "preferred_department": department,
                        "preferred_date": result.get("date"),
                        "preferred_time": result.get("suggested_time"),
                    }
                )
            await params.result_callback(result)
        except Exception as exc:
            logger.exception(f"check_availability failed: {exc}")
            await params.result_callback(
                {"success": False, "message": f"Could not check availability: {exc}"}
            )

    async def answer_faq(params: FunctionCallParams, query: str = ""):
        """Answer a general clinic question using the FAQ knowledge base."""
        try:
            result = handle_answer_faq({"query": query or "general information"})
            await params.result_callback(result)
        except Exception as exc:
            logger.exception(f"answer_faq failed: {exc}")
            await params.result_callback(
                {
                    "success": False,
                    "answer": "I'm not sure about that. I can transfer you to our front desk.",
                }
            )

    async def transfer_call(
        params: FunctionCallParams,
        department: str = "general",
        call_summary: str = "",
    ):
        """Transfer to a human. department must be general, billing, or emergency only."""
        try:
            dept = (department or "general").strip().lower()
            if dept in CLINIC_DEPARTMENTS:
                await params.result_callback(
                    {
                        "success": False,
                        "message": (
                            f"'{dept}' is a clinical department, not a transfer target. "
                            "Use book_appointment to schedule instead."
                        ),
                    }
                )
                return

            result = await _execute_transfer(call_sid, dept, call_summary)
            if result.get("simulated"):
                if dept == "emergency":
                    session.state = CallState.EMERGENCY_DEPT
                elif dept == "billing":
                    session.state = CallState.BILLING_DEPT
                else:
                    session.state = CallState.GENERAL_DEPT
                refresh()
            else:
                if session.intent == Intent.EMERGENCY or dept == "emergency":
                    session.state = CallState.CONFIRMATION
                    refresh()
            await params.result_callback(result)
        except Exception as exc:
            logger.exception(f"transfer_call failed: {exc}")
            await params.result_callback({"success": False, "message": str(exc)})

    all_handlers.extend(
        [
            classify_intent,
            update_intake,
            check_availability,
            book_appointment,
            answer_faq,
            transfer_call,
        ]
    )
    context_holder.append(refresh)
    return all_handlers


async def _twilio_transfer(call_sid: str, dial_number: str) -> bool:
    if not call_sid or call_sid == "dev":
        logger.info(f"[dev mode] Would transfer call to {dial_number}")
        return True

    account_sid = settings.TWILIO_ACCOUNT_SID
    auth_token = settings.TWILIO_AUTH_TOKEN
    if not account_sid or not auth_token:
        logger.warning("Twilio credentials missing — cannot transfer call")
        return False

    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say>Please hold while I connect you.</Say>
  <Dial>{dial_number}</Dial>
</Response>"""

    url = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Calls/{call_sid}.json"
    auth = aiohttp.BasicAuth(account_sid, auth_token)

    try:
        async with aiohttp.ClientSession() as http:
            async with http.post(url, auth=auth, data={"Twiml": twiml}) as resp:
                if resp.status == 200:
                    return True
                logger.error(f"Twilio transfer failed ({resp.status}): {await resp.text()}")
    except Exception as exc:
        logger.error(f"Twilio transfer error: {exc}")
    return False


def _apply_speech_hints(session: CallSession, user_text: str) -> None:
    """Extract obvious details from caller speech before the LLM turn."""
    lowered = user_text.lower().strip()
    if not lowered:
        return

    updates: dict[str, str] = {}

    for dept in ("cardiology", "dermatology", "pediatrics", "primary care"):
        if dept.replace(" ", "_") in lowered.replace(" ", "_") or dept in lowered:
            updates["preferred_department"] = dept.replace(" ", "_")
            break

    slot_date, slot_time = extract_date_time_from_speech(user_text)
    if slot_date:
        updates["preferred_date"] = slot_date
    if slot_time:
        updates["preferred_time"] = slot_time

    words = lowered.replace(".", "").split()
    if 1 <= len(words) <= 4 and all(w.isalpha() for w in words):
        skip = {
            "bye",
            "bye bye",
            "yes",
            "no",
            "ok",
            "cardiology",
            "dermatology",
            "pediatrics",
            "june",
            "july",
            "just",
            "pain",
            "book",
            "appointment",
        }
        if not session.intake.full_name and not any(w in skip for w in words):
            if " " in user_text.strip() or len(words) <= 2:
                updates["full_name"] = user_text.strip().rstrip(".")

    if updates:
        session.intake = session.intake.model_copy(update=updates)
        if session.intent != Intent.NEW_APPOINTMENT:
            session.intent = Intent.NEW_APPOINTMENT
        if session.state in (CallState.GREETING, CallState.INTENT_CLASSIFICATION):
            session.state = CallState.INTAKE
        if session.intake.preferred_date and not session.intake.missing_fields():
            session.state = CallState.BOOKING


def on_user_turn(session: CallSession, user_text: str, context_holder: list) -> None:
    session.log("user", user_text)
    refresh = context_holder[1] if len(context_holder) > 1 else None

    if session.state in (CallState.BILLING_DEPT, CallState.EMERGENCY_DEPT, CallState.GENERAL_DEPT):
        if callable(refresh):
            refresh()
        return

    if session.check_emergency_bypass(user_text):
        ctx = context_holder[0] if context_holder else None
        if ctx:
            ctx.add_message(
                {
                    "role": "developer",
                    "content": (
                        "EMERGENCY detected. Say you are connecting them to emergency services. "
                        "Call transfer_call with department emergency. "
                        "Do NOT collect intake or book an appointment."
                    ),
                }
            )
        if callable(refresh):
            refresh()
        return

    detected = detect_intent_from_text(user_text)
    if detected:
        _apply_intent_to_state(session, detected)

    if session.state == CallState.GREETING:
        session.state = CallState.INTENT_CLASSIFICATION

    # Recover if a bad classify_intent left us in TRANSFER during a booking flow
    if (
        session.state == CallState.TRANSFER
        and session.intent not in (Intent.EMERGENCY, Intent.BILLING)
        and detected == Intent.NEW_APPOINTMENT
    ):
        session.state = CallState.INTAKE

    _apply_speech_hints(session, user_text)

    if callable(refresh):
        refresh()
