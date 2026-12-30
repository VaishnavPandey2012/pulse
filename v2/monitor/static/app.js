// All core actions use ordinary links or forms. Never turn monitored evidence into markup.
const offline = document.getElementById("offline");
function connectionChanged() {
  offline.hidden = navigator.onLine;
}
window.addEventListener("online", connectionChanged);
window.addEventListener("offline", connectionChanged);
connectionChanged();

for (const url of document.querySelectorAll("[data-absolute]")) {
  url.textContent = new URL(url.textContent, location.origin).href;
}

for (const button of document.querySelectorAll("[data-copy]")) {
  button.hidden = false;
  button.addEventListener("click", async () => {
    const text = button.previousElementSibling;
    const live = button.nextElementSibling;
    try {
      await navigator.clipboard.writeText(text.textContent);
      live.textContent = button.textContent = "Copied";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(text);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      live.textContent = button.textContent = "Copy manually";
    }
    window.setTimeout(() => {
      button.textContent = "Copy";
      live.textContent = "";
    }, 2600);
  });
}

// Preserve the submitter's name and value for multi-action forms.
document.addEventListener("submit", (event) => {
  const button = event.submitter;
  if (!button) return;
  if (button.getAttribute("aria-busy") === "true") {
    event.preventDefault();
    return;
  }
  button.setAttribute("aria-busy", "true");
  button.dataset.label = button.textContent;
  button.textContent = "Working…";
});
window.addEventListener("pageshow", () => {
  for (const button of document.querySelectorAll("button[aria-busy]")) {
    button.textContent = button.dataset.label;
    button.removeAttribute("aria-busy");
  }
});

const plot = document.querySelector(".plot");
if (plot) {
  const rows = [...document.querySelectorAll("[data-sample]")].reverse();
  const data = rows.map(r => r.dataset.sample === "" ? null : Number(r.dataset.sample));
  const samples = data.filter(Number.isFinite);
  if (samples.length > 1) {
    plot.hidden = false;
    const svg = plot.querySelector("svg");
    const axis = plot.querySelector(".axis");
    const readout = plot.querySelector(".readout");
    const peak = Math.max(...samples);
    const low = Math.min(...samples);
    const floor = Math.max(0, low - Math.max(10, (peak - low) * .38));
    const ceiling = peak + Math.max(10, (peak - low) * .16);
    const ns = "http://www.w3.org/2000/svg";
    function draw() {
      const w = svg.clientWidth;
      const h = svg.clientHeight;
      svg.setAttribute("viewBox", [0, 0, w, h].join(" "));
      svg.querySelectorAll(":scope > :not(defs)").forEach(node => node.remove());
      axis.replaceChildren();
      function node(tag, attrs) {
        const el = document.createElementNS(ns, tag);
        for (const [key, val] of Object.entries(attrs)) el.setAttribute(key, val);
        svg.append(el);
        return el;
      }
      for (const y of [1, h / 3, h * 2 / 3, h - 1]) {
        node("line", {class: "grid", x1: 0, y1: y, x2: w, y2: y});
      }
      const count = Math.min(w < 470 ? 4 : 7, rows.length);
      for (let i = 0; i < count; i++) {
        const label = document.createElement("span");
        const row = rows[Math.round((rows.length - 1) * i / (count - 1))];
        label.textContent = row.dataset.time.slice(0, rows.length < 10 ? 8 : 5);
        axis.append(label);
      }
      const points = data.map((val, i) => val === null ? null :
        [i * w / (rows.length - 1), (ceiling - val) / (ceiling - floor) * h]);
      let segment = [];
      for (const pt of [...points, null]) {
        if (pt) { segment.push(pt); continue; }
        if (!segment.length) continue;
        const path = "M" + segment.map(p => p.join(" ")).join(" L");
        node("path", {class:"area", d:path + " V" + h + " H" + segment[0][0] + " Z"});
        node("path", {class:"curve", d:path});
        if (segment.length === 1) node("circle", {cx: segment[0][0], cy: segment[0][1], r: 3});
        segment = [];
      }
      const cursor = node("line", {class:"cursor", y1:0, y2:h});
      const dot = node("circle", {r:4.5});
      function focus(index, tracking) {
        const point = points[index];
        const x = index * w / (points.length - 1);
        cursor.setAttribute("x1", x);
        cursor.setAttribute("x2", x);
        cursor.setAttribute("visibility", tracking ? "visible" : "hidden");
        dot.setAttribute("visibility", point ? "visible" : "hidden");
        if (point) {
          dot.setAttribute("cx", point[0]);
          dot.setAttribute("cy", point[1]);
        }
        const stamp = rows[index].dataset;
        readout.textContent = tracking ? stamp.day + " · " + stamp.time + "   " +
          (point ? data[index] + " ms" : "No response") : low + "–" + peak + " ms";
      }
      svg.onpointermove = e => {
        const position = (e.clientX - svg.getBoundingClientRect().left) / w;
        focus(Math.min(rows.length - 1, Math.max(0, Math.round(position * (rows.length - 1)))), true);
      };
      svg.onpointerleave = () => focus(rows.length - 1, false);
      focus(rows.length - 1, false);
    }
    new ResizeObserver(draw).observe(svg);
    draw();
  }
}
