// Terminal demo: types out a Saydo run, then loops.
(function () {
  const body = document.getElementById("term-body");
  if (!body) return;
  const script = [
    ["p", '$ saydo do "open youtube and search lofi beats" --live'],
    ["d", "Saydo 0.1.0 with ollama:qwen2.5vl"],
    ["d", "round 1: looking at the screen (1280x720)"],
    ["a", "  key win"],
    ["a", '  type "chrome"'],
    ["a", "  key enter"],
    ["a", "  wait 1.5"],
    ["d", "round 2: looking at the screen (1280x720)"],
    ["a", "  key ctrl+l"],
    ["a", '  type "youtube.com"'],
    ["a", "  key enter"],
    ["d", "round 3: looking at the screen (1280x720)"],
    ["a", "  click 512 74"],
    ["a", '  type "lofi beats"'],
    ["a", "  key enter"],
    ["ok", "done: 10 actions in 14.2 s"],
  ];
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function render(lines, partial) {
    body.innerHTML = "";
    lines.forEach(([cls, text]) => {
      const span = document.createElement("span");
      span.className = cls;
      span.textContent = text + "\n";
      body.appendChild(span);
    });
    if (partial) {
      const span = document.createElement("span");
      span.className = partial[0];
      span.textContent = partial[1];
      body.appendChild(span);
    }
    const caret = document.createElement("span");
    caret.className = "caret";
    caret.innerHTML = "&nbsp;";
    body.appendChild(caret);
  }

  if (reduce) { render(script); return; }

  let line = 0, ch = 0;
  const done = [];
  function tick() {
    if (line >= script.length) {
      setTimeout(() => { done.length = 0; line = 0; ch = 0; tick(); }, 3500);
      return;
    }
    const [cls, text] = script[line];
    if (cls === "p" && ch < text.length) {
      ch += 1;
      render(done, [cls, text.slice(0, ch)]);
      setTimeout(tick, 28);
      return;
    }
    done.push(script[line]);
    line += 1; ch = 0;
    render(done);
    setTimeout(tick, cls === "d" ? 520 : 240);
  }
  tick();
})();

// Copy buttons
document.querySelectorAll(".copy").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const text = document.getElementById(btn.dataset.copy).textContent;
    try {
      await navigator.clipboard.writeText(text);
      btn.textContent = "Copied";
    } catch {
      btn.textContent = "Select & copy";
    }
    setTimeout(() => (btn.textContent = "Copy"), 1800);
  });
});
