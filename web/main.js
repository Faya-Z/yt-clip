"use strict";
const $ = (id) => document.getElementById(id),
  all = (q) => Array.from(document.querySelectorAll(q));
const video = $("video"),
  range = $("seek"),
  layer = $("text"),
  bg = $("bg");
let config,
  source,
  result,
  edits = [],
  index = 0,
  page = "home",
  muted = false,
  proxyStart = null;
let timer,
  toastTimer,
  stopping = false,
  busy = false,
  paintKey = "",
  lastCue = -1,
  lastBg = 0;
const inputs = { chat: "", heat: "", sub: "" },
  colours = { Sky: "#51CEFF", Lime: "#B9FF5C", Coral: "#ff5747", Gold: "#ffda4e", White: "#ffffff" };
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (k) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[k],
  );
const nameOf = (s) => s.split(/[\\/]/).pop(),
  round = (n) => Math.round(n * 1000) / 1000;
const clamp = (x, a, b) => Math.max(a, Math.min(x, b)),
  pad = (x) => String(x).padStart(2, "0");
function clock(t, detail = false) {
  t = Math.max(0, Math.round(t * 1000) / 1000);
  let h = Math.floor(t / 3600),
    m = Math.floor((t % 3600) / 60),
    s = Math.floor(t % 60);
  return (
    (h ? h + ":" + pad(m) : m) +
    ":" +
    pad(s) +
    (detail ? "." + String(Math.round(t * 1000) % 1000).padStart(3, "0") : "")
  );
}
function parse(s) {
  return round(
    s
      .trim()
      .split(":")
      .reduce((a, x) => a * 60 + Number(x), 0),
  );
}
function msg(text, bad = false) {
  clearTimeout(toastTimer);
  $("toast").hidden = false;
  $("toast").textContent = text;
  $("toast").className = bad ? "bad" : "";
  toastTimer = setTimeout(() => ($("toast").hidden = true), bad ? 10500 : 4100);
}
const safe = (fn) => async (e) => {
  try {
    await fn(e);
  } catch (ex) {
    msg(ex.message || String(ex), true);
  }
};
async function api(path, data) {
  const r = await fetch(
    "/api/" + path,
    data === undefined
      ? {}
      : {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-StreamCut": config.token },
          body: JSON.stringify(data),
        },
  );
  const j = await r.json();
  if (!r.ok) throw Error(j.error || "Request failed.");
  return j;
}
function show(id) {
  if (id !== "editor") video.pause();
  if (id !== "exports") $("gallery").replaceChildren();
  page = id;
  for (let p of ["home", "editor", "exports"]) $(p).hidden = p !== id;
  ["new", "resume", "library"].forEach((x, i) =>
    $(x).classList.toggle("on", ["home", "editor", "exports"][i] === id),
  );
  scrollTo(0, 0);
}
function wait(ms) {
  return new Promise((r) => setTimeout(r, ms));
}
async function task(kind, body, title) {
  if (busy) throw Error("Another job is running.");
  busy = true;
  stopping = false;
  $("toast").hidden = true;
  $("task").textContent = title;
  $("status").textContent = "Starting…";
  $("bar").value = 0;
  $("percent").textContent = "";
  $("cancel").disabled = false;
  $("progress").showModal();
  try {
    const job = await api(kind, body);
    while (true) {
      const j = await api("job");
      if (j.id !== job.id) throw Error("A newer job replaced this one.");
      if (j.state === "done") return j.result;
      if (j.state !== "working") throw Error(j.message || "Job stopped.");
      $("bar").value = j.fraction;
      $("status").textContent = j.message;
      $("percent").textContent = Math.floor(100 * j.fraction) + "%";
      await wait(450);
    }
  } finally {
    $("progress").close();
    busy = false;
  }
}
$("progress").oncancel = (e) => e.preventDefault();
$("cancel").onclick = safe(async () => {
  stopping = true;
  $("cancel").disabled = true;
  await api("cancel", {});
});
function makeArt() {
  const canvas = $("art"),
    c = canvas.getContext("2d"),
    w = canvas.width,
    h = canvas.height;
  c.clearRect(0, 0, w, h);
  let seed = 17;
  const r = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const a = 435,
    b = 750;
  c.fillStyle = "#ff704210";
  c.fillRect(a, 17, b - a, h - 34);
  for (let i = 0; i < w; i += 9) {
    const x = i / w;
    const env =
      0.14 +
      0.45 * Math.exp(-Math.pow((x - 0.19) * 13, 2)) +
      0.67 * Math.exp(-Math.pow((x - 0.47) * 13, 2)) +
      0.54 * Math.exp(-Math.pow((x - 0.56) * 19, 2)) +
      0.39 * Math.exp(-Math.pow((x - 0.79) * 13, 2)) +
      0.08 * Math.sin(x * 63);
    let amp = Math.max(4, (0.34 + r() * 0.66) * env * 102);
    c.globalAlpha = Math.min(1, x * 12, (1 - x) * 12);
    c.fillStyle = i > a && i < b ? "#ff814e" : "#5f626d";
    c.beginPath();
    c.roundRect(i, h / 2 - amp, 5, amp * 2, 2.5);
    c.fill();
  }
  c.globalAlpha = 1;
  c.fillStyle = "#ff8055";
  c.strokeStyle = "#ff7042";
  c.lineWidth = 2;
  c.beginPath();
  c.roundRect(a, 17, b - a, h - 34, 9);
  c.stroke();
  for (let i of [a, b]) {
    c.beginPath();
    c.roundRect(i - 5, 17, 10, h - 34, 4);
    c.fill();
    c.fillStyle = "#5c3525";
    c.fillRect(i - 1, h / 2 - 13, 2, 26);
    c.fillStyle = "#ff8055";
  }
}
function videoUrl() {
  return $("youtube").value.trim();
}
function speechNotice() {
  let mode = document.querySelector("[name=mode]:checked").value;
  const possible = source?.audio !== false && !inputs.sub && mode !== "signals";
  $("language").hidden = !possible;
  $("speechNote").innerHTML = inputs.sub
    ? "Your subtitles supply the captions and dialogue cues. Word timings are estimated within each subtitle."
    : !possible
      ? "No speech recognition. Add timed text yourself, or attach subtitles for automatic captions."
      : config.speech[$("model").value]
        ? "Local speech recognition is ready. Review names and translations before sharing."
        : "<b>First scan downloads free speech tools.</b> Allow " +
          ($("model").value === "small" ? "1.7" : "1.2") +
          " GB for setup. Transcription runs on your PC.";
  const linked = !!videoUrl();
  $("scan").disabled = !source && !linked;
  $("signalTag").textContent = linked ? "YouTube + local" : "Local scan";
  $("seplabel").textContent = linked ? "optional" : "or";
  $("sourceHelp").textContent = linked
    ? source
      ? "Use the original file with matching YouTube timestamps."
      : "The stream will be saved locally. Pair a file below to avoid downloading it."
    : "A link loads the video and available signals automatically.";
  $("unpair").hidden = !source;
  $("netNote").textContent = linked
    ? "YouTube tools install on first use. Available captions are used before downloading a speech model."
    : "";
  if (linked && !inputs.sub && mode !== "signals")
    $("speechNote").textContent =
      "The scan checks YouTube for replay activity, chat replay, chapters and original captions.";
  $("automatic").innerHTML = linked
    ? '<div class="signal">Replay graph and live chat reactions</div><div class="signal">Chapters and original captions</div><div class="signal">Audio and picture changes</div>'
    : '<div class="signal">Speech and audio changes</div><div class="signal">Motion and scene changes</div>';
  if (!source)
    $("filename").textContent = linked ? "Pair a matching recording" : "Use a local recording";
}
const trackTypes = [
  ["chat", "Live chat", "Message spikes, distinct chatters and reactions", "CSV, JSON or JSONL"],
  ["heat", "Replay activity", "Find the parts people watched again", "CSV or JSON"],
  ["sub", "Subtitles", "Use an existing transcript for the whole stream", "SRT or VTT"],
];
function tracks() {
  const lag = $("lag")?.value ?? 3;
  $("tracks").innerHTML = trackTypes
    .map(
      ([k, title, help, types]) => `<div class="track"><div><strong>${title}</strong>
    <small title="${esc(inputs[k] || types)}">${esc(inputs[k] ? nameOf(inputs[k]) : help)}</small></div>
    <button data-track="${k}" title="${types}">${inputs[k] ? "Remove" : "+ Add"}</button></div>
    ${k === "chat" && inputs[k] ? `<label class="lag">Chat delay in seconds<input id="lag" type="number" value="${esc(lag)}" min="-60" max="60"></label>` : ""}`,
    )
    .join("");
  for (let btn of all("[data-track]"))
    btn.onclick = safe(async () => {
      let k = btn.dataset.track;
      inputs[k] = inputs[k] ? "" : (await api("pick", { kind: k })).path;
      tracks();
    });
  speechNotice();
}
async function openFile(path) {
  if (!path) return;
  const fresh = await api("open", { path });
  if (fresh.key !== source?.key) {
    $("lo").value = "";
    $("hi").value = "";
    $("markers").value = "";
    Object.keys(inputs).forEach((k) => (inputs[k] = ""));
  }
  source = fresh;
  $("filename").textContent = source.name;
  $("filename").title = source.path;
  $("srcbadge").textContent = "Source ready";
  $("filemeta").textContent =
    `${clock(source.duration)} · ${source.w} × ${source.h} · ${source.audio ? source.audio_codec.toUpperCase() : "Silent"} · ${(source.size / 1048576).toFixed(1)} MB`;
  $("choose").querySelector("span").textContent = "Change file";
  $("pathrow").hidden = true;
  $("path").value = source.path;
  tracks();
}
$("youtube").oninput = speechNotice;
$("youtube").onkeydown = (e) => {
  if (e.key === "Enter" && !$("scan").disabled) $("scan").click();
};
$("unpair").onclick = () => {
  source = null;
  $("path").value = "";
  $("filename").title = "";
  $("srcbadge").textContent = "YouTube or local";
  $("filemeta").textContent = "MP4, MKV, MOV, WebM or M4V";
  $("choose").querySelector("span").textContent = "Browse files";
  $("lo").value = $("hi").value = $("markers").value = "";
  Object.keys(inputs).forEach((k) => (inputs[k] = ""));
  tracks();
};
$("choose").onclick = safe(async () => openFile((await api("pick", { kind: "source" })).path));
$("paste").onclick = () => {
  $("pathrow").hidden = !$("pathrow").hidden;
  $("path").focus();
};
$("usepath").onclick = safe(() => openFile($("path").value));
$("path").onkeydown = (e) => {
  if (e.key === "Enter") $("usepath").click();
};
$("note").onclick = safe(async () => {
  if (!source) throw Error("Choose a recording first.");
  const { path } = await api("pick", { kind: "note" });
  if (!path) return;
  const r = await api("note", { key: source.key, path });
  $("lo").value = clock(r.start, true);
  $("hi").value = clock(r.end, true);
});
$("model").onchange = speechNotice;
all("[name=mode]").forEach((r) => (r.onchange = speechNotice));
$("scan").onclick = safe(async () => {
  if (!source && !videoUrl()) return;
  const options = {
    key: source?.key,
    youtube: videoUrl(),
    mode: document.querySelector("[name=mode]:checked").value,
    lang: $("lang").value,
    model: $("model").value,
    setup: true,
    lag: $("lag")?.value || 3,
    lo: $("lo").value,
    hi: $("hi").value,
    markers: $("markers").value,
    ...inputs,
  };
  const data = await task("scan", options, "Finding highlights");
  config = await api("start");
  setRecent();
  loadResult(data);
});
function setRecent() {
  $("resume").hidden = $("recent").hidden = !config.last;
  $("recent").textContent = "Resume last scan  ·  " + config.last;
  $("total").textContent = config.exports.length;
  speechNotice();
}
$("brand").onclick = (e) => {
  e.preventDefault();
  show("home");
};
$("new").onclick = () => show("home");
$("recent").onclick = $("resume").onclick = safe(async () => {
  if (!result) loadResult(await api("resume", {}));
  else {
    show("editor");
    drawTimeline();
    redraw(true);
  }
});
function makeCues(a, b) {
  const words = result.words.filter((w) => w[0] < b - 0.01 && w[1] > a + 0.01);
  let groups = [],
    g = [];
  function flush() {
    if (!g.length) return;
    const first = g[0],
      last = g.at(-1);
    const text = g
      .map((w) => w[2])
      .join(" ")
      .replace(/\s+([.?!,:;。？！])/g, "$1");
    groups.push({
      a: round(Math.max(0, first[0] - a)),
      b: round(Math.min(b - a, last[1] - a + 0.16)),
      text,
      times: g.map((w) => round(Math.max(0, w[0] - a))),
      warn: g.some((w) => w[3] != null && w[3] < 0.55),
    });
    g = [];
  }
  for (let w of words) {
    if (
      g.length &&
      (g.length >= 5 ||
        w[0] - g.at(-1)[1] > 0.43 ||
        w[1] - g[0][0] > 3.25 ||
        g.map((z) => z[2]).join(" ").length + w[2].length > 26)
    )
      flush();
    g.push(w);
    if (/[?!,.;。！？]$/.test(w[2])) flush();
  }
  flush();
  // Avoid flashing one isolated final word when it fits on the previous line.
  for (let i = groups.length - 1; i >= 1; i--) {
    const x = groups[i - 1],
      y = groups[i];
    if (
      y.times.length === 1 &&
      x.times.length < 6 &&
      x.text.length + y.text.length < 32 &&
      !/[!?.,。！？]$/.test(x.text) &&
      y.b - x.a <= 3.65 &&
      y.a - x.b < 0.35
    ) {
      x.text += " " + y.text;
      x.b = y.b;
      x.times.push(...y.times);
      x.warn = x.warn || y.warn;
      groups.splice(i, 1);
    }
  }
  for (let i = 1; i < groups.length; i++) groups[i - 1].b = Math.min(groups[i - 1].b, groups[i].a);
  return groups.filter((c) => c.b > c.a);
}
function defaultY(style) {
  if (style === "headline")
    return Math.round(clamp((1280 - result.meta.fh) / 2 - 125, 110, 230) / 2) * 2;
  return Math.round(clamp((1280 + result.meta.fh) / 2 - 118, 760, 852) / 2) * 2;
}
function newEdit(p) {
  let cues = makeCues(p.start, p.end);
  return {
    ...p,
    cues,
    include: true,
    style: cues.length && !p.uncertain ? "words" : "clean",
    y: defaultY("words"),
    colour: colours.Sky,
    reveal: true,
    headline: p.quotes[0] ?? "",
    description: p.quotes[0] ? "“" + p.quotes[0] + "”" : "",
    changed: false,
  };
}
function custom(peak) {
  const a = clamp(peak - 16, result.lo, Math.max(result.lo, result.hi - 28));
  return newEdit({
    start: round(a),
    end: round(Math.min(result.hi, a + 28)),
    peak: round(peak),
    title: "Custom selection",
    signals: ["Your selection"],
    quotes: [],
    score: null,
  });
}
function persistEdits() {
  if (!result) return;
  try {
    sessionStorage.setItem("streamcut-edits", JSON.stringify({ id: result.id, edits, index }));
  } catch {}
}
window.addEventListener("pagehide", persistEdits);
function loadResult(data) {
  result = data;
  edits = data.picks.map(newEdit);
  video.pause();
  $("working").textContent = result.meta.name;
  $("runInfo").textContent = [
    clock(result.hi - result.lo) + (result.media_missing ? " · YouTube signals only" : " scanned"),
    result.transcript === "None"
      ? "No transcript"
      : result.transcript + " · " + result.words.length + " words",
    result.chat ? result.chat + " chat messages" : "",
    result.heat ? result.heat + " replay points" : "",
    result.youtube?.chapters ? result.youtube.chapters + " chapters" : "",
    result.elapsed + "s scan",
    result.cached ? result.cached + " windows reused" : "",
  ]
    .filter(Boolean)
    .join("   ·   ");
  $("warnings").textContent = result.warnings.join(" ");
  let restored = 0;
  try {
    const saved = JSON.parse(sessionStorage.getItem("streamcut-edits"));
    if (saved?.id === data.id && saved.edits?.length) {
      edits = saved.edits;
      restored = clamp(saved.index, 0, edits.length - 1);
    }
  } catch {}
  show("editor");
  if (result.media_missing) edits = [];
  toggleEmpty(!edits.length);
  if (edits.length) choose(restored);
}
function statusLabels(r) {
  if (!r.youtube) return "";
  const x = r.youtube;
  const values = [
    ["Replay graph", x.heat ? x.heat + " samples" : "Unavailable"],
    ["Chat replay", x.chat ? x.chat.toLocaleString() + " messages" : "Unavailable"],
    ["Chapters", x.chapters || "Unavailable"],
    ["YouTube captions", x.caption || "Unavailable"],
  ];
  return values
    .map(([key, v]) => `<div class="signalStat"><span>${key}</span><b>${esc(v)}</b></div>`)
    .join("");
}
function toggleEmpty(empty) {
  $("empty").hidden = !empty;
  document.querySelector(".desk").hidden = empty;
  document.querySelector(".overview").hidden = empty;
  $("render").hidden = empty;
  $("batch").hidden = empty;
  if (!empty) return;
  video.removeAttribute("src");
  video.load();
  $("manualEmpty").hidden = !!result.media_missing;
  $("emptyTitle").textContent = result.media_missing ? "Audience data only" : "No highlights selected";
  const stats = result.selection;
  $("emptyMessage").textContent = result.media_missing
    ? result.youtube.media_error + " No clips were created."
    : stats?.leads
      ? "Checked " +
        stats.leads +
        " possible moments. None had enough supporting evidence and a clean ending."
      : "There were no strong changes to investigate. No clips were created.";
  $("evidenceStatus").innerHTML = statusLabels(result);
  const a = result.audience || [];
  $("leadlist").innerHTML = a.length
    ? "<h3>Where replay activity and chat overlap</h3><small>Open a timestamp to review it on YouTube. These are unverified leads.</small>" +
      a
        .map(
          (l) =>
            `<a target="_blank" rel="noopener noreferrer" href="https://www.youtube.com/watch?v=${encodeURIComponent(result.youtube.id)}&amp;t=${Math.max(0, Math.floor(l.t) - 10)}s"><strong>${clock(l.t)}</strong><span>${esc(l.chapter || "Audience spike")}</span><small>${esc(l.label)}</small></a>`,
        )
        .join("")
    : "";
}
$("backHome").onclick = () => {
  show("home");
  if (result?.youtube && !videoUrl()) {
    $("youtube").value = "https://www.youtube.com/watch?v=" + result.youtube.id;
    speechNotice();
  }
};
$("manualEmpty").onclick = () => {
  if (!result.media_missing) {
    toggleEmpty(false);
    addSelection(result.lo);
  }
};
function active() {
  return edits[index];
}
function matches() {
  $("found").textContent = edits.length;
  const included = edits.filter((c) => c.include).length;
  $("batch").hidden = edits.length < 2;
  $("batch").textContent = "Export batch (" + included + ")";
  $("batch").disabled = !included;
  $("include").checked = active().include;
  $("include").parentNode.hidden = edits.length < 2;
  $("matches").innerHTML = edits
    .map(
      (c, i) => `<button data-idx="${i}" class="result ${index === i ? "active" : ""}">
    <div class="stripe"><span>${pad(i + 1)}</span><span class="times">${clock(c.start)} – ${clock(c.end)}</span><b>${c.score ? c.signals.length + (c.signals.length === 1 ? " signal" : " signals") : "Manual"}</b></div>
    <h3>${esc(c.title)}</h3><small>${esc(c.signals[0])} · ${Math.round(c.end - c.start)}s ${c.exported ? " · Saved" : !c.include ? " · Skipped" : c.review ? " · Check words" : ""}</small></button>`,
    )
    .join("");
  all("[data-idx]").forEach((b) => (b.onclick = () => choose(+b.dataset.idx)));
  const c = active();
  $("warnings").textContent =
    (c.uncertain ? "Speech is unreliable here. Check the text before using Captions. " : "") +
    result.warnings.join(" ");
  $("sourceStatus").innerHTML = result.youtube
    ? "<details><summary>YouTube signals</summary>" + statusLabels(result) + "</details>"
    : "";
  $("explain").innerHTML =
    `<b>${c.score ? "Why this moment" : "Selection"} · ${clock(c.peak)}</b>` +
    (c.chapter ? "<p>" + esc(c.chapter) + "</p>" : "") +
    (c.ending ? "<p>" + esc(c.ending) + "</p>" : "") +
    c.signals.map((s) => `<div class="signal">${esc(s)}</div>`).join("") +
    (c.detail
      ? `<details><summary>Estimated score · ${c.score}/10</summary><p>These are estimates based on timing and activity. Check the actual exchange.</p>${["Opening", "Lead-in", "Reaction", "Clarity", "Frame size"].map((l, i) => `<div class="stripe"><span>${l}</span>${c.detail[i]} / 2</div>`).join("")}</details>`
      : "");
}
function choose(n) {
  video.pause();
  index = n;
  proxyStart = null;
  const c = active();
  $("start").value = clock(c.start, true);
  $("end").value = clock(c.end, true);
  range.max = round(c.end - c.start);
  range.value = 0;
  $("dur").textContent = clock(c.end - c.start);
  $("hook").value = c.headline;
  $("description").value = c.description;
  $("reveal").checked = c.reveal;
  $("y").value = c.y;
  $("sound").hidden = !result.meta.audio;
  $("compat").textContent = "Build compatibility preview";
  $("quotes").innerHTML = c.quotes
    .map((x, i) => `<button data-quote="${i}">${esc(x)}</button>`)
    .join("");
  all("[data-quote]").forEach(
    (b) =>
      (b.onclick = () => {
        $("hook").value = c.headline = c.quotes[+b.dataset.quote];
        touch();
      }),
  );
  matches();
  styleUI();
  cueUI();
  drawTimeline();
  const url = "/stream/" + result.meta.key;
  video.onloadedmetadata = () => seekTo(0);
  video.onerror = () => {
    $("compat").textContent = "Video unsupported here · build preview";
  };
  if (video.getAttribute("src") !== url) {
    video.src = url;
    video.load();
  } else seekTo(0);
  redraw(true);
}
function touch() {
  const c = active();
  c.changed = true;
  c.exported = false;
  paintKey = "";
  redraw(true);
}
function styleUI() {
  const c = active();
  all("[data-style]").forEach((b) => b.classList.toggle("on", c.style === b.dataset.style));
  $("words").hidden = $("captions").hidden = c.style !== "words";
  $("headline").hidden = c.style !== "headline";
  $("vpos").hidden = c.style === "clean";
  $("colours").innerHTML = Object.entries(colours)
    .map(
      ([name, hex]) =>
        `<button aria-label="${name}" style="background:${hex}" class="${c.colour === hex ? "on" : ""}" data-colour="${hex}"></button>`,
    )
    .join("");
  all("[data-colour]").forEach(
    (b) =>
      (b.onclick = () => {
        c.colour = b.dataset.colour;
        styleUI();
        touch();
      }),
  );
}
all("[data-style]").forEach(
  (b) =>
    (b.onclick = () => {
      const c = active();
      c.style = b.dataset.style;
      c.y = defaultY(c.style);
      $("y").value = c.y;
      styleUI();
      touch();
    }),
);
$("hook").oninput = () => {
  active().headline = $("hook").value;
  touch();
};
$("y").oninput = () => {
  active().y = +$("y").value;
  touch();
};
$("description").oninput = () => {
  active().description = $("description").value;
  touch();
};
$("reveal").onchange = () => {
  active().reveal = $("reveal").checked;
  touch();
};
function cueUI() {
  const c = active();
  $("captionTip").textContent = c.cues.length
    ? "Seconds from clip start. Use *stars* for emphasis. Amber marks uncertain words."
    : "No speech here. Add short descriptions of visible actions or rescan with speech enabled.";
  $("cues").innerHTML = c.cues
    .map(
      (z, i) => `<div class="cue ${z.warn ? "warn" : ""}" data-line="${i}">
    <div class="row"><button data-jump aria-label="Seek to caption">▶</button><input aria-label="Line start" value="${z.a}" type="number" step=".01" data-k="a">–<input aria-label="Line end" value="${z.b}" type="number" step=".01" data-k="b"><button data-del aria-label="Delete line">×</button></div>
    <input class="line" data-k="text" maxlength="65" aria-label="Caption" value="${esc(z.text)}"></div>`,
    )
    .join("");
  all("[data-line]").forEach((el) => {
    const i = +el.dataset.line,
      z = c.cues[i];
    el.querySelector("[data-jump]").onclick = () => seekTo(z.a);
    el.querySelector("[data-del]").onclick = () => {
      c.cues.splice(i, 1);
      cueUI();
      touch();
    };
    el.querySelectorAll("input").forEach((inp) => {
      inp.oninput = () => {
        let k = inp.dataset.k;
        z[k] = k === "text" ? inp.value : round(+inp.value);
        z.times = null;
        z.warn = false;
        el.classList.remove("warn");
        touch();
      };
      inp.onfocus = () => {
        video.pause();
        seekTo(z.a);
      };
    });
  });
  lastCue = -1;
}
$("addCue").onclick = safe(() => {
  const c = active(),
    a = round(+range.value);
  const next = c.cues.find((z) => z.a > a);
  const b = round(Math.min(c.end - c.start, a + 2.4, next?.a ?? Infinity));
  if (b <= a || c.cues.some((z) => a >= z.a && a < z.b))
    throw Error("Move the playhead into a gap between lines.");
  const z = { a, b, text: "", times: null };
  c.cues.push(z);
  c.cues.sort((a, b) => a.a - b.a);
  cueUI();
  touch();
  $("cues").children[c.cues.indexOf(z)].querySelector(".line").focus();
});
$("reset").onclick = () => {
  let c = active();
  if (c.cues.length && !confirm("Restore the transcript and replace the edited lines?")) return;
  c.cues = makeCues(c.start, c.end);
  cueUI();
  touch();
};

