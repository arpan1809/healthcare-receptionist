import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent


class Settings:
    # --- AI services (all have free tiers) ---
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
    DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY", "")
    CARTESIA_API_KEY = os.getenv("CARTESIA_API_KEY", "")

    # Use Groq STT when Deepgram is not configured (one fewer API key)
    USE_GROQ_STT = not bool(DEEPGRAM_API_KEY)

    LLM_MODEL = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")
    CARTESIA_VOICE_ID = os.getenv(
        "CARTESIA_VOICE_ID", "71a7ad14-091c-4e8e-a314-022ece01c121"
    )

    # --- Transport ---
    DAILY_API_KEY = os.getenv("DAILY_API_KEY", "")
    DAILY_ROOM_URL = os.getenv("DAILY_ROOM_URL", "")

    TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
    TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
    TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER", "")

    # --- Database: SQLite by default (free, no signup); Supabase optional ---
    USE_SUPABASE = bool(os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_KEY"))
    SUPABASE_URL = os.getenv("SUPABASE_URL", "")
    SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")
    SQLITE_PATH = os.getenv("SQLITE_PATH", str(BASE_DIR / "data" / "clinic.db"))

    # --- Department routing ---
    DEPT_NUMBERS = {
        "general": os.getenv("DEPT_GENERAL_NUMBER", ""),
        "billing": os.getenv("DEPT_BILLING_NUMBER", ""),
        "emergency": os.getenv("DEPT_EMERGENCY_NUMBER", ""),
    }

    CLINIC_NAME = os.getenv("CLINIC_NAME", "Sunrise Family Clinic")
    RECEPTIONIST_NAME = os.getenv("RECEPTIONIST_NAME", "Alex")

    def validate_for_voice(self) -> list[str]:
        missing = []
        if not self.GROQ_API_KEY:
            missing.append("GROQ_API_KEY")
        if not self.CARTESIA_API_KEY:
            missing.append("CARTESIA_API_KEY")
        if not self.USE_GROQ_STT and not self.DEEPGRAM_API_KEY:
            missing.append("DEEPGRAM_API_KEY (or leave empty to use Groq STT)")
        return missing

    @property
    def DEMO_MODE(self) -> bool:
        return not bool(self.TWILIO_ACCOUNT_SID and self.TWILIO_AUTH_TOKEN)


settings = Settings()
