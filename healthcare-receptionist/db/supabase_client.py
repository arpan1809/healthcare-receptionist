from config import settings


def get_client():
    if not settings.USE_SUPABASE:
        raise RuntimeError("Supabase is not configured — use db.local_db instead")
    from supabase import create_client

    return create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)


def log_call(call_sid: str, transcript: list, final_state: str, intent: str | None):
    if settings.USE_SUPABASE:
        client = get_client()
        client.table("call_logs").insert(
            {
                "call_sid": call_sid,
                "transcript": transcript,
                "final_state": final_state,
                "intent": intent,
            }
        ).execute()
    else:
        from db.local_db import log_call as local_log_call

        local_log_call(call_sid, transcript, final_state, intent)
