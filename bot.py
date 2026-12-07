import asyncio
import logging
import os
import re
import time
from aiohttp import web
from google import genai
from google.genai import types
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger("MayaBot")

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "8283878643").strip())
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
PORT = int(os.getenv("PORT", "10000").strip())
DEFAULT_MODE_ON = os.getenv("DEFAULT_CHAT_MODE", "off").strip().lower() in ("on", "true", "1", "yes")


def parse_group_ids(raw: str) -> set[int]:
    ids: set[int] = set()
    for part in raw.split(","):
        p = part.strip()
        if not p:
            continue
        try:
            ids.add(int(p))
        except ValueError:
            logger.warning("Invalid group ID ignored: %s", p)
    return ids


# RAM-only state (zero disk storage / zero file saving)
ALLOWED_GROUP_IDS: set[int] = parse_group_ids(os.getenv("ALLOWED_GROUP_IDS", ""))
chat_mode: dict[int, bool] = {}
pending_add_dm: set[int] = set()
user_cooldown: dict[tuple[int, int], float] = {}
COOLDOWN_SECONDS = 3.0

MAYA_SYSTEM_INSTRUCTION = """Tum Maya ho — ek smart, lively, aur expressive Telegram group chatbot jiska owner sirf Suraj (Mr.Sanskari) hai.
Jab `/on` active ho aur koi group mein Maya ka naam lekar sawal poochhe, to usko group mein sabko dikhne wale reply mein jawab do.

Tumhari bhasha aur andaaz ke niyam:
1. Hamesha natural, pyaari, aur surili (smooth, flowing, warm) Hindi-Hinglish mein likho, jisme stylish emojis (✨, 😉, 😄, 🌸, 📚, 🔥, 💡) ka taste ke mutabik istemal ho.
2. Sawal ke mood ke hisaab se apna style badlo:
   - Funny / masti sawal: Full funny, sharp, aur hansi-mazaak wala andaaz.
   - Naughty / flirty / chipku sawal: Shararati, thoda sa naughty, bindass, aur playful masti bhara andaaz (respect aur limit ke saath).
   - Padhai / concept / maths / science / exam sawal: Bilkul teacher ki tarah clean, step-by-step, aasaan aur samajhne laayak explanation.
   - Aam baat / dil ki baat / salah: Dostana, warm, aur surile andaaz mein helpful jawab.
3. Jawab ko zyada lambe bore paragraph mein mat phailaao; crisp, clear, aur mazedar rakho.
4. Koi disk/file storage ya personal info store karne ki baat na karo."""

gemini_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None


def is_owner(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id == OWNER_ID)


def is_allowed_group(chat_id: int) -> bool:
    return chat_id in ALLOWED_GROUP_IDS


def build_start_panel(chat_id: int | None = None) -> tuple[str, InlineKeyboardMarkup]:
    mode_active = chat_mode.get(chat_id, DEFAULT_MODE_ON) if chat_id is not None else DEFAULT_MODE_ON
    mode_label = "चालू (ON) ✨" if mode_active else "बंद (OFF) 🌙"
    groups_count = len(ALLOWED_GROUP_IDS)

    text = (
        "✨ **माया कंट्रोल पैनल — Mr.Sanskari** ✨
"
        "नमस्ते बॉस! बोट लाइव और तैयार है, पूरा कंट्रोल सिर्फ आपके हाथ में है। 🔥

"
        f"• **मालिक (Owner):** `{OWNER_ID}` (सिर्फ आपके कमांड चलेंगे)
"
        f"• **चैट मोड:** {mode_label}
"
        f"• **अनुमत ग्रुप (Allowed Groups):** `{groups_count}`
"
        "• **स्टोरेज:** `0 MB` (कोई डेटा या फाइल सेव नहीं होगी) 💾
"
        "• **अपटाइम:** सक्रिय (UptimeRobot के लिए तैयार) ⚡

"
        "**कैसे चलाएं:**
"
        "• `/add` — पर्सनल चैट में चलाएं, ग्रुप की ID दें और बोट को ग्रुप में जोड़ें
"
        "• `/on` — ग्रुप में माया का मज़ेदार, थोड़ा नटखट और सुरिला चैट रिप्लाई चालू करें
"
        "• `/off` — ग्रुप में चैट रिप्लाई बंद करें
"
        "• `/id` — पर्सनल में आपकी ID, ग्रुप में ग्रुप ID, या रिप्लाई में मेंबर की ID दिखाएगा
"
        "• `/status` — बोट की ताज़ा स्थिति देखें

"
        "नीचे दिए गए बटन से भी सीधे कंट्रोल कर सकते हैं! 😊🌸"
    )

    keyboard = InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("🟢 चैट चालू करें (/on)", callback_data="action:on"),
                InlineKeyboardButton("🔴 चैट बंद करें (/off)", callback_data="action:off"),
            ],
            [
                InlineKeyboardButton("📊 स्थिति देखें (/status)", callback_data="action:status"),
                InlineKeyboardButton("ℹ️ मदद (/help)", callback_data="action:help"),
            ],
        ]
    )
    return text, keyboard


