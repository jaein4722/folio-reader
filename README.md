<a id="readme-top"></a>

<div align="center">
  <img src="assets/banner.jpg" alt="Snowlit: read papers by a light you choose. A scholar reads by snowlight under the moon, with fireflies around.">
  <p>A local AI paper reader with exact BibTeX, for researchers who write in LaTeX.</p>
  <p>
    <a href="https://github.com/jaein4722/snowlit/releases"><img src="https://img.shields.io/github/v/release/jaein4722/snowlit?include_prereleases&style=flat-square" alt="Release"></a>
    <a href="https://github.com/jaein4722/snowlit/actions/workflows/release.yml"><img src="https://img.shields.io/github/actions/workflow/status/jaein4722/snowlit/release.yml?style=flat-square&label=build" alt="Build"></a>
    <img src="https://img.shields.io/badge/python-3.10%2B-111111?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+">
    <img src="https://img.shields.io/badge/macOS-tested-111111?style=flat-square&logo=apple" alt="macOS tested">
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0--or--later-blue?style=flat-square" alt="AGPL-3.0-or-later"></a>
  </p>
  <p>
    <a href="#install">Install</a>
    ·
    <a href="https://github.com/jaein4722/snowlit/issues">Report a Bug</a>
    ·
    <a href="https://github.com/jaein4722/snowlit/issues">Request a Feature</a>
    ·
    <a href="README.ko.md">한국어</a>
  </p>
</div>

> [!NOTE]
> **Snowlit is an early prototype (0.1).** The interface is in Korean for now (English is on the
> [roadmap](docs/ROADMAP.md)), it runs in your browser from a local server, and only macOS has been
> tested. A desktop app for macOS, Windows and Linux is planned.

Snowlit runs on your own computer, keeps your papers as plain files in a folder you choose, and lights
them with the AI you already use: your ChatGPT plan, Claude, an API key or a local model. It is built
around two jobs:

- **Exact BibTeX, every time.** Bibliographic data comes from dblp, Crossref and arXiv, never from an
  AI, and every entry is rendered by code in one consistent style.
- **Help with hard papers.** Summaries, explanations, translation and questions over the whole paper,
  with page citations, on a reader that feels familiar if you have used other AI paper readers.

## Install

With [uv](https://docs.astral.sh/uv/getting-started/installation/) (or `pipx install` with the same
address):

```bash
uv tool install "git+https://github.com/jaein4722/snowlit#subdirectory=backend"
snowlit                     # starts Snowlit and opens it in your browser
```

The first screen walks you through connecting an AI and importing a paper. Run `snowlit` again any time:
if it is already running, it just opens the browser. Update with `uv tool upgrade snowlit`.

- Python 3.10 or later; the UI comes prebuilt, so Node.js is not needed.
- `snowlit --library <folder>` uses another library folder (default `~/SnowlitLibrary`);
  `snowlit --no-browser` starts without opening the browser.
