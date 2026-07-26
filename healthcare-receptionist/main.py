"""
Convenience entry point — runs setup then starts the bot.

Usage:
    python main.py                  # Daily/WebRTC (browser test)
    python main.py --transport twilio   # Real phone calls via Twilio
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    subprocess.run([sys.executable, str(ROOT / "scripts" / "setup.py")], check=False)
    subprocess.run([sys.executable, str(ROOT / "bot.py"), *sys.argv[1:]], check=True)


if __name__ == "__main__":
    main()
