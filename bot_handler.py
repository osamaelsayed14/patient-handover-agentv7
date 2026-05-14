import os
import logging
import requests
import tempfile

# ── Internal Module Imports ────────────────────────────────────────────────
from app import state
from app.ai_engine import generate_clinical_json, extract_text_from_media
from app.prompts import IND_PROMPT, WARD_PROMPT
# Assume these will be created next:
from app.sheets_db import save_patient, get_patient, list_patients
from app.formatters import fmt, fmt_ward

log = logging.getLogger("bot_handler")

TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_API = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"

# ── Telegram Utilities ─────────────────────────────────────────────────────
def send_message(chat_id: str, text: str):
    """Sends a message to Telegram, handling the 4096 character limit."""
    if not text:
        return
    
    # Telegram max message length is 4096 chars. Split if necessary.
    for i in range(0, len(text), 4000):
        payload = {
            "chat_id": chat_id,
            "text": text[i:i+4000],
            "parse_mode": "Markdown"
        }
        try:
            requests.post(f"{TELEGRAM_API}/sendMessage", json=payload, timeout=10)
        except Exception as e:
            log.error(f"TELEGRAM SEND ERROR | {e}")

def download_file(file_id: str) -> str:
    """Downloads a file from Telegram servers and returns the local temp path."""
    info = requests.get(f"{TELEGRAM_API}/getFile?file_id={file_id}").json()
    path = info["result"]["file_path"]
    url = f"https://api.telegram.org/file/bot{TELEGRAM_TOKEN}/{path}"
    
    ext = path.split(".")[-1] if "." in path else "ogg"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=f".{ext}")
    tmp.write(requests.get(url).content)
    tmp.close()
    return tmp.name

# ── The Main Orchestrator ──────────────────────────────────────────────────
def process_update(msg: dict):
    """Parses the Telegram message and routes it to the correct logic."""
    chat_id = str(msg["chat"]["id"])
    sender = msg["from"].get("username", chat_id)
    text = msg.get("text", "").strip()
    voice = msg.get("voice") or msg.get("audio")
    photo = msg.get("photo")
    doc = msg.get("document")

    try:
        # 1. Handle Commands (Fast Routes)
        if text == "/start":
            send_message(chat_id, "👋 *Modular Patient Handover Bot*\n\n/new /show /list /open [name]\n\nSend text, 🎙️ voice, or 📷 photo")
            return
            
        if text == "/list":
            pts = list_patients()
            response = "📋 *Patients:*\n\n" + ("\n".join([f"• *{p[0]}* | {p[1]}" for p in pts]) if pts else "No patients yet.")
            send_message(chat_id, response)
            return
            
        if text == "/show":
            current_name = state.get_session(chat_id)
            if current_name:
                p = get_patient(current_name)
                send_message(chat_id, fmt(p) if p else "Patient data corrupted.")
            else:
                send_message(chat_id, "❌ No active patient. Use /open [name] or /new")
            return
            
        if text == "/new":
            state.clear_session(chat_id)
            send_message(chat_id, "✅ Ready for a new patient! Send the details.")
            return
            
        if text.startswith("/open "):
            name = text[6:].strip()
            p = get_patient(name)
            if p:
                state.set_session(chat_id, name)
                send_message(chat_id, f"✅ Opened: *{name}*\nSend more data to update.")
            else:
                send_message(chat_id, "❌ Not found. Use /list to see available patients.")
            return

        # 2. Handle Media (Voice/Images/Documents)
        if voice:
            send_message(chat_id, "🎙️ Processing Voice Note...")
            tmp_path = download_file(voice["file_id"])
            text = extract_text_from_media(tmp_path, mime_type="audio/ogg")
            os.remove(tmp_path) # Clean up temp file
            send_message(chat_id, f"📝 _Transcribed:_ {text[:200]}...")
            
        elif photo or doc:
            send_message(chat_id, "🔍 Reading Medical Image...")
            fid = photo[-1]["file_id"] if photo else doc["file_id"]
            tmp_path = download_file(fid)
            text = extract_text_from_media(tmp_path, mime_type="image/jpeg")
            os.remove(tmp_path)
            send_message(chat_id, f"📄 _Extracted text:_ {text[:200]}...")

        if not text:
            return

        # 3. AI Processing & Saving Route
        send_message(chat_id, "⏳ Analyzing Clinical Data...")
        
        ward_keywords = ["ward round", "morning round", "المرور", "نباطشية", "جميع المرضى"]
        is_ward_round = any(kw in text.lower() for kw in ward_keywords)

        if is_ward_round:
            data = generate_clinical_json(WARD_PROMPT, text, max_tokens=1500)
            if "error" in data:
                send_message(chat_id, f"⚠️ AI Error: {data['error']}")
                return
            send_message(chat_id, fmt_ward(data))
            
        else:
            data = generate_clinical_json(IND_PROMPT, text, max_tokens=2000)
            if "error" in data:
                send_message(chat_id, f"⚠️ AI Error: {data['error']}")
                return

            current_patient = state.get_session(chat_id)
            
            # Smart Name Fallback
            if not data.get("name") and current_patient:
                data["name"] = current_patient
                
            if not data.get("name"):
                send_message(chat_id, "⚠️ Patient name missing. Please include it in the text.")
                return
                
            # Lock the session to this patient
            state.set_session(chat_id, data["name"])
            
            # Save to database (Google Sheets)
            status = save_patient(data, sender)
            updated_patient = get_patient(data["name"])
            
            # Reply with success and formatted output
            send_message(chat_id, "✅ New patient created!" if status == "created" else "🔄 Patient updated!")
            send_message(chat_id, fmt(updated_patient))

    except Exception as e:
        log.error(f"HANDLER ERROR | {e}")
        send_message(chat_id, f"⚠️ Critical Error: {str(e)[:150]}")
