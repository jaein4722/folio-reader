# Design

How Snowlit looks and is laid out. This is a working direction (decided 2026-12-01) and may be replaced;
the principles in [AGENTS.md](../AGENTS.md) win over anything here.

## One UI, two windows

The Snowlit server is the app. The desktop app (planned, Tauri) and the browser (directly or through the
extension) are two windows onto the same server, the same library and the same screens. So:

- Nothing in the UI may depend on running inside the desktop app. Every screen has a URL
  (`/#/paper/<id>`), so a paper opens the same way in the app, in a browser tab or from the extension.
- In-app navigation stays in one window (library ↔ reader). In a browser, opening a paper in a new tab is
  the browser's own choice (Cmd/Ctrl-click), not a requirement.
- Open questions for packaging: does the server keep running in the tray when the app window closes (so
  the extension keeps working), and can the extension wake the app through a `snowlit://` link.

## Layout

Familiar to anyone who has used an AI paper reader (principle 2). We follow the common arrangement, never
another product's look, icons or wording (principle 9).

**Reader**
- A narrow left rail: library, outline, settings, theme.
- A slim top bar: the paper's title on the left; page, zoom and the reading tools (AI highlights, region
  capture, page translation) in the middle; BibTeX copy on the right.
- The right side: a panel and an icon rail that switches it. Clicking the active icon folds the panel.
  - **AI**: the verified bibliography card, the 3-line summary, the detailed summary, then the
    conversation, with the message box docked at the bottom. Each section has copy and regenerate.
  - **Highlights**: AI highlights and your own, with notes.
  - **Translation**: the current page's translation.
  - **Bibliography and folders**: the full BibTeX panel.
- Selecting text opens a vertical menu with shortcut keys: explain `E`, translate `T`, highlight `H`
  (with colours), ask `Enter`, copy.

**Library**
- A list, not a table: title, authors, venue and year, then the bibliography status badge and the pinned
  citation key. Verified bibliography is Snowlit's strength and stays visible on every row. A table view
  with chosen columns can come later as a second view.

## What makes it Snowlit

- **Verified bibliography up front.** The paper's bibliography card (source badge, pinned key, copy) sits
  at the top of the AI panel and in every library row.
- **The AI is always named.** Every AI section shows which connection and model answers it, before and
  after it runs (principle 5), not only the chat.
- **Lamplight marks the AI's work.** The warm lamplight from the banner (the scholar's book and the
  fireflies) is used only for what the AI did or will do: AI actions, AI highlights, AI results. Your own
  highlights are plain colour fills; AI highlights are a pale wash with an underline, so the two differ in
  shape, not only in colour (amber and yellow look alike to many colour-blind readers).

## Colour

Taken from the README banner: cool snow, the slate blue of the mountains, the night, and the lamplight.
Deliberately away from purple, a yellow moon on a night sky, and bright blue, which other paper readers use.
A first try with firefly lime looked off and was dropped.

| Name | Light | Dark | Use |
|---|---|---|---|
| Snow | `#F5F7FA` | — | light background |
| Night | `#1B3C53` (buttons), `#1D2B38` (text) | `#121C26` background | primary buttons and text; dark background |
| Mountain | `#456882` | `#9DB7CC` | links, selection, focus |
| Lamplight | `#E9A54B` | `#E9A54B` | AI actions and AI marks only, always with dark text, never as text colour |

- PDF pages stay white in both themes.
- The theme follows the operating system; Settings can pin light or dark.
- All colours are custom properties at the top of `frontend/src/styles.css`, so a new palette is a few lines.

## Type, icons, weight

- The operating system's own UI font (Apple SD Gothic Neo, Malgun Gothic, Noto Sans CJK and their Latin
  counterparts). No bundled web fonts (principle 1).
- Icons from Lucide (ISC licence), imported one by one so only the used icons ship.
- No UI kit. Plain CSS with custom properties in `frontend/src/styles.css`.
