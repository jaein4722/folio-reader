// Snowlit site: the download button for this system, the BibTeX style demo, the header's border on scroll.
// No tracking, no third-party requests.
(() => {
  const R = "https://github.com/jaein4722/snowlit/releases/latest/download/";
  const FILES = { mac: "Snowlit-macos-arm64.dmg", win: "Snowlit-windows-x64-setup.exe", linux: "Snowlit-linux-x86_64.AppImage" };

  function system() {
    const p = ((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || navigator.userAgent).toLowerCase();
    if (p.includes("mac") || p.includes("iphone") || p.includes("ipad")) return "mac";
    if (p.includes("win")) return "win";
    if (p.includes("linux") || p.includes("x11")) return "linux";
    return null;
  }

  // Hero button and the matching download card follow the visitor's system.
  const os = system();
  const main = document.querySelector("[data-download-main]");
  if (main && os) {
    main.href = R + FILES[os];
    const label = main.querySelector("[data-label]");
    if (label) label.textContent = main.dataset["label" + os[0].toUpperCase() + os.slice(1)] || label.textContent;
    const card = document.querySelector(`[data-os="${os}"]`);
    if (card) card.classList.add("mine");
  }

  // Header border once the page scrolls.
  const top = document.querySelector(".top");
  const onScroll = () => top && top.classList.toggle("scrolled", scrollY > 8);
  addEventListener("scroll", onScroll, { passive: true }); onScroll();

  // BibTeX demo: entries rendered by Snowlit's own code (assets/bibtex.json), one per style.
  const demo = document.querySelector("[data-bibdemo]");
  if (!demo) return;
  const pre = demo.querySelector("pre code");
  const state = { venue: "dblp", preset: "standard", arxiv: "none" };
  let entries = null;
  const esc = (s) => s.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
  const paint = (text) => esc(text)
    .replace(/^(@\w+)\{([^,]+),/m, '<span class="tok-k">$1</span>{<span class="tok-key">$2</span>,')
    .replace(/^(\s+)(\w+)(\s*=)/gm, '$1<span class="tok-f">$2</span>$3');
  const show = () => {
    if (!entries) return;
    const text = entries[`${state.venue}|${state.preset}|${state.arxiv}`];
    pre.innerHTML = paint(text);
    pre.dataset.raw = text;
  };
  demo.querySelectorAll("[data-group]").forEach((group) => {
    group.addEventListener("click", (e) => {
      const b = e.target.closest("button[data-value]");
      if (!b) return;
      state[group.dataset.group] = b.dataset.value;
      group.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      show();
    });
  });
  const copy = demo.querySelector(".copy");
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(pre.dataset.raw || pre.textContent);
      const old = copy.textContent; copy.textContent = copy.dataset.done; setTimeout(() => (copy.textContent = old), 1400);
    } catch { /* the text stays selectable */ }
  });
  fetch(demo.dataset.src).then((r) => r.json()).then((d) => { entries = d; show(); }).catch(() => {});
})();
