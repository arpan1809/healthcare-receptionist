# AI Healthcare Receptionist

End-to-end voice AI receptionist built with **Pipecat**. Handles patient calls, collects intake, books appointments, answers FAQs, and routes/transfers callers to the right department.

Designed to run entirely on **free tiers** — only 2 API keys needed for browser testing.

## What it does

| Capability | How |
|---|---|
| **Answer calls** | Built-in WebRTC (browser) or Twilio (real phone) |
| **Collect intake** | LLM slot-filling with `update_intake` tool |
| **Book appointments** | SQLite (local) or Supabase with availability lookup |
| **Answer FAQs** | Groq reads clinic FAQ markdown directly |
| **Route / transfer** | Department mapping + Twilio `<Dial>` transfer |
| **Emergency bypass** | Keyword detection (chest pain, stroke, etc.) — no LLM-only reliance |

## Free-tier stack

| Service | Free tier | Sign up | Used for |
|---|---|---|---|
| **Pipecat** | Open source | — | Voice pipeline framework |
| **Groq** | Free API | [console.groq.com](https://console.groq.com) | LLM + STT |
| **Cartesia** | Free credits | [play.cartesia.ai](https://play.cartesia.ai) | Text-to-speech |
| **SQLite** | Built-in | — | Appointments + call logs (default) |
| **Supabase** *(optional)* | Free tier | [supabase.com](https://supabase.com) | Cloud Postgres instead of SQLite |
| **Twilio** *(optional)* | ~$15 trial | [console.twilio.com](https://console.twilio.com) | Real inbound phone calls |

**Minimum API keys for browser testing:** `GROQ_API_KEY` + `CARTESIA_API_KEY` (that's it)

## Requirements

- **Python 3.10+** (Pipecat does not support 3.14 yet)
- Windows users: `py -3.10 -m venv venv`

## Quick start

```bash
cd healthcare-receptionist

# Use Python 3.10 (required)
py -3.10 -m venv venv        # Windows
# python3.10 -m venv venv    # macOS/Linux

# Activate
venv\Scripts\activate         # Windows
# source venv/bin/activate   # macOS/Linux

pip install -r requirements.txt
cp .env.example .env          # add GROQ_API_KEY and CARTESIA_API_KEY
python scripts/setup.py
python bot.py --transport webrtc
```

Open **http://localhost:7860** in your browser to talk to the receptionist.

## Project structure

```
healthcare-receptionist/
├── bot.py                 # Pipecat pipeline (STT → LLM + tools → TTS)
├── state_machine.py       # Call states: GREETING → INTAKE → BOOKING → ...
├── config.py              # Environment settings
├── schemas.py             # Pydantic models for intake, booking, routing
├── tools/
│   ├── handlers.py        # Pipecat async tool functions
│   ├── booking.py         # Appointment availability + booking
│   ├── faq.py             # FAQ answering via Groq
│   └── routing.py         # Department transfer numbers
├── db/
│   ├── local_db.py        # SQLite (default, zero cost)
│   ├── supabase_client.py # Optional cloud DB
│   └── models.sql         # Supabase schema
├── rag/
│   ├── build_index.py     # Optional FAISS index builder (for large KBs)
│   └── knowledge_base/
│       └── clinic_faq.md  # Clinic FAQ content
├── scripts/setup.py       # Seeds local DB with appointment slots
└── main.py                # Setup + run shortcut
```

## Configuration

Copy `.env.example` to `.env`:

```env
GROQ_API_KEY=gsk_...           # Required — LLM + STT
CARTESIA_API_KEY=...           # Required — text-to-speech

# Optional — leave empty to use Groq STT (saves one API key)
DEEPGRAM_API_KEY=

# Optional — for real phone calls
TWILIO_ACCOUNT_SID=
TWILIO_AUTH_TOKEN=
TWILIO_PHONE_NUMBER=

# Optional — cloud DB (SQLite used if empty)
SUPABASE_URL=
SUPABASE_KEY=

# Department transfer numbers (for Twilio call transfers)
DEPT_GENERAL_NUMBER=
DEPT_BILLING_NUMBER=
DEPT_EMERGENCY_NUMBER=

CLINIC_NAME=Sunrise Family Clinic
```

## Testing modes

### 1. Browser / WebRTC (recommended first)

No extra accounts needed beyond Groq and Cartesia.

```bash
python bot.py --transport webrtc
```

Open **http://localhost:7860** in your browser, click Connect, and speak.

### 2. Real phone calls (Twilio)

1. Sign up for [Twilio trial](https://console.twilio.com) (~$15 free credit)
2. Buy a phone number with voice capability
3. Install [ngrok](https://ngrok.com) and expose port 7860:
   ```bash
   ngrok http 7860
   ```
4. Create a TwiML Bin in Twilio Console:
   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <Response>
     <Connect>
       <Stream url="wss://YOUR-NGROK-URL/ws" />
     </Connect>
   </Response>
   ```
5. Point your Twilio number's voice webhook to the TwiML Bin
6. Set Twilio env vars and run:
   ```bash
   python bot.py --transport twilio -x YOUR-NGROK-URL
   ```
7. Call your Twilio number

### 3. Call transfers

Set department numbers in `.env`:

```env
DEPT_GENERAL_NUMBER=+1234567890
DEPT_BILLING_NUMBER=+1234567891
DEPT_EMERGENCY_NUMBER=911
```

When the bot calls `transfer_call`, it updates the active Twilio call with a `<Dial>` TwiML.

## Conversation flow

```
GREETING → INTENT_CLASSIFICATION → INTAKE → BOOKING → CONFIRMATION → END
                ↓                      ↓
              FAQ ──────────────────→ CONFIRMATION
                ↓
            TRANSFER (billing / emergency / other)
```

**Emergency keywords** (`chest pain`, `stroke`, `can't breathe`, etc.) bypass the LLM and go straight to `TRANSFER` with department `emergency`.

## Available tools

| Tool | When it's called |
|---|---|
| `classify_intent` | After greeting — routes to intake, FAQ, booking, or transfer |
| `update_intake` | During intake — saves name, DOB, reason, insurance, callback number |
| `book_appointment` | After intake — checks availability and books a slot |
| `answer_faq` | For general questions — reads from `clinic_faq.md` |
| `transfer_call` | For billing, emergencies, or unhandled requests |

## Customizing the clinic

1. **FAQ content** — edit `rag/knowledge_base/clinic_faq.md` (no rebuild needed)
2. **Appointment slots** — auto-seeded on first run; edit `db/local_db.py` `seed_slots()` for custom departments/times
3. **Clinic name** — set `CLINIC_NAME` in `.env`
4. **Departments** — update `state_machine.py` and `seed_slots()` department list

## Supabase (optional cloud DB)

1. Create a free project at [supabase.com](https://supabase.com)
2. Run `db/models.sql` in the SQL editor
3. Set `SUPABASE_URL` and `SUPABASE_KEY` in `.env`

## Why Pipecat?

- Fully open source (BSD-2) with no platform lock-in
- Built-in WebRTC transport — test in browser with zero telephony setup
- Groq STT + LLM on free tier = only 2 API keys needed
- Twilio integration for real phone calls when you're ready
- Function-calling tools for structured intake, booking, and routing

LiveKit is also a great alternative — see [livekit.com/pricing](https://livekit.com/pricing) for their free tier (1,000 agent minutes + 1 US phone number).

## Safety note

Emergency detection uses keyword matching as a backstop. This is a demo/prototype — **do not deploy for real emergency triage** without clinical review and compliance (HIPAA, local regulations).
