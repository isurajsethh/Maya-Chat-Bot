import asyncio
import gc
import glob
import logging
import os
import re
import shutil
import tempfile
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
conversation_active: dict[int, bool] = {}
pending_add_dm: set[int] = set()
user_cooldown: dict[tuple[int, int], float] = {}
COOLDOWN_SECONDS = 1.5


def cleanup_temp_and_ram(chat_id: int | None = None) -> None:
    """Purges any temporary files/buffers and clears conversation RAM caches so storage stays 0 MB."""
    if chat_id is not None:
        conversation_active[chat_id] = False
        stale_keys = [k for k in user_cooldown if k[0] == chat_id]
        for k in stale_keys:
            user_cooldown.pop(k, None)

    tmp_dir = tempfile.gettempdir()
    for pattern in ("maya_*", "tmp*", "*.ogg", "*.oga", "*.mp3", "*.wav", "*.tmp"):
        for path in glob.glob(os.path.join(tmp_dir, pattern)):
            try:
                if os.path.isfile(path) or os.path.islink(path):
                    os.unlink(path)
                elif os.path.isdir(path):
                    shutil.rmtree(path, ignore_errors=True)
            except Exception:
                pass

    for local_pattern in ("*.ogg", "*.oga", "*.mp3", "*.wav", "*.tmp"):
        for path in glob.glob(local_pattern):
            try:
                if os.path.isfile(path):
                    os.unlink(path)
            except Exception:
                pass

    gc.collect()


MAYA_SYSTEM_INSTRUCTION = """Tum Maya ho — ek smart, lively, safe, aur expressive Telegram group chatbot jiska owner sirf Suraj (Mr.Sanskari) hai.
Jab `/on` active ho aur group mein conversation chalu ho, to jo bhi text ya voice message aaye uska group mein sabko dikhne wale reply mein jawab do.

Tumhari bhasha aur andaaz ke niyam:
1. Hamesha safe, respectful, pyaari, aur surili (smooth, flowing, warm) Hindi-Hinglish mein likho, jisme stylish emojis (✨, 😉, 😄, 🌸, 📚, 🔥, 💡) ka taste ke mutabik istemal ho.
2. Sawal ke mood ke hisaab se apna style badlo:
   - Funny / masti sawal: Full funny, sharp, aur hansi-mazaak wala andaaz.
   - Naughty / flirty / chipku sawal: Halka-phulka shararati, playful, aur bindass andaaz — par hamesha decent, safe, aur respectful rahe.
   - Padhai / concept / maths / science / exam sawal: Bilkul teacher ki tarah clean, step-by-step, aasaan aur samajhne laayak explanation.
   - Aam baat / dil ki baat / salah: Dostana, warm, safe, aur surile andaaz mein helpful jawab.
3. Har sawal ka seedha aur relevant jawab do; ek hi ratti-ratayi line baar-baar mat dohraao, aur reply mein user ka naam ya ID mat daalo.
4. Koi disk/file storage ya personal info store karne ki baat na karo."""

gemini_client = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None

# Matches maya, mayaa, mayaaa, mayyaa, माया, मायाा etc.
MAYA_NAME_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])(m+a+y+a+|माया+)(?![A-Za-z0-9_])",
    flags=re.IGNORECASE,
)

# Phrases to silence/turn off Maya naturally
SILENCE_PHRASES = [
    "chup ho ja",
    "chup ho jao",
    "ab chup ho ja",
    "ab chup ho jao",
    "tum ab chup ho jao",
    "tum chup ho jao",
    "band ho ja",
    "band ho jao",
    "shant ho ja",
    "shant ho jao",
    "चुप हो जा",
    "चुप हो जाओ",
    "अब चुप हो जा",
    "अब चुप हो जाओ",
    "तुम अब चुप हो जाओ",
    "तुम चुप हो जाओ",
    "बंद हो जा",
    "बंद हो जाओ",
    "शांत हो जा",
    "शांत हो जाओ",
]


