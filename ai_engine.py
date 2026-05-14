import os
import json
import logging
import requests
import base64

log = logging.getLogger("ai_engine")
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
# Using the stable URL structure
BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"

def generate_clinical_json(system_prompt: str, user_msg: str, max_tokens: int = 2000) -> dict:
    """Sends text to Gemini and guarantees a parsed JSON dictionary return."""
    if not GEMINI_KEY:
        log.error("API KEY MISSING | GEMINI_API_KEY is not set.")
        raise ValueError("Missing Gemini API Key.")

    url = f"{BASE_URL}?key={GEMINI_KEY}"
    body = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"parts": [{"text": user_msg}]}],
        "generationConfig": {
            "maxOutputTokens": max_tokens,
            "temperature": 0.1 # Low temperature for factual medical data
        }
    }

    try:
        # Added a strict timeout to prevent the worker thread from hanging forever
        resp = requests.post(url, json=body, timeout=45)
        resp.raise_for_status() # Raise exception for 4xx/5xx HTTP codes
        result = resp.json()

        if "candidates" not in result:
            log.error(f"GEMINI FORMAT ERROR | Unexpected response: {result}")
            return {}

        raw_text = result["candidates"][0]["content"]["parts"][0]["text"].strip()
        
        # JSON Sanitization Layer (Crucial for LLMs)
        if raw_text.startswith("```"):
            raw_text = raw_text.split("
```")[1]
            if raw_text.startswith("json"):
                raw_text = raw_text[4:]
                
        return json.loads(raw_text.strip())

    except json.JSONDecodeError as e:
        log.error(f"JSON PARSE ERROR | AI returned invalid JSON: {e}")
        return {"error": "Failed to parse AI output into valid JSON."}
    except requests.exceptions.RequestException as e:
        log.error(f"NETWORK ERROR | Failed to reach Gemini API: {e}")
        return {"error": "Network timeout or API failure."}


def extract_text_from_media(file_path: str, mime_type: str = "image/jpeg") -> str:
    """Performs OCR on medical images/documents using Gemini Vision capabilities."""
    if not GEMINI_KEY:
        return "System Error: Missing API Key."

    url = f"{BASE_URL}?key={GEMINI_KEY}"
    
    try:
        with open(file_path, "rb") as f:
            b64_data = base64.b64encode(f.read()).decode()
            
        body = {
            "contents": [{"parts": [
                {"inline_data": {"mime_type": mime_type, "data": b64_data}},
                {"text": "Extract ALL text from this medical image including all values, dates, units, and findings. Be extremely thorough and accurate."}
            ]}],
            "generationConfig": {"temperature": 0.0} # Absolute zero for pure OCR
        }

        resp = requests.post(url, json=body, timeout=30)
        resp.raise_for_status()
        result = resp.json()

        if "candidates" in result:
            return result["candidates"][0]["content"]["parts"][0]["text"]
        return "Could not read image content."

    except Exception as e:
        log.error(f"OCR ERROR | Failed to process media: {e}")
        return f"Error processing media file."
