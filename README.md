# DotaPing Online Server

## Deploy on Render

Create a Web Service from this `server` folder/repository.

Build command:
`pip install -r requirements.txt`

Start command:
`uvicorn app:app --host 0.0.0.0 --port $PORT`

Environment variables:
- BOT_TOKEN = token from BotFather
- APP_SECRET = a long random secret
- BASE_URL = your final Render URL, e.g. https://dotaping.onrender.com

After BASE_URL is set, redeploy/restart once so the app registers the Telegram webhook.

Open:
`https://YOUR-SERVICE.onrender.com/health`

Expected:
`{"ok":true,"version":"0.3.0"}`

## Important

The server uses Telegram webhook instead of long polling, so a free Render service can wake when Telegram sends a command.
Device tokens are signed and do not depend on SQLite persistence.
Pairing codes are kept in memory for 10 minutes, which is fine for a small test.