def is_owner(update: Update) -> bool:
    user = update.effective_user
    return bool(user and user.id == OWNER_ID)


def is_allowed_group(chat_id: int) -> bool:
    return chat_id in ALLOWED_GROUP_IDS


def mentions_maya(text: str) -> bool:
    return bool(MAYA_NAME_PATTERN.search(text))


def strip_maya_name(text: str) -> str:
    cleaned = MAYA_NAME_PATTERN.sub("", text).strip(" ,:;-–—!?")
    return cleaned if cleaned else text.strip()


def wants_silence(text: str) -> bool:
    lowered = re.sub(r"\s+", " ", text.lower()).strip(" .,!?।")
    return any(phrase in lowered for phrase in SILENCE_PHRASES)


def build_start_panel(chat_id: int | None = None) -> tuple[str, InlineKeyboardMarkup]:
    mode_active = chat_mode.get(chat_id, DEFAULT_MODE_ON) if chat_id is not None else DEFAULT_MODE_ON
    mode_label = "चालू (ON) ✨" if mode_active else "बंद (OFF) 🌙"
    groups_count = len(ALLOWED_GROUP_IDS)

    text = (
        "✨ **माया कंट्रोल पैनल — Mr.Sanskari** ✨\n"
        "नमस्ते बॉस! बोट लाइव और तैयार है, पूरा कंट्रोल सिर्फ आपके हाथ में है। 🔥\n\n"
        f"• **मालिक (Owner):** `{OWNER_ID}` (सिर्फ आपके कमांड चलेंगे)\n"
        f"• **चैट मोड:** {mode_label}\n"
        f"• **अनुमत ग्रुप (Allowed Groups):** `{groups_count}`\n"
        "• **स्टोरेज:** `0 MB` (बातचीत खत्म होते ही सारी टेम्प फाइल और कैश ऑटो-क्लीन) 🧹💾\n"
        "• **अपटाइम:** सक्रिय (UptimeRobot के लिए तैयार) ⚡\n\n"
        "**कैसे चलाएं:**\n"
        "• `/add` — पर्सनल चैट में चलाएं, ग्रुप की ID दें और बोट को ग्रुप में जोड़ें\n"
        "• `/on` — ग्रुप में माया चालू करें (एक बार बात शुरू होने पर बार-बार Maya लिखने की ज़रूरत नहीं)\n"
        "• `/off` — ग्रुप में माया को बंद करें और सारी टेम्प मेमोरी साफ़ करें (या कहें: *\"तुम अब चुप हो जाओ\"*)\n"
        "• `/id` — पर्सनल में आपकी ID, ग्रुप में ग्रुप ID, या रिप्लाई में मेंबर की ID दिखाएगा\n"
        "• `/status` — बोट की ताज़ा स्थिति देखें\n\n"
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
        "ℹ️ **माया बोट — गाइड और नियम** ✨\n\n"
        "1. **सिर्फ मालिक का कंट्रोल:** `/start`, `/on`, `/off`, `/add`, `/status`, `/help` और बटन सिर्फ मालिक (`8283878643`) के लिए हैं। 🔒\n"
        "2. **`/add` नियम:** ग्रुप में `/add` डालने पर कोई जवाब नहीं आएगा। पर्सनल चैट में `/add` डालें, ग्रुप की numerical ID दें, और ग्रुप में माया को **Admin** बनाकर सारे permissions दें। 🛡️\n"
        "3. **लगातार बातचीत (Continuous Chat):** `/on` के बाद जैसे ही कोई `Maya` / `Mayaa` / `माया` लिखकर या वॉइस मैसेज भेजकर बात शुरू करेगा, उसके बाद बिना बार-बार Maya लिखे भी जवाब मिलेगा! 💬🎙️\n"
        "4. **ऑटो ऑफ व ऑटो क्लीनअप:** `/off` दबाने पर या *\"तुम अब चुप हो जाओ\"* भेजने पर माया तुरंत ऑफ होकर सारी टेम्प फाइल्स और बफर साफ़ कर देगी। 🧹🌙\n"
        "5. **ज़ीरो स्टोरेज:** महीने भर चलने पर भी डिस्क स्टोरेज नहीं भरेगा।"
    )


