import os
import re
import logging
import requests
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

# ---------------- ENV ----------------
load_dotenv()
TOKEN = os.getenv("BOT_TOKEN")

# ---------------- LOGGING ----------------
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("encar_bot")

# ---------------- ENGINE MAP ----------------
ENGINE_MAP = {
    "B57": 2993,
    "B57D30": 2993,
    "B57D30B": 2993,
    "B58": 2998,
    "B58B30": 2998,
    "B58B30S": 2998,
}

# ---------------- PARSER ----------------
class EncarParser:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json",
            "Referer": "https://www.encar.com/",
        })

    def extract_id(self, text: str):
        m = re.search(r"(\d{6,})", text)
        return m.group(1) if m else None

    def get(self, url):
        try:
            r = self.s.get(url, timeout=10)
            log.info(f"{url} -> {r.status_code}")
            if r.status_code == 200:
                return r.json()
        except Exception as e:
            log.warning(f"Request error: {e}")
        return {}

    def deep(self, obj, key):
        if isinstance(obj, dict):
            if key in obj:
                return obj[key]
            for v in obj.values():
                r = self.deep(v, key)
                if r:
                    return r
        elif isinstance(obj, list):
            for i in obj:
                r = self.deep(i, key)
                if r:
                    return r
        return None

    def get_engine_cc(self, engine_code: str):
        if not engine_code:
            return 0
        code = engine_code.upper()
        for key in ENGINE_MAP:
            if key in code:
                return ENGINE_MAP[key]
        return 0

    def parse(self, car_id):
        inspection = self.get(f"https://api.encar.com/v1/readside/inspection/vehicle/{car_id}")
        vehicle = self.get(f"https://api.encar.com/v1/readside/vehicle/{car_id}")
        diagnosis = self.get(f"https://api.encar.com/v1/readside/diagnosis/vehicle/{car_id}")

        brand = (
            self.deep(vehicle, "makeName")
            or self.deep(inspection, "makeName")
            or "N/A"
        )

        model = (
            self.deep(vehicle, "modelName")
            or self.deep(inspection, "modelName")
            or "N/A"
        )

        fuel = self.deep(vehicle, "fuelName") or self.deep(inspection, "fuelName") or "N/A"
        mileage = self.deep(inspection, "mileage") or 0

        engine_code = self.deep(inspection, "motorType") or "N/A"
        engine_cc = self.get_engine_cc(engine_code)

        comment = None
        for i in diagnosis.get("items", []):
            if i.get("name") == "CHECKER_COMMENT":
                comment = i.get("result")

        return {
            "id": car_id,
            "brand": brand,
            "model": model,
            "fuel": fuel,
            "mileage": mileage,
            "engine": engine_code,
            "engine_cc": engine_cc,
            "comment": comment
        }


parser = EncarParser()

# ---------------- FORMAT ----------------
def format_car(data):
    return f"""
🚗 <b>{data['brand']} {data['model']}</b>

🆔 ID: {data['id']}
⛽ Fuel: {data['fuel']}
📊 Mileage: {data['mileage']} km
⚙ Engine: {data['engine']} ({data['engine_cc']} cc)

🧾 Comment:
{data.get('comment') or "N/A"}
"""

# ---------------- BOT HANDLERS ----------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Send:\n/car <url or id>\nExample:\n/car 41453346"
    )

async def car(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Send car URL or ID")
        return

    raw = " ".join(context.args)
    car_id = parser.extract_id(raw)

    if not car_id:
        await update.message.reply_text("❌ Cannot extract car ID")
        return

    await update.message.reply_text("⏳ Parsing...")

    data = parser.parse(car_id)

    await update.message.reply_text(
        format_car(data),
        parse_mode="HTML"
    )

# ---------------- MAIN ----------------
def main():
    if not TOKEN:
        print("❌ BOT_TOKEN not set")
        return

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("car", car))

    print("🚀 Bot running...")
    app.run_polling()

if __name__ == "__main__":
    main()