import os
import json
import logging
import gspread
from datetime import datetime
from google.oauth2.service_account import Credentials

log = logging.getLogger("sheets_db")

SHEET_ID = "1Ys68GsrZpt8Sk-hgYXh8BKqJX-xAWedjLHG5MP1aCJ0"
NOW = lambda: datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")

def get_sheet(name="Patients"):
    """Authenticates and returns the requested Google Sheet worksheet."""
    creds_json = os.environ.get("GOOGLE_CREDENTIALS", "{}")
    if creds_json == "{}":
        log.warning("GOOGLE CREDENTIALS MISSING! Database operations will fail.")
        
    try:
        creds_dict = json.loads(creds_json)
        creds = Credentials.from_service_account_info(
            creds_dict, 
            scopes=["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]
        )
        gc = gspread.authorize(creds)
        sh = gc.open_by_key(SHEET_ID)
        
        try:
            return sh.worksheet(name)
        except gspread.exceptions.WorksheetNotFound:
            # Auto-initialize the schema if the sheet doesn't exist
            ws = sh.add_worksheet(name, rows=1000, cols=25)
            ws.append_row([
                "Name", "Age", "Specialty", "Diagnosis", "Past Hx", "C/O", 
                "Vitals", "Examination", "Staff Plan", "New Labs", "Investigations", 
                "Pending Inv", "Inv To Do", "Consultations", "Next Plan", "Medications", 
                "PLEX", "MSE", "Extra", "History", "Last Updated", "Added By"
            ])
            return ws
    except Exception as e:
        log.error(f"SHEETS AUTH ERROR | {e}")
        raise

def _find_row(ws, patient_name: str):
    """Helper: Finds the row index for a given patient name."""
    try:
        cell = ws.find(patient_name, in_column=1)
        return cell.row if cell else None
    except Exception:
        return None

def _to_str(val):
    """Helper: Safely converts any value to a string for Sheets."""
    if val is None or val == "null": return ""
    if isinstance(val, (dict, list)): return json.dumps(val, ensure_ascii=False)
    return str(val)

def save_patient(data: dict, sender: str) -> str:
    """Saves or updates a patient record in a single Batch Operation."""
    ws = get_sheet()
    name = data.get("name", "Unknown")
    now = NOW()
    row = _find_row(ws, name)
    
    # 1. Format Medications elegantly
    meds = data.get("medications") or []
    if meds and isinstance(meds, list) and isinstance(meds[0], dict):
        meds_str = "\n".join([f"• {m.get('name','')} {m.get('dose','')} | Start:{m.get('start_date','-')} | Next:{m.get('next_change','-')}" for m in meds])
    elif meds and isinstance(meds, list):
        meds_str = "\n".join([f"• {m}" for m in meds])
    else:
        meds_str = _to_str(meds)

    entry_log = f"[{now}] @{sender}"
    
    # 2. Build the exact row array corresponding to our columns
    row_data = [
        _to_str(name), _to_str(data.get("age")), _to_str(data.get("specialty", "General")),
        _to_str(data.get("diagnosis")), _to_str(data.get("past_hx")), _to_str(data.get("chief_complaint")),
        _to_str(data.get("vitals")), _to_str(data.get("examination")), _to_str(data.get("staff_plan")),
        _to_str(data.get("new_labs")), _to_str(data.get("investigations")), _to_str(data.get("pending_inv")),
        _to_str(data.get("inv_to_be_done")), _to_str(data.get("consultations")), _to_str(data.get("next_plan")),
        meds_str, _to_str(data.get("plex")), _to_str(data.get("mse")), _to_str(data.get("extra_fields")),
        "", now, sender # History (19), Last Updated (20), Added By (21)
    ]

    # 3. Batch Update Logic
    if row:
        existing = ws.row_values(row)
        old_history = existing[19] if len(existing) > 19 else ""
        row_data[19] = (old_history + "\n" + entry_log).strip()
        
        # Merge logic: Don't overwrite existing data with empty fields
        for i, val in enumerate(row_data):
            if not val and i < len(existing):
                row_data[i] = existing[i]
                
        row_data[20] = now # Force update timestamp
        ws.update(f"A{row}:V{row}", [row_data]) # ONE single API call!
        return "updated"
    else:
        row_data[19] = entry_log
        ws.append_row(row_data)
        return "created"

def get_patient(name: str) -> dict:
    """Retrieves a patient and maps columns back to dictionary keys."""
    ws = get_sheet()
    row = _find_row(ws, name)
    if not row: return None
    
    v = ws.row_values(row)
    s = lambda i: v[i] if i < len(v) else ""
    
    return {
        "name": s(0), "age": s(1), "specialty": s(2), "diagnosis": s(3),
        "past_hx": s(4), "chief_complaint": s(5), "vitals": s(6),
        "examination": s(7), "staff_plan": s(8), "new_labs": s(9),
        "investigations": s(10), "pending_inv": s(11), "inv_to_be_done": s(12),
        "consultations": s(13), "next_plan": s(14), "medications": s(15),
        "plex": s(16), "mse": s(17), "extra_fields": s(18),
        "history": s(19), "last_updated": s(20)
    }

def list_patients() -> list:
    """Returns a lightweight list of all patients for the /list command."""
    ws = get_sheet()
    rows = ws.get_all_values()[1:] # Skip headers
    return [(r[0], r[2], r[20] if len(r) > 20 else "") for r in rows if r and r[0]]