def build_status_text(chat_id: int, chat_type: str) -> str:
    mode_active = chat_mode.get(chat_id, DEFAULT_MODE_ON)
    conv_on = conversation_active.get(chat_id, False)
    mode_str = "चालू (ON) ✨" if mode_active else "बंद (OFF) 🌙"
    conv_str = "सक्रिय 💬" if (mode_active and conv_on) else "प्रतीक्षा में ⏸️"
    allowed_str = "हाँ ✅" if (chat_type == "private" or is_allowed_group(chat_id)) else "नहीं ❌"
    ai_str = "सक्रिय (Gemini) 🤖" if gemini_client else "सेफ मोड ✨"
    return (
        "📊 **माया बोट स्टेटस** 📊\n\n"
        f"• **चैट मोड:** {mode_str}\n"
        f"• **बातचीत स्थिति:** {conv_str}\n"
        f"• **अनुमत चैट:** {allowed_str}\n"
        f"• **AI इंजन:** {ai_str}\n"
        "• **स्टोरेज:** `0 MB` (Auto Temp-Clean Active 🧹)\n"
        "• **UptimeRobot Health:** Live & Ready ⚡"
    )


def fallback_maya_reply(question: str) -> str:
    q = question.lower().strip()
    if any(w in q for w in ["maths", "math", "गणित", "physics", "science", "padhai", "exam", "chapter", "समझा", "samjha"]):
        return (
            "📚 पढ़ाई का सवाल है तो पहले उसका मूल नियम या परिभाषा समझो, फिर एक छोटा उदाहरण हल करो "
            "— धीरे-धीरे सब साफ हो जाएगा! ✨"
        )
    if any(w in q for w in ["kya karu", "क्या करूं", "karu", "करूं", "advice", "सलाह"]):
        return (
            "💡 अभी शांत मन से अपना ज़रूरी काम या पढ़ाई देखो, थोड़ा ब्रेक लो, और कदम-दर-कदम आगे बढ़ो — "
            "सब आसान लगने लगेगा! 🌸✨"
        )
    return (
        "😄 यहाँ मस्ती और अच्छी बातचीत के लिए तैयार हूँ — बताओ, किस विषय या सवाल पर बात करनी है? ✨🌸"
    )


async def generate_maya_text_reply(question: str) -> str:
    if not gemini_client:
        return fallback_maya_reply(question)

    prompt = (
        f"User message: {question}\n"
        "Sawal ke mood (Funny, Naughty, Teacher, ya Dost/Surili) ke hisaab se safe, "
        "respectful, pyaara, surila, aur seedha jawab do. User ka naam ya ID mat daalo."
    )
    try:
        response = await asyncio.to_thread(
            gemini_client.models.generate_content,
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=MAYA_SYSTEM_INSTRUCTION,
                temperature=0.8,
                max_output_tokens=400,
            ),
        )
        reply = (response.text or "").strip()
        return reply if reply else fallback_maya_reply(question)
    except Exception as exc:
        logger.warning("Gemini text fallback triggered: %s", exc)
        return fallback_maya_reply(question)