function relTime() {
  return round(
    clamp(
      (video.currentTime || 0) + (proxyStart ?? 0) - active().start,
      0,
      active().end - active().start,
    ),
  );
}
function seekTo(t) {
  const c = active();
  let v = clamp(t, 0, c.end - c.start);
  range.value = v;
  if (video.readyState >= 1)
    video.currentTime = clamp(c.start + v - (proxyStart ?? 0), 0, video.duration);
  redraw(true, v);
}
function toggle() {
  if (!video.paused) {
    video.pause();
    return;
  }
  if (relTime() >= +range.max - 0.045) seekTo(0);
  if (video.error) {
    $("compat").click();
    return;
  }
  video.play().catch(() => msg("Try a compatibility preview for this recording.", true));
}
$("frame").onclick = $("play").onclick = toggle;
$("sound").onclick = () => {
  video.muted = muted = !muted;
  $("sound").textContent = muted ? "Unmute" : "Mute";
};
$("compat").onclick = safe(async () => {
  const c = active();
  video.pause();
  if (proxyStart !== null) {
    choose(index);
    return;
  }
  let r = await task(
    "preview",
    { start: c.start, end: c.end, key: result.meta.key, scan: result.id },
    "Preparing preview",
  );
  proxyStart = c.start;
  video.src = r.url;
  $("compat").textContent = "Using preview · switch to original";
  video.load();
});
function playback() {
  if (page !== "editor" || video.paused) return;
  if (relTime() >= +range.max - 0.018) {
    video.pause();
    seekTo(0);
    return;
  }
  range.value = relTime();
  redraw(false);
  timer = requestAnimationFrame(playback);
}
video.onplay = () => {
  $("paused").hidden = true;
  $("play").textContent = "Ⅱ";
  cancelAnimationFrame(timer);
  playback();
};
video.onpause = () => {
  $("paused").hidden = false;
  $("play").textContent = "▶";
  cancelAnimationFrame(timer);
};
video.onended = () => seekTo(0);
video.onseeked = () => redraw(true);
video.onloadeddata = () => redraw(true);
range.oninput = () => seekTo(+range.value);
document.addEventListener("keydown", (e) => {
  if (
    page !== "editor" ||
    !edits.length ||
    e.target.matches("input,select,textarea,button") ||
    document.querySelector("dialog[open]")
  )
    return;
  if (e.code === "Space") {
    e.preventDefault();
    toggle();
  }
  if (e.code === "ArrowLeft" || e.code === "ArrowRight") {
    e.preventDefault();
    seekTo(+range.value + (e.code === "ArrowLeft" ? -1 : 1) * (e.shiftKey ? 3 : 0.25));
  }
});
function trim(a, b) {
  const c = active();
  video.pause();
  if (
    !isFinite(a) ||
    !isFinite(b) ||
    a < result.lo ||
    b > result.hi ||
    b - a < 0.9999 ||
    b - a > 90.001
  ) {
    $("start").value = clock(c.start, true);
    $("end").value = clock(c.end, true);
    return msg("Keep 1–90 seconds inside your scan.", true);
  }
  const shift = round(c.start - a),
    len = round(b - a);
  if (c.changed) {
    const auto = makeCues(a, b).filter((z) => z.b <= shift || z.a >= c.end - a);
    c.cues = c.cues
      .map((z) => ({
        ...z,
        a: round(Math.max(0, z.a + shift)),
        b: round(Math.min(len, z.b + shift)),
        times: z.times?.map((v) => round(v + shift)) ?? null,
      }))
      .filter((z) => z.b > z.a);
    c.cues.push(...auto);
    c.cues.sort((l, r) => l.a - r.a);
  } else c.cues = makeCues(a, b);
  c.start = a;
  c.end = b;
  c.exported = false;
  choose(index);
  if (result.transcript.startsWith("Whisper") && !result.coverage.some(([x, y]) => a >= x && b <= y))
    msg("This trim extends beyond the transcript. Use Full transcript to caption the added material.");
}
$("start").onchange = $("end").onchange = () => trim(parse($("start").value), parse($("end").value));
$("setA").onclick = () => trim(round(active().start + +range.value), active().end);
$("setB").onclick = () => trim(active().start, round(active().start + +range.value));
function drawTimeline() {
  const canvas = $("timeline"),
    ctx = canvas.getContext("2d"),
    w = canvas.width,
    h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  const x = (v) => (w * (v - result.lo)) / (result.hi - result.lo);
  result.wave.forEach((points, band) => {
    ctx.fillStyle = band ? "#70b5e6" : "#fc885e";
    points.forEach((amp, i) => {
      let height = Math.max(2, (amp / 100) * (band ? 32 : 49));
      ctx.fillRect(
        (w * i) / points.length,
        band ? 53 : 49 - height,
        Math.max(1, w / points.length - 1.2),
        height,
      );
    });
  });
  edits.forEach((e, i) => {
    ctx.fillStyle = i === index ? "#ffffff2e" : "#ffffff13";
    ctx.strokeStyle = i === index ? "#ffffff" : "#ffffff55";
    ctx.lineWidth = 2;
    let start = x(e.start),
      len = Math.max(4, x(e.end) - start);
    ctx.fillRect(start, 0, len, h);
    ctx.strokeRect(start, 1, len, h - 2);
  });
  $("timeA").textContent = clock(result.lo);
  $("timeB").textContent = clock(result.hi);
}
function addSelection(t) {
  edits.push(custom(t));
  choose(edits.length - 1);
  $("matches").lastElementChild.scrollIntoView({ block: "nearest" });
}
$("manual").onclick = () => addSelection(active().start + +range.value);
$("timeline").onclick = (e) => {
  const t = result.lo + (e.offsetX / e.target.clientWidth) * (result.hi - result.lo);
  const hit = edits.findIndex((x) => t >= x.start && t < x.end);
  if (hit >= 0) {
    choose(hit);
    seekTo(t - active().start);
  } else addSelection(t);
};

