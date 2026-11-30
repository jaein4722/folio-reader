# Architecture

```
 Chrome extension ──┐                        ┌── DBLP / doi.org / Crossref / arXiv  (bibliography, no AI)
                    ▼                        │
 Browser UI (React + PDF.js) ──HTTP/NDJSON──▶ FastAPI (backend/folio) ──┼── AI providers: codex / claude CLIs,
                                             │                         │   Anthropic, OpenAI-compatible, custom CLI
                                             ▼                         └── OpenRouter Decisions API (Jev, optional)
                                   Library folder (JSON + PDF)
                                   ~/.config/folio/config.json (per machine, secrets)
```

## Library on disk

```
<library>/
  folders.json                         {"folders": [{id, name, parent}]}
  papers/<pid>/meta.json               paper record (below)
  papers/<pid>/paper.pdf
  papers/<pid>/annotations.json        user highlights + notes
  papers/<pid>/text.json               extracted page text (derived, rebuildable)
  papers/<pid>/ai/summary3.json        cached AI outputs
  papers/<pid>/ai/summary.json
  papers/<pid>/ai/highlights.json
  papers/<pid>/ai/translate_pages.json
  papers/<pid>/ai/chats.json
```

`meta.json`:

```jsonc
{
  "id": "p_…", "title": "…", "authors": ["…"], "year": "2025", "venue": "…",
  "abstract": "…", "arxiv_id": "2408.00714", "doi": "…", "url": "…",
  "folders": ["f_…"], "tags": [], "has_pdf": true, "added_at": 0, "updated_at": 0,
  "bib": {
    "raw": "@inproceedings{ravi2024sam, …}",   // verbatim from source; only key + title braces edited
    "key": "ravi2024sam",                      // pinned once assigned
    "status": "dblp|doi|arxiv|manual|unresolved",
    "is_preprint": false,
    "source_url": "https://dblp.org/rec/…",
    "checked_at": 0,
    "candidate": null,                          // grey-zone DBLP hit awaiting user review
    "upgrade": null,                            // published version found for a preprint
    "history": [{ "raw": "…", "status": "dblp", "source_url": "…", "replaced_at": 0 }],
    "key_history": [{ "from": "…", "to": "…", "at": 0 }]
  }
}
```

Title/authors/year/venue are derived from `bib.raw` whenever a record is applied.

## Bibliography pipeline (`service.py`, `bib/`)

1. **Identify**: arXiv id / DOI from the import string, or sniff page 1 of the PDF
   (largest font in the top half → title; arXiv stamp; first DOI).
2. **Resolve** (`Resolver.resolve`): DBLP search by title → best non-CoRR hit with title
   similarity ≥ 0.93 → `dblp.org/rec/<key>.bib`. Else DOI via `doi.org` content negotiation
   (`Accept: application/x-bibtex`). Else the DBLP CoRR record. Else `arxiv.org/bibtex/<id>`
   (fallback: a minimal `@misc` from the arXiv API). 0.75–0.93 matches become `candidate`
   (optionally checked by the decision API; accepted only above `accept_threshold`).
3. **Apply** (`apply_bib`): validate required fields per entry type → `protect_title` → pin/assign key
   (`make_key` pattern, de-duplicated with b/c/… suffixes) → derive display fields → push the old record
   to `history`.
4. **Upgrade**: for preprints, `find_published` looks for a non-CoRR DBLP record; the user accepts it.
5. **Export**: concatenate `bib.raw` of papers in a folder (optionally with subfolders), sorted by key.

## AI layer (`ai/`)