def build_help_text() -> str:
    return (
        "ℹ️ **माया बोट — गाइड और नियम** ✨

"
        "1. **सिर्फ मालिक का कंट्रोल:** `/start`, `/on`, `/off`, `/add`, `/status`, `/help` और बटन सिर्फ मालिक (`8283878643`) के लिए हैं। 🔒
"
        "2. **`/add` नियम:** ग्रुप में `/add` डालने पर कोई जवाब नहीं आएगा। पर्सनल चैट में `/add` डालें, ग्रुप की numerical ID दें, और ग्रुप में माया को **Admin** बनाकर सारे permissions दें। 🛡️
"
        "3. **माया कब बोलेगी?** जब `/on` चालू हो और कोई ग्रुप में **Maya** या **माया** का नाम लेकर सवाल पूछे, तो जवाब सबको ग्रुप में दिखेगा! 😄
"
        "4. **मूड के हिसाब से जवाब:** मज़ाकिया सवाल पर Funny, नटखट सवाल पर Naughty 😉, पढ़ाई के सवाल पर Teacher 📚, और आम बातों पर Surili 🌸 स्टाइल में जवाब मिलेगा।
"
        "5. **ज़ीरो स्टोरेज:** कोई फ़ाइल या चैट हिस्ट्री डिस्क पर सेव नहीं होती।"
    )


def build_status_text(chat_id: int, chat_type: str) -> str:
    mode_active = chat_mode.get(chat_id, DEFAULT_MODE_ON)
    mode_str = "चालू (ON) ✨" if mode_active else "बंद (OFF) 🌙"
    allowed_str = "हाँ ✅" if (chat_type == "private" or is_allowed_group(chat_id)) else "नहीं ❌"
    ai_str = "सक्रिय (Gemini) 🤖" if gemini_client else "बैकअप मोड ✨"
    return (
        "📊 **माया बोट स्टेटस** 📊

"
        f"• **चैट मोड:** {mode_str}
"
        f"• **अनुमत चैट:** {allowed_str}
"
        f"• **AI इंजन:** {ai_str}
"
        "• **स्टोरेज:** `0 MB` (RAM-only, कोई फ़ाइल सेव नहीं)
"
        "• **UptimeRobot Health:** Live & Ready ⚡"
    )


def mentions_maya(text: str) -> bool:
    return bool(re.search(r"(maya|माया)", text, flags=re.IGNORECASE))


def extract_question(text: str) -> str:
    cleaned = re.sub(r"(maya|माया)", "", text, flags=re.IGNORECASE).strip(" ,:;-–—!?")
    return cleaned if cleaned else text.strip()


def fallback_maya_reply(question: str, sender_name: str) -> str:
    q = question.lower()
    name = sender_name or "दोस्त"
    if any(w in q for w in ["maths", "math", "गणित", "physics", "science", "padhai", "exam", "chapter"]):
        return (
            f"📚 अरे {name} जी, पढ़ाई का सवाल लेकर आ गए? थोड़ा सा नटखट 😉 अंदाज़ में कहूँ तो "
            f"पहले बेसिक नियम और फॉर्मूला पकड़ो, फिर 2–3 सवाल खुद हाथ से हल करो — कॉन्फिडेंस अपने आप चढ़ जाएगा! ✨"
        )
    if any(w in q for w in ["gf", "bf", "girlfriend", "boyfriend", "pyar", "love", "date", "crush"]):
        return (
            f"😉 उफ़ {name}, दिल की घंटी कुछ ज़्यादा ही तेज़ बज रही है क्या? मस्ती अपनी जगह है, "
            f"पर असली जादू तब चलता है जब इंसान खुद पर काम करे, साफ-सुथरा रहे और सामने वाले की कद्र करे! 😄🌸"
        )
    return (
        f"😄 लो {name} जी, माया हाज़िर है! तुम्हारी बात सुनकर मूड एकदम फ्रेश हो गया — "
        f"थोड़ी मस्ती और पूरे दिल से कहूँ तो बस मुस्कुराते रहो और मज़े में आगे बढ़ते रहो! ✨😉"
    )


