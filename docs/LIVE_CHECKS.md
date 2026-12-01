# Live checks

What has been run against the real services and in a real browser, and what has not. Tests mock the network;
this file records the runs that did not. Update it when a check is run again or a new feature ships.

Results: **verified** (worked as is), **fixed** (failed, fixed with a test, then verified live), **not verified**
(with the reason). Translation is not covered here (it is being reworked separately).

## 2026-12-01 (macOS, built-in browser of the desktop app, a scratch library)

| Area | How it was checked | Result |
| --- | --- | --- |
| Jev decisions (OpenRouter Decisions API, `~typesafe/jev-latest`) | Request and answer shapes checked against OpenRouter's current docs; real `same_paper` (same work 0.98, different work 0.04) and `route` (light / strong) calls, under 1 s each | verified |
| Jev in the resolver | Grey-zone titles against live dblp with Jev on. Through the app (PDF upload, re-lookup) with the threshold lowered to 0.75 to reach the accept branch: accepted once (`bib.json` on disk has nothing from Jev; `jev_p` is kept only on `bib.candidate`), left as a candidate otherwise; a rejected candidate (0.23) accepted by hand | verified. Jev's score for the same pair varied between calls (0.64 to 0.77), so a pair near the threshold can go either way; one of six uploads came back with no candidate at all, cause not found |
| Jev chat routing | Chat with routing on: an easy question went to the light connection, a hard one to the strong one, the status line said so, `routed` was saved, the panel named "Jev: light" | verified |
| Jev failures | An unknown model made the verifier return 0 silently and the chat router switch silently | fixed: both now say Jev could not be asked; Jev also uses the OpenRouter connection's key when it has none of its own |
| ChatGPT refresh | A call inside the refresh window: refresh token rotated, new expiry, file still 0600, next call answered | verified |
| Claude CLI streaming | `claude -p --output-format stream-json`: 25 incremental deltas, first after about 4 s | verified |
| OpenAI-compatible connection | OpenRouter (`typesafe/jev-router`) streamed | verified |
| Custom CLI connection | `claude -p` as a custom command; a missing and a failing command show their reason | verified |
| Bibliography | 21 imports: arXiv ids that became ICCV/NeurIPS/ICLR/CVPR/ICML/NAACL papers, a recent arXiv-only paper, a journal DOI, an LNCS chapter, a book chapter outside dblp, two theses, a PDF URL, 12 in a row. No dblp rate limiting seen | verified |
| Theses | Crossref theses came out as `@misc` with no year and no school | fixed: `@phdthesis` / `@mastersthesis` with school and the approval year; `@misc` with "Thesis, school" when the degree is not stated |
| Duplicates | The same paper imported by DOI and then by arXiv id became two papers | fixed: the new copy is merged into the existing paper (its key kept, the arXiv id and PDF added) |
| Citation cards | Author-year references with given names (ICML style), accents split from their letter, or initials without dots got a publisher or "doi:" as the title, so lookup failed | fixed: those 5 references in BatchNorm now resolve; title guesses for 914 references in 15 other papers unchanged |
| Page text for the AI | Two-column papers: the text sent to the AI ran the two columns together line by line (41% of paragraphs intact) | fixed: the PDF's reading order (99% intact on 15 LaTeX-made papers; PDFs from Word or scanners not measured); cached text is extracted again |
| Reader AI (Claude CLI) | 3-line and detailed summaries, explain, chat with a quote and a follow-up (all with page citations), highlights (14 kept after the fix, 1 before), equation and region capture to LaTeX | verified |
| Reader AI (ChatGPT, the default) | 3-line summary, explain, explain of a captured image, equation to LaTeX through `codex-light` (`@light`, 2 s) | verified |
| Reader screen | Selection menu and explain card, citation card and link preview, equation button and LaTeX dialog, region capture menu, BibTeX panel (key rename kept through a re-lookup), outline (jumps to the section), zoom, chat from the panel | verified |
| Library and bibliography actions | PDF upload, manual BibTeX paste (a later "다시 찾기" replaces it on purpose and keeps it in the history), upgrade check for one paper and for all, manual highlights saved, adding a reference from its citation card, attaching a PDF (a non-PDF is refused) | verified |
| Crossref title search | A Crossref failure during the title search ended as a plain "not found" | fixed: the reason is shown |
| Copy | The built-in browser blocks the clipboard; the fallback dialog with the text selected appeared | verified (direct copy not checked: see below) |
| Library screen | Search, trash / restore / undo / delete for good, folders (create, drag papers in, rename, subfolder, delete), `.bib` per folder | verified |
| Library list | After a delete and a quick switch to another view, the list could show the previous view's papers | fixed |
| Settings | Saving, BibTeX preset change, keys masked in the API; the AI connections screen (readiness per connection, 테스트) | verified |
| Connection test | 테스트 showed an empty answer from a routed model (OpenRouter `typesafe/jev-router`, once in three) as a success | fixed: an empty answer is a failed test, and the test leaves room for reasoning models to answer |
| Server access | `--host` without a token refused; with `--token`: 401 without or with a wrong token, header and `?token=` accepted, the UI opens papers; a foreign Host header gets 403 | verified; `/?token=` links now also log the browser in and leave the address bar |
| MCP | A real Claude Code client over stdio: all 16 tools called and answered; a request to change a key was refused | verified |

## 2026-12-01, bibliography structure for 0.2.0

| Area | How it was checked | Result |
| --- | --- | --- |
| Venue series from dblp | Live records with their series for CVPR, NeurIPS (NIPS era), NAACL, a journal, a CVPR workshop, ACL Findings, MICCAI in LNCS and ICLR under a CoRR key (recorded in `tests/fixtures/dblp_series_live.json`); re-lookups of five papers in a scratch library | verified: workshops and Findings keep their own name; "full" uses dblp's current series name where it records no former one |
| Venue, author and arXiv options | Switched in the settings screen and saved: entries re-rendered at once (`booktitle = {CVPR}`), the key unchanged; the arXiv option on a published paper wrote `note = {arXiv:1706.03762}` / the `eprint` fields | verified |
| Field corrections | Corrected the venue of a paper in the bibliography panel, saw the source value under it, took it back | verified |
| dblp vs Crossref | Re-lookups: no differences on these papers; an arXiv DOI (VGG) is not compared | verified (a difference itself only in tests) |

## Not verified yet

- Anthropic API and OpenAI API connections: no API key on the test machine.
- Jev's accept branch at the default threshold (0.9): no live pair scored that high in a grey-zone case.
- ChatGPT sign-out revocation and a fresh sign-in: they sign the owner out, so the owner runs them.
- The Chrome extension (popup, import of the open page and of a link): needs the owner's Chrome.
- Direct copy to the clipboard in Chrome and in a packaged app (the built-in browser always falls back).
- Windows and Linux, and the packaged app (not built yet).