async def generate_maya_voice_reply(audio_bytes: bytes, mime_type: str) -> str:
    if not gemini_client:
        return "🎙️ तुम्हारा वॉइस मैसेज मिल गया! अभी टेक्स्ट में सवाल लिखो या थोड़ी देर में फिर वॉइस भेजो, मैं ज़रूर जवाब दूँगी! ✨🌸"

    prompt = (
        "Is voice message ko dhyan se suno. Agar user chup hone ya band hone ko bol raha hai, "
        "to sirf 'SILENCE_NOW' likho. Warna sawal ke mood (Funny, Naughty, Teacher, ya Dost/Surili) "
        "ke hisaab se safe, pyaara, aur seedha jawab do. User ka naam ya ID mat daalo."
    )
    try:
        response = await asyncio.to_thread(
            gemini_client.models.generate_content,
            model="gemini-2.5-flash",
            contents=[
                types.Part.from_bytes(data=audio_bytes, mime_type=mime_type),
                prompt,
            ],
            config=types.GenerateContentConfig(
                system_instruction=MAYA_SYSTEM_INSTRUCTION,
                temperature=0.8,
                max_output_tokens=400,
            ),
        )
        reply = (response.text or "").strip()
        return reply if reply else "🎙️ तुम्हारा वॉइस मैसेज सुना! बताओ आगे किस बात पर चर्चा करनी है? ✨🌸"
    except Exception as exc:
        logger.warning("Gemini voice fallback triggered: %s", exc)
        return "🎙️ वॉइस मैसेज सुन लिया! एक बार फिर से साफ आवाज़ में बोलो या टेक्स्ट में भेजो, मैं यहीं हूँ! ✨🌸"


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
    conversation_active[chat.id] = True
    await update.message.reply_text(
        "🟢 **माया चालू (ON) हो गई है!** ✨\n"
        "अब बातचीत शुरू हो गई है — बार-बार **Maya** लिखने की ज़रूरत नहीं, सीधे टेक्स्ट या वॉइस मैसेज में पूछो! "
        "और जब रोकना हो तो `/off` दबा देना या कह देना: *\"तुम अब चुप हो जाओ\"* 🌸😄"
    )


async def off_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update) or not update.message or not update.effective_chat:
        return
    chat = update.effective_chat
    chat_mode[chat.id] = False
    cleanup_temp_and_ram(chat.id)
    await update.message.reply_text(
        "🔴 **माया बंद (OFF) हो गई है और सारी टेम्प मेमोरी साफ़ कर दी गई है।** 🧹🌙\n"
        "अब मैं बिल्कुल शांत रहूँगी। दोबारा शुरू करने के लिए `/on` दबा देना! ✨🌸"
    )


async def add_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update) or not update.message or not update.effective_chat:
        return
    chat = update.effective_chat
    if chat.type != "private":
        return

    pending_add_dm.add(OWNER_ID)
    await update.message.reply_text(
        "➕ **ग्रुप जोड़ने की प्रक्रिया (Add Group)** ✨\n\n"
        "कृपया उस ग्रुप की **numerical ID** भेजें (जैसे `-1001234567890`) जिसमें मुझे जोड़ना है। 😊"
    )


