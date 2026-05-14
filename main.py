import os
import logging
from flask import Flask, request, Response
from concurrent.futures import ThreadPoolExecutor

# Import the handler from our modular architecture
from app.bot_handler import process_update 

# 1. App Initialization
app = Flask(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s")
log = logging.getLogger("main_server")

# 2. Concurrency Engine (The Task Queue)
# هنحدد 10 Workers كـ Baseline يشتغلوا في الخلفية
executor = ThreadPoolExecutor(max_workers=10)

@app.route("/health")
def health_check():
    """Endpoint for monitoring tools to ensure the server is alive."""
    return {"status": "ok", "architecture": "modular-v1"}, 200

@app.route("/webhook", methods=["POST"])
def webhook():
    """The main entry point for Telegram updates."""
    try:
        data = request.json
        if not data or "message" not in data:
            return Response("OK", status=200)

        # 3. Task Offloading
        # هنا بنرمي الداتا للـ ThreadPool يشتغل عليها في الخلفية
        # والـ Flask route بيكمل شغله ويرد على تليجرام فوراً
        executor.submit(process_update, data["message"])

        return Response("OK", status=200)

    except Exception as e:
        log.error(f"WEBHOOK ERROR | {e}")
        # دايماً بنرد بـ 200 OK عشان نمنع تليجرام من إعادة الإرسال في حالة الأخطاء الداخلية
        return Response("OK", status=200)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    log.info(f"🚀 Modular Handover Bot is running on port {port}")
    # Run securely without debug mode in production
    app.run(host="0.0.0.0", port=port, debug=False)
