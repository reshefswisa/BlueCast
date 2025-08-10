# BlueCast v2 — Render-ready (Multi-tenant OAuth)

פריסה מהירה ב‑Render:
1) העלה את התיקיות `backend`, `frontend` ואת הקבצים `Dockerfile`, `render.yaml` לריפו GitHub.
2) ב‑Render: New → Web Service → חבר את הריפו → Deploy.
3) הוסף ENV:
   - `FLASK_SECRET` מחרוזת
   - `POLL_MINUTES` = 5
   - `X_API_KEY`, `X_API_SECRET`
   - (לקריאה מ‑X) `X_BEARER_TOKEN`
   - (לבטאות FB) `META_APP_ID`, `META_APP_SECRET` + בהמשך Page Access Token

Redirects:
- X: `https://<render-url>/auth/x/callback`
- Facebook: `https://<render-url>/auth/facebook/callback`

© BlueCast