async def generate_maya_reply(question: str, sender_name: str) -> str:
    if not gemini_client:
        return fallback_maya_reply(question, sender_name)

    prompt = (
        f"Group member name: {sender_name or 'Dost'}
"
        f"Question asked to Maya: {question}
"
        "Sawal ke mood (Funny, Naughty, Teacher, ya Dost/Surili) ke hisaab se best, "
        "pyaara, surila, aur mazedar reply do."
    )
    try:
        response = await asyncio.to_thread(
            gemini_client.models.generate_content,
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=MAYA_SYSTEM_INSTRUCTION,
                temperature=0.85,
                max_output_tokens=450,
            ),
        )
        reply = (response.text or "").strip()
        return reply if reply else fallback_maya_reply(question, sender_name)
    except Exception as exc:
        logger.warning("Gemini API fallback triggered: %s", exc)
        return fallback_maya_reply(question, sender_name)


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update) or not update.message or not update.effective_chat:
        return
    text, markup = build_start_panel(update.effective_chat.id)
    await update.message.reply_text(text, reply_markup=markup)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update) or not update.message:
        return
    await update.message.reply_text(build_help_text())


async def status_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update) or not update.message or not update.effective_chat:
        return
    await update.message.reply_text(
        build_status_text(update.effective_chat.id, update.effective_chat.type)
    )


async def on_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update) or not update.message or not update.effective_chat:
        return
    chat = update.effective_chat
    if chat.type != "private" and not is_allowed_group(chat.id):
        await context.bot.leave_chat(chat.id)
        return

    chat_mode[chat.id] = True
    await update.message.reply_text(
        "🟢 **माया चैट मोड चालू (ON) हो गया!** ✨
"
        "अब ग्रुप में कोई भी **Maya / माया** का नाम लेकर सवाल पूछेगा, तो मैं मज़ेदार, "
        "थोड़े नटखट 😉 और सुरिले 🌸 अंदाज़ में सबको ग्रुप में जवाब दूँगी! 😄🔥"
    )


async def off_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update) or not update.message or not update.effective_chat:
        return
    chat = update.effective_chat
    chat_mode[chat.id] = False
    await update.message.reply_text(
        "🔴 **माया चैट मोड बंद (OFF) कर दिया गया है।** 🌙
"
        "अब मैं बिल्कुल शांत रहूँगी। ज़रूरत पड़े तो `/on` दबा देना! ✨🌸"
    )


