# Changelog

## Unreleased

- Renamed from Folio to **Snowlit**: the package, the `snowlit` command (`snowlit mcp` for agents) and
  the `SNOWLIT_*` environment variables. On first start, settings and sign-ins are copied from
  `~/.config/folio` to `~/.config/snowlit`; the old `FOLIO_*` variables and the old extension still work,
  and an existing library stays where it is.
- New look (docs/DESIGN.md): snow, mountain-slate and night colours from the banner, with lamplight amber only for what the AI does,
  light and dark themes (follow the system or pin one in Settings), a reader with side rails, a summary and
  chat panel that names the connection answering each part, and a selection menu with shortcut keys
  (E explain, T translate, H highlight, Enter ask).

## 0.1.0 - 2026-12-01

First prototype (private) for a few researchers. macOS only so far; Korean UI.

**Library and BibTeX**
- Import by arXiv id/URL, DOI, PDF URL or upload; the Chrome extension imports the open page or a link.
- Bibliographic data comes from dblp (SPARQL), Crossref and arXiv only, and is rendered by code in one
  house style (presets Compact / Standard / Extended / Custom; Classic BibTeX accents, compile-tested).
- Citation keys are pinned; preprints can be upgraded to the published version; `.bib` export per folder.
- Bibliographic guardrails: one writer (`bib/bib_store.py`) for `bib.json` / `identity.json`, typed inputs
  only, requests to change bibliographic data refused before any AI call (docs/BIB_GUARDRAILS.md).
- Folders, trash (restorable for 30 days), library in any folder (Drive/Dropbox sync friendly).

**Reading**
- 3-line and detailed summaries, Q&A over the whole paper with page citations, explain/translate a
  selection, page translation, AI highlights, highlights and notes of your own.
- Citation cards for in-text references (verified record, BibTeX copy, add to library), link previews,
  PDF outline, reading position kept per paper.
- Equations: hover a display equation for an fx button; LaTeX preview, edit and copy (lightest ChatGPT
  model by default).

**AI**
- Your own AI per feature: Sign in with ChatGPT (plan usage), Claude Code CLI, Anthropic API,
  OpenAI-compatible (incl. OpenRouter), custom CLI.
- `folio mcp`: an MCP server so coding agents can search, read and summarise your library
  (optional extra `folio-reader[mcp]`).

**Known limits**
- Only macOS has been run. Windows/Linux, packaged app and English UI are on the roadmap.
- Not yet seen live: ChatGPT refresh-token rotation, Claude CLI streaming deltas.
- Integrity tags, quarantine and the UI confirmation gate of the guardrails are not built yet.