- To import from the browser, load `extension/` from a [download of the repository](https://github.com/jaein4722/snowlit/archive/refs/heads/main.zip)
  as an unpacked extension in Chrome (`chrome://extensions`, Developer mode).

## Features

**Bibliography you can paste into a paper**
- Import by arXiv id or URL, DOI, PDF link or file; the Chrome extension imports the page you are on.
- Records are looked up in dblp (published versions first), Crossref and arXiv; only strong title and
  author matches are accepted, and unclear ones are shown to you instead.
- One house style with presets (Compact, Standard, Extended, Custom), Classic BibTeX accents that survive
  pdfLaTeX, protected acronyms in titles, checked against real BibTeX styles.
- Citation keys never change once set, even when a preprint is upgraded to its published version.
- Folders, trash, and `.bib` export of a folder or the whole library.

**Reading help**
- 3-line and detailed summaries, and questions over the whole paper with `[p.N]` page citations.
- Explain or translate a selection (translations stay as notes), see each paragraph's translation on hover, or
  translate the whole paper into a Markdown file next to the PDF. Capture a figure or table and ask about it.
- AI highlights of contributions, methods, results and limitations, kept only if found in the text.
- Citation cards: click `[12]` in the text to see the verified reference, copy its BibTeX or add it to
  your library. Hover links to preview figures, sections and equations.
- Equations: hover a display equation and press **fx** for editable LaTeX with a live preview.

**Your own AI**
- Sign in with ChatGPT (uses your Plus or Pro plan), Claude Code CLI, Anthropic API, OpenRouter, or any
  OpenAI-compatible endpoint such as Ollama, vLLM or LM Studio. Choose one per feature.
- `snowlit mcp` lets coding agents such as Claude Code or Codex search, read and summarise your library.

## Your data

- Everything stays on your computer. Each paper is a folder with plain JSON and its PDF, so the library
  can live in a Google Drive, Dropbox or iCloud folder and sync between computers.
- Only your chosen AI and the bibliographic sources (dblp, Crossref, arXiv) receive data. There is no
  account, server or analytics.
- Settings and sign-ins are stored outside the library, in `~/.config/snowlit`, and are never synced.
- **AI never writes bibliographic data.** Requests to change it are refused before any model is called,
  bibliographic files have a single writer in the code, and agents connected over MCP get no tool to edit
  them. See [docs/BIB_GUARDRAILS.md](docs/BIB_GUARDRAILS.md).

## Use with AI agents

```bash
uv tool install --force "snowlit[mcp] @ git+https://github.com/jaein4722/snowlit#subdirectory=backend"
claude mcp add snowlit -- "$(which snowlit)" mcp       # e.g. Claude Code; Snowlit must be running
```

Agents get tools to search the library, read a paper by page, copy BibTeX, list a paper's references and
build a paper card (metadata, BibTeX, summaries, highlights). Tools that use your AI run only when asked.

## FAQ

<details>
<summary>How is this different from Zotero, or from AI paper readers?</summary>

Zotero is a full reference manager; AI paper readers help you read. Snowlit sits in between for people
who write in LaTeX: it reads with the AI you choose and produces BibTeX you can trust without fixing it
by hand, from a library that is just files on your disk.
</details>

<details>
<summary>Is it allowed to use my ChatGPT plan here?</summary>

Snowlit uses OpenAI's documented *Sign in with ChatGPT* flow for local and open-source apps and the public
Responses API. Usage counts toward your plan; you can set a limit for the app in ChatGPT's usage
settings.
</details>

<details>
<summary>What does it cost?</summary>

Snowlit itself is free. AI usage is billed by whichever service you connect; with a ChatGPT plan there is
no extra charge. Bibliographic lookups are free.
</details>

<details>
<summary>Can I run it on a home server and read from other devices?</summary>

Yes: `snowlit --host 0.0.0.0 --token <long-random-string>` (a token is required off localhost), or the
Dockerfile in `backend/`. Keep it behind a VPN such as Tailscale or an HTTPS reverse proxy.
</details>

## Why "Snowlit"?

The name means "lit by snow". It comes from the Korean idiom 형설지공 (螢雪之功), "the merit of firefly
and snow", after two poor scholars of ancient China: Che Yin, who read by the light of fireflies, and Sun
Kang, who read by snowlight on winter nights. Snow does not shine on its own; it brightens with light it
borrows. Snowlit has no AI of its own either: it lights your papers with the AI you choose, quietly, on
your own computer.

## Roadmap and contributing

See [docs/ROADMAP.md](docs/ROADMAP.md) for what is next (desktop app, English UI, more platforms) and
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for building, testing and releasing. Issues and pull requests
are welcome; please read [AGENTS.md](AGENTS.md) for the project's principles first. Release notes are in
[CHANGELOG.md](CHANGELOG.md).

## License

Distributed under the GNU Affero General Public License v3.0 or later. See [LICENSE](LICENSE).

## Acknowledgements

[dblp](https://dblp.org), [Crossref](https://www.crossref.org) and [arXiv](https://arxiv.org) for open
bibliographic data; [PDF.js](https://mozilla.github.io/pdf.js/), [PyMuPDF](https://pymupdf.readthedocs.io),
[KaTeX](https://katex.org) and [FastAPI](https://fastapi.tiangolo.com).

<p align="right">(<a href="#readme-top">back to top</a>)</p>
