# Roadmap

Priorities come from the owner's goals: (1) exact BibTeX for LaTeX work, (2) 3-line summary,
detailed summary and whole-paper Q&A. Moonlight-style extras come after these.

## Done

- v0.1: library with nested folders, import (arXiv / DOI / PDF URL / upload / extension), verbatim BibTeX
  from DBLP → DOI → arXiv, status badges, preprint → published upgrade, per-folder `.bib` export;
  reader with summaries, explain/translate/ask on selection, region capture, AI + manual highlights,
  page translation, chat; Jev verification/routing (optional); Chrome extension; token-protected server
  mode; Drive-folder sync.
- P0: citation keys pinned across re-resolve/upgrade/paste; explicit key rename; record history;
  required-field validation per entry type.
- dblp walled off its web API and `.bib` pages for programs (anti-bot page, 2026). Lookup moved to dblp's
  SPARQL service + Crossref + arXiv; BibTeX is now rendered from structured records in one house style
  (owner's decision), with optional fields in settings, alternates (conference vs journal version), and
  source-failure reasons shown instead of silent "unresolved".
- Streaming for all text features (NDJSON); CLI customization (extra args, presets, Claude lean mode,
  custom CLI provider), command preview and speed test in settings.
- Codex without the CLI: Sign in with ChatGPT (OpenAI's documented flow for local/open-source apps) and the
  public Responses API; account models in the picker. Settings → AI 연결 (AI connections) redesigned (account block, readiness
  badges, add-connection picker, rename that updates feature assignments).

- Reader features (logic adapted from a colleague's private project, rewritten): citation cards from in-text
  citations (links and printed numbers) with lookup / BibTeX / add-to-library, link and figure hover previews,
  equation region -> LaTeX, page selection for long papers instead of truncation, PDF outline, per-paper
  position, safe PDF-URL import (public addresses only).

## Next — P1: bibliography hardening

1. Decision API as a pluggable verifier, default off: Jev (OpenRouter or TypeSafe direct), OpenAI
   Decisions (`POST /v1/decisions`), Gemini Decision 1. On provider failure fall back to manual review;
   never switch to another paid provider automatically.
2. Verifier is accept/veto only: identifier mismatch or failed code checks always win; verifier output is
   never written into bib data.
3. Code checks: BibTeX syntax, identifier agreement (record DOI vs paper DOI).
4. DOI sniffed from the PDF is accepted only if its record's title matches the paper (avoid reference DOIs).
5. Published-version detection beyond DBLP: arXiv author-supplied DOI / `journal_ref`, Crossref
   `has-preprint` / `is-preprint-of` relations (incomplete — supporting evidence only). Statuses:
   confirmed / candidate (relation unclear) / not found in queried sources / lookup failed; store sources
   and dates. Distinguish accepted manuscript from version of record.
6. User-override layer: fields the user corrected are stored separately and survive re-fetch.
7. Keep linked versions: published record + original arXiv id/record side by side.
8. When DBLP and Crossref disagree on year/pages/venue, show the diff (code, not AI).

9a. BibTeX house style (owner to decide; today dblp-like): venue names (dblp full proceedings title vs
    "Full Name (ABBR)" vs abbreviation, via a curated venue table) and author format ("First Last" vs
    "Last, First"); LaTeX-escape non-ASCII names for classic BibTeX or keep UTF-8 (biblatex).

## P1: reading quality

9. 3-line summary: research question / approach / conclusion; adapt for survey and theory papers.
   (Prompt updated; needs real-model evaluation.)
10. Detailed summary: tie results to section/table/figure numbers and pages (prompt updated; evaluate).
11. Q&A evidence: ask for short verbatim quotes as evidence, anchor them in the PDF like highlights,
    click → jump + flash. Mark claims not found in the paper.
12. Prompts out of code: `prompts/*.md` defaults + per-feature overrides in settings.
13. Speed: reuse a session per paper/chat for Claude (`claude --resume`, long-lived
    `claude --input-format stream-json`) so the paper text is sent once. ChatGPT route: no
    `previous_response_id` over HTTP; check whether prompt caching or WebSocket continuation helps.
13a. ChatGPT: several saved accounts (picker), and the "Using ChatGPT plan · Manage usage" hint near the chat box
    per OpenAI's UI guidelines.

## P2

14. Import existing `.bib` and merge: preserve keys, custom fields, case braces, LaTeX escapes; show a diff
    and affected `\cite{…}` (optionally scan a `.tex`) before applying.
15. Shortcuts: `E` explain, `T` translate, `Cmd/Ctrl+drag` region capture.
16. ~~Equation region → LaTeX~~ and ~~auto-detected equations with an fx button~~ (done; `equations.py`, font-based,
    checked on 13 papers). Gaps: adjacent displays with no text between can merge into one box; algorithm
    boxes without step numbers are sometimes offered; Word/scanned PDFs have no math fonts; use ⬚ 영역 (region capture).
17. Per-paper Markdown notes; export highlights + notes to Markdown.
18. Tag UI (field exists).
19. README: Chrome "Allow access to file URLs" for local PDFs.
20. Highlight drift in some fonts: compute rectangles from pdf.js glyph geometry instead of partial
    `<mark>` inside scaled spans.

## P3

21. ~~Smart citations~~ (done); next: "why is this cited" from the citing passages, collect cards → `.bib`.
22. ~~Cross-reference preview~~ (done); next: paragraph-aligned / layout-preserving translation, AI outline
    for PDFs without one.
23. Matching evaluation set (same version, renamed published version, similar-but-different papers):
    measure false-accept and abstain rates per verifier.

## Platform (from the principles in AGENTS.md)

24. Config and secrets in OS-conventional places: config dir per OS (macOS Application Support, Windows
    %APPDATA%, Linux XDG), secrets (API keys, ChatGPT tokens) in the OS secret store (Keychain, Credential
    Manager, Secret Service) with a file fallback. Migrate without losing anything: copy, keep reading
    `~/.config/folio`, never delete the old files automatically.
25. Packaged app on the OS webview (no bundled browser), near-zero CPU when idle.
26. Windows and Linux: run the tests and the app; file permissions (0600 means nothing on Windows), paths,
    shells for CLI providers. Only macOS has been run so far.
27. Languages: a UI language setting and `en.json` for frontend, backend and extension; messages already
    stored in the library (`lookup_error`, `upgrade_error`, `render_warnings`) become key + values.
28. Equations: exact LaTeX from the paper's arXiv source when there is one (match detected displays to the
    source by number and text), AI recognition only as the fallback and only on request. Check arXiv's terms
    for source downloads first. Proposed, not decided.
29. Overleaf companion (docs/OVERLEAF_COMPANION.md), after the citation-check groundwork.
30. Per-feature AI settings: model and effort per feature (equation, translation, summary…) on top of the
    connection, so small jobs can use a light model without a separate connection. Today a dedicated
    connection does it (`codex-light`: the lightest current ChatGPT model, effort low, used for equations).

## Decisions pending

- Name: candidates Seoan (서안) or Hanji (한지); PyPI `folio` is taken (package is `folio-reader`).
- License before going public: AGPL-3.0 (because of PyMuPDF), or switch PDF extraction to pdfplumber (MIT).
- Before going public: code marked "Adapted from a colleague's private project (used with permission)"
  needs that colleague's consent to be released under Folio's license (or must be rewritten).
- Default port: 8765 today; `24817` suggested (avoids common dev ports, Zotero 23119, ephemeral ranges).
- ChatGPT plan usage is offered to open-source and locally run personal apps; a remotely hosted deployment
  (`--host` home server) is a grey area unless the project is open source (or joins OpenAI's waitlist).

## Explicitly out of scope

Infographic generation, Agent Forum, slide generation, reading streaks, share links, team plans,
mobile apps, author metrics (h-index). Scholar Deep Search maybe later via Semantic Scholar recommendations.
