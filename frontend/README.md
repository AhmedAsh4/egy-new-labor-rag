# Front end: guided flow

React + TypeScript + Vite front end for the Egyptian labor law assistant,
built from the approved guided-flow mockup. Arabic (RTL) is the default; the
header button switches to English (LTR). The layout is mobile-first.

> **Portfolio demo, not legal advice.** The Calculate tab runs the real Law
> 14/2025 calculators in the browser (`src/lib/law`, a TypeScript port of
> `src/calculators`) and shows article text from the static search index. The
> Old vs new tab still uses example pairs from `src/data/placeholder/`, tagged
> "example" with a banner on that tab.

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
npm test           # unit tests (calculators + Python parity, search, /ask client)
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