- `providers.py`: `Provider.stream(system, messages, images) -> async iterator` of
  `{"t":"delta"|"status"}`. CLI providers spawn a process per request, write the prompt to stdin and parse
  stdout:
  - Codex: `codex exec --json --skip-git-repo-check --sandbox read-only -o <file> [-m] [-c effort] [extra] - [-i img…]`.
    Events `item.*` with `agent_message` text are diffed into deltas; `error` events are transient notices;
    `turn.failed` aborts; `-o` file is the fallback.
  - Claude: `claude -p --output-format stream-json --verbose --include-partial-messages [--model] [lean flags] [extra]`.
    `lean` = short `--system-prompt`, `--tools ""` (or `Read` with images), `--strict-mcp-config`,
    `--no-session-persistence`. (`--bare` is not used: it ignores OAuth logins.)
  - Custom: any command (`{model}` substituted) that reads stdin and prints the answer.
  - Anthropic / OpenAI-compatible: HTTP SSE streaming.
- `features.py`: `job_*` builders return a `Job` (provider name, system, messages, images, finish callback,
  lock key). `run_job` returns the finished result; `stream_job` yields events then `done`. Finish callbacks
  write caches (`ai/*.json`) or append chat turns. Paper context = page-tagged text (`[p.N]`), capped at
  ~180k chars.
- `jev.py`: decision calls through `POST https://openrouter.ai/api/alpha/decisions`
  (`noul` same-paper check, `choice` light/strong routing).

## HTTP API

```
GET     /api/health                           PUT/GET /api/settings (secrets masked)
GET/POST /api/folders     PATCH/DELETE /api/folders/{fid}
GET     /api/papers?folder=&q=&unfiled=       GET/PATCH/DELETE /api/papers/{pid}
GET/POST /api/papers/{pid}/pdf
POST    /api/import {query, folder}           POST /api/import/upload (multipart)
POST    /api/papers/{pid}/bib/resolve         PUT /api/papers/{pid}/bib {raw, use_raw_key}
PUT     /api/papers/{pid}/bib/key {key}       POST /api/papers/{pid}/bib/check-upgrade
POST    /api/papers/{pid}/bib/accept-dblp {key}
POST    /api/bib/check-upgrades               GET /api/export.bib?folder=&include_sub=
GET/PUT /api/papers/{pid}/annotations
GET     /api/papers/{pid}/ai                  cached summary3 / summary / highlights
POST    /api/papers/{pid}/ai/{kind}           non-streaming (summary3|summary|highlights|explain|translate|translate-page)
POST    /api/papers/{pid}/stream/{kind}       NDJSON (summary3|summary|explain|translate|translate-page)
GET/POST /api/papers/{pid}/chats              DELETE /api/papers/{pid}/chats/{cid}
POST    /api/papers/{pid}/chats/{cid}         non-streaming chat turn
POST    /api/papers/{pid}/chats/{cid}/stream  NDJSON chat turn
POST    /api/providers/preview                exact command line for a (possibly unsaved) CLI provider
POST    /api/providers/test                   tiny prompt; returns time to first token and total
```

Auth: if `server.token` is set, every `/api/*` call needs `x-folio-token` (or `?token=` for PDF URLs).
Without a token only localhost Host headers are served (blocks LAN access and DNS rebinding).
CORS allows localhost origins and browser-extension origins.

## Frontend

- `api.ts`: fetch wrapper (server URL + token in localStorage), `stream()` NDJSON reader.
- `Library.tsx`: folder tree (drag papers/folders), import box, upload/drop, search, `.bib` export.
- `Reader.tsx`: PDF + side panel (요약 / 질문 / 하이라이트 / 번역 / 서지·폴더), selection popover,
  region capture, streaming cards.
- `PdfView.tsx`: lazy page rendering; highlights mapped onto pdf.js text items by squashed-text matching
  (`computeRanges`) and drawn through `customTextRenderer`.
- `BibPanel.tsx`: status badges, candidate/upgrade cards, raw BibTeX, edit, key rename, history.
- `Settings.tsx`: providers (presets, extra args, command preview, test), feature→provider map, Jev.

## Extension

MV3. arXiv/DOI URLs are sent to `/api/import`; any other PDF is downloaded in the browser
(`credentials: include`, so institutional logins work) and uploaded. Opens `#/paper/<id>?token=…`;
the web app stores the token and strips it from the URL.
