# S.V. Engineering Workshop — Web App

A mobile-friendly workshop order management system built with Flask.

## Features
- Add / view / delete orders
- Record payments with history
- Update order status
- Export to Excel & PDF
- Download receipts
- Works on phone browser

---

## Deploy to Railway (FREE — Recommended)

### Step 1 — Create GitHub repo
1. Go to https://github.com and sign in (or create free account)
2. Click **New repository** → name it `sv-workshop` → click **Create**
3. Upload all files from this folder to the repo

### Step 2 — Deploy on Railway
1. Go to https://railway.app and sign in with GitHub
2. Click **New Project → Deploy from GitHub repo**
3. Select your `sv-workshop` repo
4. Railway auto-detects Python and deploys it
5. Click **Generate Domain** → you get a free URL like `sv-workshop.up.railway.app`
6. Open that URL on your phone — it works!

---

## Deploy to Render (FREE alternative)

1. Go to https://render.com → sign in with GitHub
2. Click **New → Web Service**
3. Connect your `sv-workshop` GitHub repo
4. Settings:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app`
5. Click **Deploy** → get a free URL

---

## Run Locally (on your PC)

```bash
pip install -r requirements.txt
python app.py
```
Then open http://localhost:5000 in your browser.

---

## Important Notes

- The database (`workshop.db`) is created automatically on first run
- On Railway/Render free tier, the database resets if the server restarts
  → For permanent storage, upgrade to a paid plan or add a PostgreSQL database
- WhatsApp reminders: pywhatkit requires a desktop browser, so it's not included
  in the web version. Use the phone number column to call customers directly.

## Files
```
sv_workshop/
├── app.py              ← Flask backend (all API routes)
├── requirements.txt    ← Python packages
├── Procfile            ← Tells Railway/Render how to start the app
└── templates/
    └── index.html      ← Full mobile-friendly frontend
```
