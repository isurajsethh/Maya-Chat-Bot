# Maya Telegram Group Bot (Mr.Sanskari) ✨

Maya ek owner-controlled (`8283878643`), zero-storage, auto-cleaning, mood-aware Telegram group chatbot hai jo Render ke free tier aur UptimeRobot ke saath 24/7 live chalne ke liye tayyar kiya gaya hai.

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
* **Flexible Name & Continuous Chat:**
  * `Maya`, `Mayaa`, `Mayaaa`, `माया` jaise kisi bhi spelling se baat shuru ho sakti hai.
  * `/on` ke baad ek baar conversation start hone par bar-bar Maya likhne ki zaroorat nahi rehti — jab tak aap `/off` na karein ya *"tum ab chup ho jao"* na bhejein.
* **Voice Message + Auto Temp Cleanup (0 MB Storage):**
  * Group mein voice message bhejne par Maya RAM mein sun kar reply degi aur turant buffer aur kisi bhi temp file ko clean karegi.
  * Conversation samapt hote hi (`/off` ya *"tum ab chup ho jao"*) saari temp files aur RAM caches auto-delete ho jaate hain, aur har 15 minute mein background sweep bhi chalta hai taaki mahine bhar mein bhi storage na bhare.

## ⚙️ Render Environment Variables
* `BOT_TOKEN` — `@BotFather` se mila token
* `OWNER_ID` — `8283878643`
* `ALLOWED_GROUP_IDS` — Optional comma-separated initial group IDs (e.g., `-1001234567890`)
* `GEMINI_API_KEY` — Google AI Studio free-tier API key
* `DEFAULT_CHAT_MODE` — `off`
* `PORT` — Render auto-sets this (default `10000`)
