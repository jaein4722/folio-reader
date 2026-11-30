# Overleaf companion idea (draft, 2026-12-01)

Status: idea. Not implemented; verify the items under "To check" below first.

## Goal

Read and check **my own manuscript** being written in Overleaf with Snowlit's features (explain, translate, Q&A, summary, citation check) without leaving the editor.
Overleaf's editor and PDF preview stay as they are; Snowlit only sits on top of them.

- Do not interfere with the editor (editing the source, autocomplete, etc. are out of scope).
- Keep the features of Overleaf's preview (SyncTeX, auto-refresh, zoom) as they are.
- Not having to move to another editor is what sets it apart. (Within the scope of our survey, Moonlight has no Overleaf integration.)

## Two modes

| Mode | For | What it does |
|---|---|---|
| **Import the compiled PDF** (default) | All users (including free plans) | The extension fetches the PDF that Overleaf compiled, using the existing login, and sends it to Snowlit. No local TeX needed |
| **Git integration** (optional) | Users of Overleaf Git | Fetches the project source, compiles it with local TeX, and reads the `.tex`/`.bib` directly for per-key checks. Without TeX it falls back to PDF import |

The Git token is stored only in the config folder (`~/.config/snowlit/auth/`), like the ChatGPT sign-in.

## Layout (Overleaf editor screen)

- **Vertical toolbar:** a long strip attached to the right edge of the PDF preview area. Icons: summary · Q&A · citation check · region capture · open panel · connection on/off.
- **Selection menu:** dragging over text in the preview shows a small menu (explain · translate · ask). Overleaf's viewer is also pdf.js, so text can be selected.
- **Region capture:** drag over a figure, table or equation to get an explanation or turn it into LaTeX.
- **Right panel:** shows the summary, chat and citation check results. It opens over the preview, and closing it leaves the original screen as it was.
- **Two entry points:** the toolbar (injected into the page) and the extension icon. Both open the same features.
- **When things break:** if the toolbar position cannot be found, fall back to a small button in a corner of the screen, and if that fails too, to the extension icon. Buttons and panels are drawn in Shadow DOM so they don't mix with Overleaf's styles, and are reattached when Overleaf re-renders the screen.
- **Not doing:** no highlights painted directly on Overleaf's viewer (they break on every re-render). Highlights live in the panel list, and clicking one jumps to its page. Overleaf's PDF viewer is not replaced with Snowlit's viewer either (SyncTeX would be lost).

## Automatic PDF hand-off

- **Per-project connection:** the first time the toolbar is used, it asks "Connect this project to Snowlit?". Only connected projects are sent automatically (protects unpublished manuscripts). It can be turned off from the toolbar.
- **When:** when a compile finishes and the preview PDF changes, the extension notices and sends the new PDF to Snowlit.
- **Fewer duplicates:** same content (same hash) creates no new version. On back-to-back compiles, wait briefly and send only the last one.
- **AI does not run automatically:** the PDF goes only as far as Snowlit on my computer. AI is called only when the user presses summary, Q&A, etc.

## Versions

- "My manuscripts" entries are shown separately from the regular paper library.
- When a new PDF arrives it becomes the latest version, and about the 5 most recent are kept automatically. Versions the user **pins** (e.g. "submitted", "revision 1") are never deleted.
- If the library is in a Drive folder these get synced too, so there must be a cap on how many are kept.
- Notes and highlights are relocated in the new version by sentence content, not page number. Ones that cannot be found are kept as "notes only in an earlier version".
- AI results (summary, citation check) are stored per version.
- With Git integration, each version records its commit hash.

## Citation check

- **PDF-based (default):** look up each entry of the manuscript's reference list with the bibliography engine (dblp, Crossref, arXiv) and report things like "published version exists but cited as arXiv" or "not in library". A PDF alone does not reveal citation keys, so there is no per-key check.
- **Git-based (optional):** read the `\cite{}` keys and the `.bib` directly and report, per key, keys missing from the library, entries still pointing to a preprint, and entries that differ from Snowlit's format.
- When a new version arrives this check runs automatically (bibliography engine only, no AI). The number of issues shows as a badge on the toolbar icon (e.g. "published version available 2").
- (Later) Commit the fixed `.bib` back through Git. It touches the manuscript, so only after the user confirms, and not in the first version.
- Finding reference entries uses the same foundation as the citation card feature.

## Technical notes

- Overleaf is an https page, so requests from inside the page straight to Snowlit at `http://localhost` may be blocked. Requests go through the extension's background.
- The extension needs site permission for overleaf.com (a "can read and change your data" warning at install). Limit the permission to Overleaf only and explain why in the description.
- While compiling or after a compile error, the toolbar says something like "Press again after compiling".

## Build order

1. PDF import + "my manuscripts" display + auto-refresh + version history
2. Vertical toolbar, selection menu, right panel
3. Citation check based on the PDF's references (after the citation card work)
4. Git integration (fetch, local compile, per-key check)
5. Sending the `.bib` back

## To check

- Whether the extension can reliably get the compiled PDF's URL and the moment a compile finishes in the Overleaf editor.
- A stable place to attach the toolbar in the preview area (e.g. near the Recompile button), and whether text selection in the preview can be detected.
- Overleaf's terms of service on automation, and the plan requirements for Git integration.
- Extension behaviour in the browsers the user uses (Arc, etc.).
