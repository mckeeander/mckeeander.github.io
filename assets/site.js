(() => {
  const root = document.documentElement;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  root.classList.add("js");
  // iOS Safari only shows :active (press) styles when the page listens for touches.
  document.addEventListener("touchstart", () => {}, { passive: true });

  // ---- code blocks: fold / expand ----
  const LABELS = {
    preview: (n) => `Show all ${n} lines`,
    expanded: () => "Show less",
    folded: () => "Show code",
    unfolded: () => "Hide code",
  };
  const NEXT = { preview: "expanded", expanded: "preview", folded: "unfolded", unfolded: "folded" };

  document.querySelectorAll(".code").forEach((block) => {
    const toggle = block.querySelector(".code-toggle");
    const n = block.dataset.lines;
    const paint = () => {
      const label = LABELS[block.dataset.state];
      toggle.textContent = label ? label(n) : "";
      toggle.setAttribute("aria-expanded", String(["expanded", "unfolded"].includes(block.dataset.state)));
    };
    paint();
    // A long block's bottom fade is a button that shows every line.
    if (block.dataset.state === "preview") {
      const more = document.createElement("button");
      more.type = "button";
      more.className = "code-more";
      more.innerHTML = `<span>Show all ${n} lines &darr;</span>`;
      more.addEventListener("click", () => { block.dataset.state = "expanded"; paint(); });
      block.append(more);
    }
    toggle.addEventListener("click", () => {
      const was = block.dataset.state;
      block.dataset.state = NEXT[was] || was;
      paint();
      if (was === "expanded") block.scrollIntoView({ block: "nearest", behavior: reduce ? "auto" : "smooth" });
    });

  });

  // ---- project page: reading progress, top bar edge, table of contents ----
  const bar = document.querySelector(".topbar");
  const progress = document.querySelector(".progress");
  if (bar) {
    const onScroll = () => {
      const max = root.scrollHeight - innerHeight;
      progress.style.setProperty("--p", max > 0 ? Math.min(1, scrollY / max) : 0);
    };
    addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  const tocLinks = [...document.querySelectorAll(".toc a")];
  if (tocLinks.length && "IntersectionObserver" in window) {
    const heads = tocLinks.map((a) => document.getElementById(decodeURIComponent(a.hash.slice(1)))).filter(Boolean);
    const spy = new IntersectionObserver(() => {
      let current = heads[0];
      for (const h of heads) if (h.getBoundingClientRect().top < innerHeight * 0.3) current = h;
      tocLinks.forEach((a) => a.classList.toggle("active", a.hash === `#${current.id}`));
    }, { rootMargin: "0px 0px -60% 0px", threshold: [0, 1] });
    heads.forEach((h) => spy.observe(h));
  }

  // ---- motion: draw the page in as it scrolls into view (styles: "motion" in site.css) ----
  // The head script sets html.anim unless reduced motion is on; anim-on tells it this ran.
  if (root.classList.contains("anim")) {
    if (!("IntersectionObserver" in window)) root.classList.remove("anim");
    else {
      root.classList.add("anim-on");
      // Keep in step with the "waiting to scroll into view" list in site.css.
      const REVEAL = ".poster-kicker, .edu-card, .board .kicker, .entry, .prose > *, .cell > *, .raised, .dash-panel, .foot .wrap";
      const t0 = performance.now();
      const OPENER_DONE = 1400;  // ms: the home opener's sequence, which the education cards follow on

      // Numbers count up to their value, keeping any sign, unit and decimals ("+21.7%", "$1,204").
      const countUp = (el, delay = 0) => {
        const text = el.textContent.trim();
        const m = text.match(/^([^\d]*?)(\d[\d,]*(?:\.\d+)?)(.*)$/s);
        if (!m || el.dataset.counted) return;
        el.dataset.counted = "1";
        const [, pre, num, post] = m;
        const end = parseFloat(num.replace(/,/g, ""));
        const dec = (num.split(".")[1] || "").length;
        const fmt = (v) => pre + (num.includes(",")
          ? v.toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec })
          : v.toFixed(dec)) + post;
        const dur = 1300;
        el.textContent = fmt(0);
        setTimeout(() => {
          const start = performance.now();
          const tick = (now) => {
            const k = Math.min(1, (now - start) / dur);
            el.textContent = k < 1 ? fmt(end * (1 - Math.pow(1 - k, 4))) : text;
            if (k < 1) requestAnimationFrame(tick);
          };
          requestAnimationFrame(tick);
        }, delay);
      };
      const COUNT = ".result-value, .stat-value";
      const mark = document.querySelector(".proj-mark");
      if (mark) countUp(mark, 1000);

      // Items that come in one after another inside a revealed block.
      const stagger = (el) => {
        const kids = el.matches(".prose > ul, .prose > ol") ? el.children
          : el.matches(".prose > table") ? el.querySelectorAll("tbody tr")
          : el.matches(".dash-panel") ? el.querySelectorAll(".kpi, .dash-card") : [];
        [...kids].forEach((k, i) => k.style.setProperty("--i", Math.min(i, 12)));
      };

      const show = (el, delay) => {
        stagger(el);
        el.style.setProperty("--sd", `${delay}ms`);
        el.classList.add("in");
        el.querySelectorAll(COUNT).forEach((n) => countUp(n, delay + 250));
        if (el.matches(COUNT)) countUp(el, delay + 250);
      };

      const io = new IntersectionObserver((entries) => {
        // Whatever arrives together comes in top to bottom, a beat apart.
        const arriving = entries.filter((e) => e.isIntersecting)
          .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top || a.boundingClientRect.left - b.boundingClientRect.left);
        const elapsed = performance.now() - t0;
        arriving.forEach((e, i) => {
          const base = e.target.closest(".poster") ? Math.max(0, OPENER_DONE - elapsed) : 0;
          show(e.target, base + Math.min(i, 6) * 90);
          io.unobserve(e.target);
        });
      }, { rootMargin: "0px 0px -4% 0px", threshold: 0 });

      document.querySelectorAll(REVEAL).forEach((el) => {
        // Already scrolled past (a reload partway down): show it as it is, without playing.
        if (el.getBoundingClientRect().bottom < 0) el.classList.add("in", "m-skip");
        else io.observe(el);
      });
      // A link to a section (#heading) jumps there: show what's above the landing point at once.
      addEventListener("hashchange", () => {
        document.querySelectorAll(REVEAL).forEach((el) => {
          if (!el.classList.contains("in") && el.getBoundingClientRect().bottom < 0) { el.classList.add("in", "m-skip"); io.unobserve(el); }
        });
      });
    }
  }

  // ---- refresh button (footer) ----
  // Re-downloads this page and every stylesheet, script and icon it uses, skipping the browser's
  // cache, then reloads, so a fresh deploy shows without clearing the cache by hand.
  for (const btn of document.querySelectorAll("[data-refresh]")) {
    btn.addEventListener("click", async () => {
      if (btn.getAttribute("aria-busy") === "true") return;
      btn.setAttribute("aria-busy", "true");
      const urls = new Set([location.href.split("#")[0]]);
      document.querySelectorAll('link[rel~="stylesheet"], link[rel~="icon"], link[rel="apple-touch-icon"], link[rel="manifest"], script[src]')
        .forEach((el) => urls.add(el.href || el.src));
      await Promise.allSettled([...urls].map((u) => fetch(u, { cache: "reload", credentials: "same-origin" })));
      location.reload();
    });
  }

  // ---- math (only loaded on pages that have it) ----
  addEventListener("load", () => {
    if (window.renderMathInElement) {
      renderMathInElement(document.querySelector(".proj-body"), {
        delimiters: [
          { left: "$$", right: "$$", display: true },
          { left: "\\[", right: "\\]", display: true },
          { left: "$", right: "$", display: false },
        ],
        throwOnError: false,
      });
    }
  });
})();