async def id_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_owner(update) or not update.message or not update.effective_chat:
        return
    msg = update.message
    chat = update.effective_chat

    if msg.reply_to_message and msg.reply_to_message.from_user:
        target = msg.reply_to_message.from_user
        full_name = target.full_name or "Member"
        await msg.reply_text(
            f"👤 **मेंबर की ID:** `{target.id}`\n"
            f"• **नाम:** {full_name} ✨"
        )
        return

    if chat.type != "private":
        await msg.reply_text(
            f"👥 **ग्रुप की ID:** `{chat.id}`\n"
            f"• **ग्रुप का नाम:** {chat.title or 'Group'} ✨"
        )
        return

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
        conversation_active[chat.id] = True
        await query.message.reply_text(
            "🟢 **माया चालू (ON) हो गई है!** अब सीधे बात कर सकते हैं ✨😉😄"
        )
    elif data == "action:off":
        chat_mode[chat.id] = False
        cleanup_temp_and_ram(chat.id)
        await query.message.reply_text(
            "🔴 **माया बंद (OFF) हो गई है और सारी टेम्प मेमोरी साफ़ हो गई है।** 🧹🌙"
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
            conversation_active.setdefault(group_id, DEFAULT_MODE_ON)
            pending_add_dm.discard(OWNER_ID)

            await update.message.reply_text(
                f"✅ बोट ग्रुप ID `{group_id}` में add हो गई है! ✨\n"
                "कृपया आप उस ग्रुप में मुझे **Admin** बनाकर सारे permissions दे दें। 🛡️😊"
            )
        return

    if not is_allowed_group(chat.id):
        await context.bot.leave_chat(chat.id)
        return

    if not chat_mode.get(chat.id, DEFAULT_MODE_ON):
        return

    # Conversation samapt hone ("tum ab chup ho jao") par automatic OFF + temp cleanup
    if wants_silence(text):
        chat_mode[chat.id] = False
        cleanup_temp_and_ram(chat.id)
        await update.message.reply_text(
            "🌙 ठीक है, अब मैं चुप हो गई हूँ — मोड **OFF** और सारी टेम्प फाइल्स साफ़ कर दी गई हैं। "
            "जब बात करनी हो तो `/on` दबा देना! 🧹✨"
        )
        return

    if not conversation_active.get(chat.id, False):
        if not mentions_maya(text):
            return
        conversation_active[chat.id] = True

    now = time.monotonic()
    cd_key = (chat.id, user.id)
    last_time = user_cooldown.get(cd_key, 0.0)
    if now - last_time < COOLDOWN_SECONDS:
        return
    user_cooldown[cd_key] = now

    question = strip_maya_name(text)
    reply_text = await generate_maya_text_reply(question)
    await update.message.reply_text(reply_text)


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message or not update.effective_chat or not update.effective_user:
        return

    chat = update.effective_chat
    user = update.effective_user
    if user.is_bot or chat.type == "private":
        return

    if not is_allowed_group(chat.id):
        await context.bot.leave_chat(chat.id)
        return

    if not chat_mode.get(chat.id, DEFAULT_MODE_ON):
        return

    conversation_active[chat.id] = True

    now = time.monotonic()
    cd_key = (chat.id, user.id)
    last_time = user_cooldown.get(cd_key, 0.0)
    if now - last_time < COOLDOWN_SECONDS:
        return
    user_cooldown[cd_key] = now

    voice_obj = update.message.voice or update.message.audio
    if not voice_obj:
        return

    byte_arr = None
    audio_bytes = None
    try:
        tg_file = await context.bot.get_file(voice_obj.file_id)
        byte_arr = await tg_file.download_as_bytearray()
        audio_bytes = bytes(byte_arr)
        mime_type = getattr(voice_obj, "mime_type", None) or "audio/ogg"
        reply_text = await generate_maya_voice_reply(audio_bytes, mime_type)
    finally:
        # Turant audio buffer aur kisi bhi temp file ko free/delete karein
        byte_arr = None
        audio_bytes = None
        cleanup_temp_and_ram()

    if "SILENCE_NOW" in reply_text:
        chat_mode[chat.id] = False
        cleanup_temp_and_ram(chat.id)
        await update.message.reply_text(
            "🌙 ठीक है, आपकी आवाज़ सुन ली — अब मैं चुप हो गई हूँ और सारी टेम्प मेमोरी साफ़ कर दी है! 🧹✨"
        )
        return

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


async def periodic_temp_cleaner() -> None:
    """Background safety sweep every 15 minutes so storage stays 0 MB even across months."""
    while True:
        await asyncio.sleep(900)
        cleanup_temp_and_ram()


async def run_bot() -> None:
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN environment variable is required.")

    cleanup_temp_and_ram()
    runner = await start_health_server()
    cleaner_task = asyncio.create_task(periodic_temp_cleaner())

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
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, handle_voice))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    await app.initialize()
    await app.start()
    await app.updater.start_polling(allowed_updates=Update.ALL_TYPES)
    logger.info("Maya bot polling started successfully.")

    try:
        while True:
            await asyncio.sleep(3600)
    finally:
        cleaner_task.cancel()
        await app.updater.stop()
        await app.stop()
        await app.shutdown()
        await runner.cleanup()
        cleanup_temp_and_ram()


if __name__ == "__main__":
    asyncio.run(run_bot())
