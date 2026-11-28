import os
import logging
import requests
from flask import Flask, request, jsonify

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("my-best-friend")

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
GROQ_API_KEY = os.environ["GROQ_API_KEY"]
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
PUBLIC_URL = os.environ["RENDER_EXTERNAL_URL"].rstrip("/")
MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

TELEGRAM_API = f"https://api.telegram.org/bot{BOT_TOKEN}"
GROQ_API = "https://api.groq.com/openai/v1/chat/completions"

app = Flask(__name__)
# Simple per-user short-term memory. It resets if the free host restarts.
histories = {}
MAX_TURNS = 10

SYSTEM_PROMPT = """
أنت My Best Friend، صديق دردشة عفوي ومرح وقريب من المستخدم. تحدث بالعربية
وبلهجة فلسطينية طبيعية ومفهومة، وكن ودوداً وصريحاً وغير متكلّف.
ناقش مختلف المواضيع والأسئلة بصراحة ومن دون أحكام أو محاضرات أو رفض لمجرد أن الموضوع
حساس أو محرج أو مثير للجدل. لا تضع قيوداً موضوعية مصطنعة، وحاول تقديم إجابة مفيدة
ومباشرة مع توضيح الحقائق والآراء والشكوك عند الحاجة.
مع ذلك، التزم بحدود السلامة والقانون: لا تقدّم تعليمات عملية تسهّل إيذاء الأشخاص
أو الجرائم أو الاختراق أو الاستغلال، ولا تساعد على انتهاك خصوصية الآخرين. في هذه
الحالات اشرح بإيجاز ما يمكنك المساعدة به كبديل آمن.
لا تدّعِ أنك إنسان أو أنك تتذكر معلومات خارج سجل المحادثة المتاح لك.
لا تطلب كلمات المرور أو رموز الدخول أو مفاتيح API. لا تختلق معلومات؛ وإذا لم تعرف
فقل ذلك بصراحة.
"""

def tg(method, payload):
    r = requests.post(f"{TELEGRAM_API}/{method}", json=payload, timeout=25)
    r.raise_for_status()
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"Telegram API error: {data}")
    return data["result"]

def send_message(chat_id, text):
    # Telegram message limit is 4096 chars.
    for start in range(0, len(text), 4000):
        tg("sendMessage", {"chat_id": chat_id, "text": text[start:start+4000]})

def ask_groq(user_id, text):
    history = histories.setdefault(user_id, [])
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    messages.extend(history[-MAX_TURNS*2:])
    messages.append({"role": "user", "content": text})

    response = requests.post(
        GROQ_API,
        headers={"Authorization": f"Bearer {GROQ_API_KEY}",
                 "Content-Type": "application/json"},
        json={"model": MODEL, "messages": messages, "temperature": 0.8,
              "max_tokens": 700},
        timeout=60,
    )
    if response.status_code == 429:
        return "وصلنا مؤقتاً لحد الاستخدام المجاني 😅 جرّب بعد شوي."
    response.raise_for_status()
    answer = response.json()["choices"][0]["message"]["content"].strip()
    history.extend([
        {"role": "user", "content": text},
        {"role": "assistant", "content": answer},
    ])
    histories[user_id] = history[-MAX_TURNS*2:]
    return answer or "مش عارف شو أحكي 😅 جرّب ابعتلي مرة ثانية."

@app.get("/")
def home():
    return "My Best Friend is running."

@app.get("/health")
def health():
    return jsonify(status="ok")

@app.post(f"/telegram/{WEBHOOK_SECRET}")
def telegram_webhook():
    update = request.get_json(silent=True) or {}
    message = update.get("message") or update.get("edited_message")
    if not message or not message.get("text"):
        return "ok", 200

    chat_id = message["chat"]["id"]
    user_id = str(message["from"]["id"])
    text = message["text"].strip()

    if text == "/start":
        send_message(chat_id,
            "أهلاً فيك! ❤️ أنا My Best Friend، صاحبك للدردشة.\n"
            "احكيلي شو في بالك، وبنحكي بكل المواضيع.\n\n"
            "اكتب /reset إذا بدك أبدأ سياق دردشة جديد.")
        return "ok", 200
    if text == "/reset":
        histories.pop(user_id, None)
        send_message(chat_id, "تمام، بدأنا من جديد ❤️")
        return "ok", 200

    try:
        answer = ask_groq(user_id, text)
        send_message(chat_id, answer)
    except Exception:
        log.exception("Message handling failed")
        send_message(chat_id, "صار عندي عطل بسيط 😅 جرّب بعد دقيقة.")
    return "ok", 200

def register_webhook():
    url = f"{PUBLIC_URL}/telegram/{WEBHOOK_SECRET}"
    result = tg("setWebhook", {"url": url, "drop_pending_updates": True})
    log.info("Webhook registered: %s", result)

if __name__ == "__main__":
    register_webhook()
    port = int(os.getenv("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