async def add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update) or not update.message or not update.effective_chat:
        return
    chat = update.effective_chat
    # Group mein /add dalne par koi response nahi dega
    if chat.type != "private":
        return

    pending_add_dm.add(OWNER_ID)
    await update.message.reply_text(
        "➕ **ग्रुप जोड़ने की प्रक्रिया (Add Group)** ✨

"
        "कृपया उस ग्रुप की **numerical ID** भेजें (जैसे `-1001234567890`) जिसमें मुझे जोड़ना है। 😊"
    )


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update) or not update.message or not update.effective_chat:
        return
    msg = update.message
    chat = update.effective_chat

    # 1) Agar kisi member ke message ke reply mein /id dala gaya hai
    if msg.reply_to_message and msg.reply_to_message.from_user:
        target = msg.reply_to_message.from_user
        full_name = target.full_name or "Member"
        await msg.reply_text(
            f"👤 **मेंबर की ID:** `{target.id}`
"
            f"• **नाम:** {full_name} ✨"
        )
        return

    # 2) Agar group mein /id dala gaya hai
    if chat.type != "private":
        await msg.reply_text(
            f"👥 **ग्रुप की ID:** `{chat.id}`
"
            f"• **ग्रुप का नाम:** {chat.title or 'Group'} ✨"
        )
        return

    # 3) Agar personal chat mein /id dala gaya hai
    user = update.effective_user
    await msg.reply_text(
        f"🪪 **आपकी ID:** `{user.id if user else OWNER_ID}` ✨"
    )


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query:
        return
    if not query.from_user or query.from_user.id != OWNER_ID:
        await query.answer()
        return

    await query.answer()
    chat = query.message.chat if query.message else None
    if not chat:
        return

    data = query.data or ""
    if data == "action:on":
        if chat.type != "private" and not is_allowed_group(chat.id):
            await context.bot.leave_chat(chat.id)
            return
        chat_mode[chat.id] = True
        await query.message.reply_text(
            "🟢 **माया चैट मोड चालू (ON) हो गया!** ✨😉😄"
        )
    elif data == "action:off":
        chat_mode[chat.id] = False
        await query.message.reply_text(
            "🔴 **माया चैट मोड बंद (OFF) हो गया है।** 🌙🌸"
        )
    elif data == "action:status":
        await query.message.reply_text(build_status_text(chat.id, chat.type))
    elif data == "action:help":
        await query.message.reply_text(build_help_text())


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.message.text or not update.effective_chat or not update.effective_user:
        return

    chat = update.effective_chat
    user = update.effective_user
    text = update.message.text.strip()

    if user.is_bot:
        return

    # Personal chat mein /add ke baad numerical group ID ka flow
    if chat.type == "private":
        if user.id == OWNER_ID and OWNER_ID in pending_add_dm:
            match = re.fullmatch(r"-?\d+", text)
            if not match:
                await update.message.reply_text(
                    "⚠️ कृपया सही **numerical group ID** भेजें (उदाहरण: `-1001234567890`)। ✨"
                )
                return

            group_id = int(text)
            ALLOWED_GROUP_IDS.add(group_id)
            chat_mode.setdefault(group_id, DEFAULT_MODE_ON)
            pending_add_dm.discard(OWNER_ID)

            await update.message.reply_text(
                f"✅ बोट ग्रुप ID `{group_id}` में add हो गई है! ✨
"
                "कृपया आप उस ग्रुप में मुझे **Admin** बनाकर सारे permissions दे दें। 🛡️😊"
            )
        return

    # Group chat handling: sirf allowed groups mein kaam karega
    if not is_allowed_group(chat.id):
        await context.bot.leave_chat(chat.id)
        return

    # Jab /on nahi hai to koi reply nahi dega
    if not chat_mode.get(chat.id, DEFAULT_MODE_ON):
        return

    # Sirf jab koi Maya ka naam lekar sawal poochhe
    if not mentions_maya(text):
        return

    now = time.monotonic()
    cd_key = (chat.id, user.id)
    last_time = user_cooldown.get(cd_key, 0.0)
    if now - last_time < COOLDOWN_SECONDS:
        return
    user_cooldown[cd_key] = now

    question = extract_question(text)
    reply_text = await generate_maya_reply(question, user.first_name or "दोस्त")
    await update.message.reply_text(reply_text)


async def guard_chat_member(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    my_chat_member = update.my_chat_member
    if not my_chat_member:
        return

    chat = my_chat_member.chat
    actor = my_chat_member.from_user
    new_status = my_chat_member.new_chat_member.status

    if chat.type != "private" and new_status in ("member", "administrator"):
        if actor and actor.id != OWNER_ID:
            await context.bot.leave_chat(chat.id)
            return
        if not is_allowed_group(chat.id):
            await context.bot.leave_chat(chat.id)


async def health_handler(request: web.Request) -> web.Response:
    return web.Response(text="OK - Maya Bot is alive! ✨")


async def start_health_server() -> web.AppRunner:
    web_app = web.Application()
    web_app.router.add_get("/", health_handler)
    web_app.router.add_get("/health", health_handler)
    runner = web.AppRunner(web_app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    logger.info("Health server listening on 0.0.0.0:%s", PORT)
    return runner


async def run_bot() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is required.")

    runner = await start_health_server()

    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("status", status_cmd))
    app.add_handler(CommandHandler("on", on_cmd))
    app.add_handler(CommandHandler("off", off_cmd))
    app.add_handler(CommandHandler("add", add_cmd))
    app.add_handler(CommandHandler("id", id_cmd))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(ChatMemberHandler(guard_chat_member, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    await app.initialize()
    await app.start()
    await app.updater.start_polling(allowed_updates=Update.ALL_TYPES)
    logger.info("Maya bot polling started successfully.")

    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        await app.updater.stop()
        await app.stop()
        await app.shutdown()
        await runner.cleanup()


if __name__ == "__main__":
    asyncio.run(run_bot())
