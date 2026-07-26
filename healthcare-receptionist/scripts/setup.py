"""
Setup helper — seeds the local DB.

Usage:
    python scripts/setup.py
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from db.local_db import init_db, seed_slots  # noqa: E402


def main():
    init_db()
    count = seed_slots()
    print(f"Database ready at {ROOT / 'data' / 'clinic.db'}")
    print(f"Seeded {count} appointment slots" if count else "Appointment slots already exist")
    print("\nSetup complete! Next steps:")
    print("  1. Copy .env.example to .env and add GROQ_API_KEY + CARTESIA_API_KEY")
    print("  2. python bot.py --transport webrtc")


if __name__ == "__main__":
    main()
