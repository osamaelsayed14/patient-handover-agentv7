import sqlite3
import logging

log = logging.getLogger("state_manager")
DB_PATH = "bot_state.db"

def init_db():
    """Create the sessions table if it doesn't exist."""
    try:
        with sqlite3.connect(DB_PATH) as conn:
            # Using REPLACE allows us to insert or update elegantly
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    chat_id TEXT PRIMARY KEY, 
                    patient_name TEXT
                )
            """)
        log.info("🗄️ SQLite Database initialized successfully.")
    except Exception as e:
        log.error(f"DATABASE ERROR | Failed to init DB: {e}")

def get_session(chat_id: str) -> str:
    """Retrieve the currently open patient name for a specific chat."""
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.cursor()
        cur.execute("SELECT patient_name FROM sessions WHERE chat_id=?", (str(chat_id),))
        res = cur.fetchone()
        return res[0] if res else None

def set_session(chat_id: str, patient_name: str):
    """Set or update the active patient for a specific chat."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "REPLACE INTO sessions (chat_id, patient_name) VALUES (?, ?)", 
            (str(chat_id), patient_name)
        )

def clear_session(chat_id: str):
    """Clear the active session (e.g., when starting a /new patient)."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM sessions WHERE chat_id=?", (str(chat_id),))
