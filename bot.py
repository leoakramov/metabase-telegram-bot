import requests
import schedule
import time
import threading
import asyncio
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, ContextTypes

# === НАСТРОЙКИ ===
METABASE_URL = "https://metabase.beemarket.uz"
USERNAME = "Leoakramovic@gmail.com"
PASSWORD = "O5TX5tHY35qMk-"
DATABASE_ID = 3

TELEGRAM_TOKEN = "8401776902:AAE5sbnrIUxLPt-kuvCZDsb_sJOPtkcB240"

SUBSCRIBERS_FILE = "subscribers.txt"


# === METABASE ===

def get_session():
    """Авторизация в Metabase"""
    res = requests.post(
        f"{METABASE_URL}/api/session",
        json={"username": USERNAME, "password": PASSWORD},
        timeout=10
    )
    res.raise_for_status()
    return res.json()["id"]


SQL = """
SELECT
  TO_CHAR(DATE(o.created_at), 'DD.MM.YYYY') AS "Order Date",
  COUNT(*) AS "Total Orders",
  COUNT(CASE WHEN o.state = 'done' THEN 1 END) AS "Done Orders",
  COUNT(CASE WHEN o.payment_type = 'installment' THEN 1 END) AS "Installment Orders",
  COUNT(CASE WHEN o.state = 'done' AND o.payment_type = 'installment' THEN 1 END) AS "Done Installment Orders",
  ROUND(
    CASE
      WHEN COUNT(CASE WHEN o.state = 'done' THEN 1 END) = 0 THEN 0
      ELSE
        (COUNT(CASE WHEN o.state = 'done' AND o.payment_type = 'installment' THEN 1 END) * 100.0 /
         COUNT(CASE WHEN o.state = 'done' THEN 1 END))
    END, 2
  ) AS "Installment to Done Ratio (%)"
FROM
  "public"."orders" o
WHERE
  o.created_at >= CURRENT_DATE - INTERVAL '7 days'
GROUP BY
  DATE(o.created_at)
ORDER BY
  "Order Date" DESC;
"""


def fetch_data(session_id):
    """Выполняет SQL запрос"""
    headers = {"X-Metabase-Session": session_id}
    body = {
        "database": DATABASE_ID,
        "type": "native",
        "native": {"query": SQL}
    }

    res = requests.post(f"{METABASE_URL}/api/dataset", json=body, headers=headers)
    res.raise_for_status()
    return res.json()


def format_report(data):
    """Форматирует текст отчёта"""
    rows = data["data"]["rows"]
    cols = [col["name"] for col in data["data"]["cols"]]

    text = "📊 *Отчёт о продажах (последние 7 дней)*\n\n"
    for row in rows:
        r = dict(zip(cols, row))
        text += (
            f"📅 {r['Order Date']}\n"
            f"— Всего заказов: {r['Total Orders']}\n"
            f"— Done: {r['Done Orders']}\n"
            f"— Рассрочка: {r['Installment Orders']}\n"
            f"— Done + Рассрочка: {r['Done Installment Orders']}\n"
            f"— % рассрочки среди Done: {r['Installment to Done Ratio (%)']}%\n\n"
        )
    return text


# === ПОДПИСЧИКИ ===

def add_subscriber(chat_id):
    try:
        with open(SUBSCRIBERS_FILE, "r") as f:
            subs = f.read().splitlines()
    except FileNotFoundError:
        subs = []

    if str(chat_id) not in subs:
        with open(SUBSCRIBERS_FILE, "a") as f:
            f.write(str(chat_id) + "\n")


def get_subscribers():
    try:
        with open(SUBSCRIBERS_FILE, "r") as f:
            return f.read().splitlines()
    except FileNotFoundError:
        return []


# === TELEGRAM HANDLERS ===

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    add_subscriber(chat_id)

    await update.message.reply_text(
        "Привет! 👋\n"
        "Я буду присылать отчёт каждый день в 09:00 по Ташкенту.\n\n"
        "Чтобы получить отчёт прямо сейчас — команда /report"
    )


async def report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        session = get_session()
        data = fetch_data(session)
        text = format_report(data)
        await update.message.reply_text(text, parse_mode="Markdown")
    except Exception as e:
        await update.message.reply_text(f"Ошибка: {e}")


# === AUTOMATIC DAILY REPORT ===

async def send_daily_report(app):
    session = get_session()
    data = fetch_data(session)
    text = format_report(data)

    for chat_id in get_subscribers():
        try:
            await app.bot.send_message(chat_id=int(chat_id), text=text, parse_mode="Markdown")
        except:
            pass


def run_scheduler(app):
    schedule.every().day.at("04:00").do(lambda: asyncio.run(send_daily_report(app)))

    while True:
        schedule.run_pending()
        time.sleep(1)


# === MAIN ===

async def main():
    app = ApplicationBuilder().token(TELEGRAM_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("report", report))

    # scheduler in a parallel thread
    threading.Thread(target=run_scheduler, args=(app,), daemon=True).start()

    print("Bot started...")
    await app.run_polling()


if __name__ == "__main__":
    asyncio.run(main())