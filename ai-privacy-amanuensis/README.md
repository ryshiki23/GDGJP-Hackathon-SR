# AmanAI app (Next.js)

See the root `README.md` for the full setup.

- `/` — one large talk button; the voice session, question card and numeric keypad.
- `/municipality`, `/municipality/[id]` — デモ用 受理画面 (reception screen with PDF preview).
- `/api/token` — creates a fresh LiveKit room per session (`amanai-<uuid>`).
- `/api/municipality/submissions/[id]/pdf` — server-side PDF proxy (the admin token stays on the server).

```bash
cp .env.example .env.local   # then fill in the values
npm install
npm run dev
```