// One drawing routine for the review canvas and the timestamped PNG strips.
function cueWords(cue) {
  const list = cue.text.trim().split(/\s+/).filter(Boolean);
  return list.map((w, i) => ({
    word: w.replaceAll("*", "").toUpperCase(),
    marked: /\*.+\*/.test(w),
    at:
      cue.times?.length === list.length
        ? cue.times[i]
        : round(cue.a + ((cue.b - cue.a) * i) / list.length),
  }));
}
function textState(c, t) {
  if (c.style === "clean") return null;
  if (c.style === "headline")
    return c.headline.trim()
      ? {
          headline: true,
          words: c.headline
            .trim()
            .split(/\s+/)
            .map((word) => ({ word })),
          key: "title",
        }
      : null;
  const i = c.cues.findIndex((z) => z.a <= t + 0.0001 && t < z.b - 0.0001);
  if (i < 0 || !c.cues[i].text.trim()) return null;
  const words = cueWords(c.cues[i]);
  const count = c.reveal ? Math.max(1, words.filter((w) => w.at <= t + 0.0001).length) : words.length;
  return { words, count, i, key: i + "_" + count };
}
function layout(ctx, words, headline) {
  let maxWidth = headline ? 590 : 596,
    lines,
    gap;
  const items = words.map((w) => ({ ...w }));
  for (let size = headline ? 42 : 58; size >= 16; size--) {
    ctx.font =
      (headline ? "bold " : "900 ") + size + 'px "Arial Black", Arial, "Segoe UI Emoji", sans-serif';
    gap = ctx.measureText(" ").width;
    lines = [{ width: 0, items: [] }];
    for (let w of items) {
      let row = lines.at(-1);
      w.width = ctx.measureText(w.word).width;
      if (row.width + w.width + (row.items.length ? gap : 0) > maxWidth && row.items.length) {
        row = { width: 0, items: [] };
        lines.push(row);
      }
      if (row.items.length) row.width += gap;
      row.items.push(w);
      row.width += w.width;
    }
    const lh = Math.ceil(size * (headline ? 1.29 : 1.13));
    if (
      (lines.length <= (headline ? 4 : 3) &&
        lines.length * lh < 222 &&
        lines.every((l) => l.width <= maxWidth)) ||
      size === 16
    )
      return { lines, lh, size, gap };
  }
}
function paint(canvas, state, colour, strict = false) {
  const g = canvas.getContext("2d");
  g.clearRect(0, 0, 720, 240);
  if (!state) return;
  g.save();
  const { lines, lh, size, gap } = layout(g, state.words, state.headline);
  let top = (240 - lh * lines.length) / 2;
  if (strict && (top < 3 || lines.some((l) => l.width > 628))) {
    g.restore();
    throw Error("A line is too wide. Shorten the headline or split the caption.");
  }
  g.textAlign = "left";
  g.textBaseline = "alphabetic";
  g.lineJoin = "round";
  if (state.headline) {
    g.fillStyle = "#fff";
    for (let j = 0; j < lines.length; j++) {
      let row = lines[j];
      g.beginPath();
      g.roundRect((720 - row.width) / 2 - 16, top + j * lh - 2, row.width + 32, lh + 4, 13);
      g.fill();
    }
  }
  let n = 0,
    hasMark = state.words.some((w) => w.marked);
  const emphasis = state.words.reduce(
    (best, w, i, a) => (w.word.length >= a[best].word.length ? i : best),
    0,
  );
  for (let j = 0; j < lines.length; j++) {
    let row = lines[j],
      x = (720 - row.width) / 2,
      y = top + lh * (j + 0.5) + size * 0.35;
    for (let w of row.items) {
      if (state.headline) {
        g.fillStyle = "#111217";
        g.fillText(w.word, x, y);
      } else if (n < state.count) {
        g.strokeStyle = "#101014";
        g.lineWidth = Math.max(5, size * 0.14);
        g.shadowColor = "#000b";
        g.shadowBlur = 8;
        g.shadowOffsetY = 6;
        g.strokeText(w.word, x, y);
        g.shadowBlur = 0;
        g.shadowColor = "transparent";
        g.fillStyle = w.marked || (!hasMark && n === emphasis) ? colour : "#fff";
        g.fillText(w.word, x, y);
      }
      x += w.width + gap;
      n++;
    }
  }
  g.restore();
}
function redraw(force = false, t) {
  if (!result || !edits.length || page !== "editor") return;
  t = t ?? relTime();
  const c = active(),
    state = textState(c, t);
  $("pos").textContent = clock(t);
  if (force || performance.now() - lastBg > 80) {
    if (video.readyState >= 2 && video.videoWidth) {
      const f = Math.max(180 / video.videoWidth, 320 / video.videoHeight);
      const w = video.videoWidth * f,
        h = video.videoHeight * f;
      bg.getContext("2d").drawImage(video, (180 - w) / 2, (320 - h) / 2, w, h);
      lastBg = performance.now();
    }
  }
  const key = state?.key ?? "none";
  if (force || paintKey !== key) {
    paintKey = key;
    layer.style.top = (100 * c.y) / 1280 + "%";
    paint(layer, state, c.colour);
    if (lastCue !== state?.i) {
      $("cues").children[lastCue]?.classList.remove("here");
      lastCue = state?.i ?? -1;
      $("cues").children[lastCue]?.classList.add("here");
    }
  }
}
function generateFrames(c) {
  if (c.style === "clean") return [];
  if (c.style === "headline" && !c.headline.trim()) throw Error("Enter a headline or choose Clean.");
  const canvas = document.createElement("canvas");
  canvas.width = 720;
  canvas.height = 240;
  const duration = round(c.end - c.start);
  const times = new Set([0]);
  let any = false;
  if (c.style === "words") {
    let prev = 0;
    for (let cue of c.cues) {
      if (!cue.text.trim()) continue;
      if (cue.a < prev - 0.0001 || cue.b > duration + 0.0001 || cue.b <= cue.a)
        throw Error(
          "Check the line timings in " +
            clock(c.start) +
            ". Lines must be in order and inside the clip.",
        );
      prev = cue.b;
      any = true;
      times.add(cue.a);
      times.add(cue.b);
      if (c.reveal) for (let w of cueWords(cue)) if (w.at > cue.a && w.at < cue.b) times.add(w.at);
    }
    if (!any) throw Error("Add a caption, enable transcription or choose Clean.");
  }
  const frames = [];
  for (const at of [...times].sort((a, b) => a - b)) {
    if (at < 0 || at >= duration) continue;
    paint(canvas, textState(c, at), c.colour, true);
    frames.push({ at: round(at), png: canvas.toDataURL("image/png").split(",")[1] });
  }
  return frames;
}
async function saveClip(c, title) {
  const frames = generateFrames(c);
  const payload = {
    key: result.meta.key,
    scan: result.id,
    start: c.start,
    end: c.end,
    style: c.style,
    headline: c.style === "headline" ? c.headline : "",
    description: c.description,
    y: c.y,
    frames,
    cues:
      c.style === "words"
        ? c.cues.filter((z) => z.text.trim()).map(({ a, b, text }) => ({ a, b, text }))
        : [],
  };
  const row = await task("export", payload, title);
  c.exported = true;
  matches();
  return row;
}
function actions(x) {
  let base = "/out/" + x.name;
  return `<div class="row"><a class="btn" href="${base}?download" download>MP4 ↓</a>${x.srt ? `<a class="btn" href="${base.replace(".mp4", ".srt")}?download" download>SRT ↓</a>` : ""}
    ${x.description ? `<button data-copy="${esc(x.description)}">Copy description</button>` : ""}</div>`;
}
function copyWire() {
  all("[data-copy]").forEach(
    (b) =>
      (b.onclick = safe(async () => {
        await navigator.clipboard.writeText(b.dataset.copy);
        b.textContent = "Copied";
      })),
  );
}
async function refreshExports() {
  config.exports = await api("exports");
  $("total").textContent = config.exports.length;
}
async function library() {
  await refreshExports();
  show("exports");
  $("folderPath").textContent = config.folder;
  $("gallery").innerHTML = config.exports.length
    ? config.exports
        .map(
          (x) => `<article class="panel">
    <video controls playsinline preload="metadata" src="/out/${x.name}"></video><h3>${esc(x.source)}</h3>
    <small>${clock(x.start)} – ${clock(x.end)} · ${(x.size / 1048576).toFixed(1)} MB</small>${actions(x)}</article>`,
        )
        .join("")
    : "<p>Finished clips will appear here.</p>";
  copyWire();
}
$("folder").onclick = safe(async () => {
  let r = await api("folder", {});
  if (r.path) msg(r.path);
});
$("library").onclick = safe(library);
$("render").onclick = safe(async () => {
  video.pause();
  const x = await saveClip(active(), "Exporting clip");
  await refreshExports();
  $("finalTitle").textContent = x.reused ? "Already exported" : "Clip ready";
  $("finalBody").innerHTML =
    `<video controls playsinline src="/out/${x.name}"></video><small>${esc(x.name)} · ${(x.size / 1048576).toFixed(1)} MB</small>${actions(x)}<p>Saved in your Exports folder.</p>`;
  copyWire();
  $("finish").showModal();
});
$("closeFinal").onclick = () => $("finish").close();
$("finish").onclose = () => $("finalBody").replaceChildren();
$("include").onchange = () => {
  active().include = $("include").checked;
  matches();
};
$("batch").onclick = safe(async () => {
  video.pause();
  const queue = edits.filter((c) => c.include);
  const blank = queue.filter((c) => c.style === "clean").length;
  if (
    !confirm(
      `Export ${queue.length} clips in order? ${blank ? blank + " have no overlay text. " : ""}Existing matching exports are reused.`,
    )
  )
    return;
  for (let i = 0; i < queue.length; i++) {
    await saveClip(queue[i], `Exporting ${i + 1} of ${queue.length}`);
    if (stopping) break;
  }
  await library();
});
safe(async () => {
  makeArt();
  config = await api("start");
  tracks();
  setRecent();
  const j = await api("job");
  if (j.state === "working") msg("A job is running. Reopen Highlights once the scan finishes.");
})();
