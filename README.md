# Maya Telegram Group Bot (Mr.Sanskari) ✨

Maya ek owner-controlled (`8283878643`), zero-storage, mood-aware Telegram group chatbot hai jo Render ke free tier aur UptimeRobot ke saath 24/7 live chalne ke liye tayyar kiya gaya hai.

## ✨ Main Features
* **Strict Owner Control (`8283878643`):** Sirf owner `/start`, `/on`, `/off`, `/add`, `/status`, `/help` aur inline buttons chala sakte hain.
* **`/add` Group Flow:**
  * Group mein `/add` dalne par koi response nahi aayega.
  * Personal chat mein `/add` dalne par Maya numerical group ID mangegi.
  * ID dene ke baad batayegi ki bot us group ID mein add ho gayi hai, aur kripya us group mein **Admin** banakar saare permissions de dein.
* **`/id` Command:**
  * Personal chat mein: Aapki ID.
  * Group mein: Group ki numerical ID.
  * Kisi member ke message ke reply mein: Us member ki ID.
* **`/on` & `/off` + Mood Replies:**
  * `/on` hone par jab koi group mein **Maya** ya **माया** ka naam lekar sawal poochhega, to group mein sabko dikhte hue **Funny**, **Naughty 😉**, **Teacher 📚**, ya **Dost/Surili 🌸** andaaz mein jawab aayega.
  * `/off` karne par bot shaant ho jayega.
* **Zero Disk Storage:** Koi file/chat history save nahi hoti; Render free storage full nahi hoga.

## ⚙️ Render Environment Variables
* `BOT_TOKEN` — `@BotFather` se mila token
* `OWNER_ID` — `8283878643`
* `ALLOWED_GROUP_IDS` — Optional comma-separated initial group IDs (e.g., `-1001234567890`)
* `GEMINI_API_KEY` — Google AI Studio free-tier API key
* `DEFAULT_CHAT_MODE` — `off`
* `PORT` — Render auto-sets this (default `10000`)

## 🚀 Deploy Steps (GitHub + Render + UptimeRobot)
1. ZIP extract karke saari files (`bot.py`, `requirements.txt`, `README.md`) apne GitHub repository mein upload karein.
2. Render par **New Web Service** banayein aur GitHub repo connect karein.
3. **Build Command:** `pip install -r requirements.txt`
4. **Start Command:** `python bot.py`
5. Environment variables add karke deploy karein, phir Render URL ka HTTP(s) monitor **UptimeRobot** mein 5-minute interval par laga dein.
