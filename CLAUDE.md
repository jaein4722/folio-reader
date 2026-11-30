# Folio (folio-reader)

A personal, local AI paper reader for an AI/computer-vision researcher who writes in LaTeX.
Two goals, in priority order:

1. **Exact BibTeX.** Bibliographic data comes from authoritative sources and is stored verbatim.
2. **Reading help.** 3-line summary, detailed summary, Q&A over the whole paper, explain/translate a
   selection, AI highlights, region (figure/table/equation) capture. All backed by the user's own AI
   (Codex CLI, Claude Code CLI, Anthropic API, OpenAI-compatible incl. OpenRouter, custom CLI).

The UI is in Korean. Write user-facing strings in Korean; code, comments and commit messages in English.

## Git rules (strict)

- Commits must be authored by the repository owner. **Never add `Co-Authored-By: Claude`, "Generated
  with Claude Code", `Claude-Session` links or any other AI attribution** to commits, PR titles or PR
  bodies. `.claude/settings.json` turns Claude Code's attribution off; keep it that way.
- Do not commit or push unless asked. Never force-push `main`.

## Layout

```
backend/folio/
  server.py          FastAPI app: REST + NDJSON streaming endpoints, auth guard, serves the built UI
  service.py         import (arXiv/DOI/PDF URL/upload), BibTeX resolve/apply, citation-key policy, export
  storage.py         file-based library (one directory per paper; syncs via Drive/Dropbox)
  config.py          per-machine settings in ~/.config/folio/config.json (secrets live here, never in the library)
  pdftext.py         PyMuPDF text extraction + first-page title/arXiv/DOI sniffing
  bib/bibtex.py      lossless BibTeX parse, set_key, protect_title, make_key
  bib/resolver.py    DBLP -> DOI (content negotiation) -> DBLP CoRR -> arXiv; optional verifier hook
  ai/providers.py    provider interface: stream() events; Codex/Claude/custom CLIs, Anthropic, OpenAI-compat
  ai/features.py     Job builders for each reading feature; run_job / stream_job
  ai/jev.py          decision-model calls (OpenRouter Decisions API): same_paper, route
  web/               BUILT frontend (committed so `pip install` works without Node)
backend/tests/       pytest; network mocked with httpx.MockTransport; fake codex/claude executables
frontend/src/        React + react-pdf (PDF.js). Library.tsx, Reader.tsx, PdfView.tsx, BibPanel.tsx, Settings.tsx, api.ts
extension/           Chrome MV3 extension: import current page/link into Folio
docs/                ARCHITECTURE.md, ROADMAP.md
```

## Commands

```bash
cd backend && pip install -e ".[dev]"      # once
cd backend && python -m pytest -q          # must stay green
cd frontend && npm install && npm run build  # type-checks, then writes backend/folio/web
cd frontend && npm run dev                 # UI on :5173, proxies /api to :8765
folio --port 8765                          # run (see README for --library, --token, --host)
```

After changing anything in `frontend/src`, run `npm run build` so `backend/folio/web` is up to date
before committing (the built assets are part of the repo).

## Invariants — do not break these

- **BibTeX is never regenerated from fields.** The raw entry from DBLP / doi.org / arXiv is stored as-is.
  The only edits allowed are `set_key()` and `protect_title()` (brace acronyms). Display fields
  (title/authors/venue/year) are *derived from* the raw entry, never the other way round.
- **No LLM in the bibliographic path.** Identification, lookup, parsing and export are deterministic code.
  The only AI allowed is an *optional, default-off* decision API used as a veto/accept signal for an
  already-found candidate. Its output must never be written into bibliographic data, and it can never
  override an identifier mismatch or a failed code check. Summaries or chat must never feed into bib data.
- **Citation keys are pinned.** Once a paper has a key it survives re-resolve, upgrade to the published
  version and manual paste (unless the user ticks "use pasted key"). Keys change only via `rename_key()`.
  Replaced records go to `bib.history`.
- **Auto-accept only on a strong match.** DBLP title similarity >= 0.93; the grey zone (0.75–0.93) is
  left as `bib.candidate` for the user (or the optional verifier).
- **Library files are plain JSON + PDF, one directory per paper**, written atomically. Don't introduce a
  database file into the library folder (breaks Drive/Dropbox sync).
- **Secrets stay out of the library folder** and are masked in `GET /api/settings`.
- Without a token the server answers only for localhost Host headers; with `--host` other than
  localhost a token is mandatory.
- AI highlights are kept only if the sentence is found in the extracted text (`_anchor`).

## Conventions

- Every new backend behavior gets a pytest test. Use fixtures/mocks for DBLP, Crossref, arXiv, doi.org,
  OpenRouter; never hit the network in tests. CLI providers are tested with fake executables
  (see `tests/test_streaming.py`).
- Streaming protocol: NDJSON lines `{"t":"status"|"delta","text":...}`, ending in `{"t":"done","result":...}`
  or `{"t":"error","message":...}`. Errors are reported in-band (HTTP 200).
- Providers: implement `stream()`; `complete()` is derived. CLI providers implement `build()` so the
  settings screen can preview the exact command.
- Keep prompts in `ai/features.py` (`job_*` functions) until they move to editable files (see ROADMAP).

## Things that were never verified against the live services

The sandbox this was built in had no access to DBLP, arXiv, doi.org, Crossref, OpenRouter or a logged-in
Codex/Claude. Parsers follow the documented formats and are covered by mocks, but the first real runs
should be watched: DBLP JSON hits, `arxiv.org/bibtex/<id>`, doi.org BibTeX, `codex exec --json` events
(`item.updated` may or may not carry partial text), `claude -p --output-format stream-json` deltas.
