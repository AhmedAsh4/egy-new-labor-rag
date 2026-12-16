# Front end: guided flow

React + TypeScript + Vite front end for the Egyptian labor law assistant,
built from the approved guided-flow mockup. Arabic (RTL) is the default; the
header button switches to English (LTR). The layout is mobile-first.

> **Placeholder data.** All amounts, calculation rules, article numbers and
> article texts are examples. They live in `src/data/placeholder/` (see the
> README there), carry `placeholder: true`, and render with an "example" tag
> plus a banner at the top of the page. The real rules and the Law 12/2003 →
> Law 14/2025 mapping are not built yet.

## Views

- **Calculate** (`#calc`): pick a situation (fired, resigned, annual leave,
  overtime) → short form → result card with the amount, step-by-step working,
  the articles it rests on, and a follow-up chat.
- **Old vs new law** (`#compare`): article pairs side by side with removed
  (`<del>`) and added (`<ins>`) words marked, and a button that opens the
  matching calculator.

## Follow-up chat and the API

The chat calls the existing FastAPI `POST /ask` (`src/api.py`) with
`{"query": "<situation>: <question>"}` and shows `answer` plus
`related_questions` as follow-up chips. Answers render as text only (no HTML),
with `**bold**` kept.

Set the API base URL at build time:

```bash
cp .env.example .env.local
# VITE_API_URL=http://localhost:8000
```

With `VITE_API_URL` empty the chat returns a labelled placeholder reply, so
the UI works without the backend.

## Commands

```bash
npm ci
npm run dev        # local dev server
npm test           # unit tests (placeholder calculator, /ask client)
npm run build      # type-check + production build into dist/
```

## Cloudflare Pages (not deployed yet)

Project settings when it is set up:

- Root directory: `frontend`
- Build command: `npm ci && npm run build`
- Output directory: `dist`
- Environment variable: `VITE_API_URL` = public API URL

Routing uses URL hashes, so no SPA redirect rule is needed. `public/_headers`
sets basic security and asset-caching headers.
