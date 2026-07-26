from loguru import logger

from config import settings
from tools.validators import sanitize_date, sanitize_time


def find_available_slot(department: str, slot_date: str, slot_time: str) -> dict | None:
    if settings.USE_SUPABASE:
        try:
            from db.supabase_client import get_client

            result = (
                get_client()
                .table("slots")
                .select("*")
                .eq("department", department)
                .eq("date", slot_date)
                .eq("time", slot_time)
                .eq("is_booked", False)
                .execute()
            )
            return result.data[0] if result.data else None
        except Exception as exc:
            logger.warning(f"Supabase slot lookup failed, using local DB: {exc}")

    from db.local_db import find_available_slot as local_find

    return local_find(department, slot_date, slot_time)


def list_slots_on_date(department: str, slot_date: str) -> list[dict]:
    if settings.USE_SUPABASE:
        try:
            from db.supabase_client import get_client

            result = (
                get_client()
                .table("slots")
                .select("*")
                .eq("department", department)
                .eq("date", slot_date)
                .eq("is_booked", False)
                .order("time")
                .execute()
            )
            return result.data or []
        except Exception as exc:
            logger.warning(f"Supabase slot list failed, using local DB: {exc}")

    from db.local_db import list_slots_on_date as local_list

    return local_list(department, slot_date)


def find_next_available(department: str, from_date: str) -> dict | None:
    if settings.USE_SUPABASE:
        try:
            from db.supabase_client import get_client

            result = (
                get_client()
                .table("slots")
                .select("*")
                .eq("department", department)
                .gte("date", from_date)
                .eq("is_booked", False)
                .order("date")
                .order("time")
                .limit(1)
                .execute()
            )
            return result.data[0] if result.data else None
        except Exception as exc:
            logger.warning(f"Supabase next-slot lookup failed, using local DB: {exc}")

    from db.local_db import find_next_available as local_find

    return local_find(department, from_date)


def _closest_slot(slots: list[dict], preferred_time: str) -> dict | None:
    if not slots:
        return None
    if not preferred_time:
        return slots[0]

    def to_minutes(t: str) -> int:
        hour, minute = t.split(":")
        return int(hour) * 60 + int(minute)

    target = to_minutes(preferred_time)
    return min(slots, key=lambda s: abs(to_minutes(s["time"]) - target))


def _book_slot(slot: dict, patient_name: str, reason: str, department: str) -> str:
    if settings.USE_SUPABASE:
        try:
            from db.supabase_client import get_client

            client = get_client()
            client.table("slots").update({"is_booked": True}).eq("id", slot["id"]).execute()
            booking = (
                client.table("appointments")
                .insert(
                    {
                        "slot_id": slot["id"],
                        "patient_name": patient_name,
                        "reason": reason,
                        "department": department,
                    }
                )
                .execute()
            )
            return booking.data[0]["id"] if booking.data else ""
        except Exception as exc:
            logger.warning(f"Supabase booking failed, using local DB: {exc}")

    from db.local_db import book_slot

    return book_slot(slot["id"], patient_name, reason, department)


def handle_check_availability(args: dict) -> dict:
    department = args["department"]
    slot_date = sanitize_date(args.get("date"))
    slot_time = sanitize_time(args.get("time"))

    if not slot_date:
        return {"success": False, "message": "Need a date to check availability."}

    slots = list_slots_on_date(department, slot_date)
    if slot_time:
        exact = find_available_slot(department, slot_date, slot_time)
        closest = _closest_slot(slots, slot_time)
        return {
            "success": True,
            "date": slot_date,
            "department": department,
            "requested_time": slot_time,
            "exact_match": bool(exact),
            "available_times": [s["time"] for s in slots],
            "suggested_time": (exact or closest or {}).get("time"),
            "message": (
                f"Exact slot at {slot_time} is {'open' if exact else 'not open'}. "
                f"Open times on {slot_date}: {', '.join(s['time'] for s in slots) or 'none'}."
            ),
        }

    if slots:
        return {
            "success": True,
            "date": slot_date,
            "department": department,
            "available_times": [s["time"] for s in slots],
            "message": f"Open times on {slot_date}: {', '.join(s['time'] for s in slots)}.",
        }

    nxt = find_next_available(department, slot_date)
    if nxt:
        return {
            "success": True,
            "date": slot_date,
            "department": department,
            "available_times": [],
            "next_available": {"date": nxt["date"], "time": nxt["time"]},
            "message": f"No slots on {slot_date}. Next open: {nxt['date']} at {nxt['time']}.",
        }

    return {
        "success": False,
        "message": f"No open slots in {department.replace('_', ' ')} on or after {slot_date}.",
    }


def handle_book_appointment(args: dict) -> dict:
    department = args["department"]
    slot_date = sanitize_date(args.get("date"))
    slot_time = sanitize_time(args.get("time"))

    if not slot_date:
        return {
            "success": False,
            "message": "I need a valid appointment date. What day works for you?",
        }

    slot = None
    if slot_time:
        slot = find_available_slot(department, slot_date, slot_time)
        if not slot:
            slot = _closest_slot(list_slots_on_date(department, slot_date), slot_time)

    if not slot:
        slot = find_next_available(department, slot_date)
        if not slot:
            return {
                "success": False,
                "message": f"No open slots in {department.replace('_', ' ')} on or after {slot_date}.",
            }

    confirmation_id = _book_slot(
        slot,
        args["patient_name"],
        args.get("reason", ""),
        department,
    )

    return {
        "success": True,
        "date": slot["date"],
        "time": slot["time"],
        "department": department,
        "confirmation_id": confirmation_id,
        "storage": "supabase" if settings.USE_SUPABASE else "sqlite",
        "message": (
            f"Booked {department.replace('_', ' ')} on {slot['date']} at {slot['time']}. "
            f"Confirmation: {confirmation_id}."
        ),
    }
