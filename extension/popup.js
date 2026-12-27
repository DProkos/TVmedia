const TVMEDIA_ENDPOINT = "http://127.0.0.1:8765/play";
const TVS_ENDPOINT = "http://127.0.0.1:8765/tvs";

const linksDiv = document.getElementById("links");
const statusEl = document.getElementById("status");
const manualInput = document.getElementById("manual-url");
const manualBtn = document.getElementById("manual-play");

// Αν ο Chrome τρέχει ακόμα παλιά έκδοση (χωρίς _locales), το getMessage δίνει "",
// οπότε η προειδοποίηση ενημέρωσης χρειάζεται δικό της κείμενο.
const FALLBACK = {
  outdated: "Click ↻ on TVmedia in the extensions page. / Πάτα ↻ στο TVmedia στη σελίδα επεκτάσεων.",
  openExtensions: "Extensions / Επεκτάσεις",
};
const msg = (key) => chrome.i18n.getMessage(key) || FALLBACK[key] || key;

document.documentElement.lang = chrome.i18n.getUILanguage().startsWith("el") ? "el" : "en";
manualInput.placeholder = msg("placeholder");
manualBtn.textContent = msg("play");

function shortLabel(url) {
  try {
    const parsed = new URL(url);
    const name = parsed.pathname.split("/").filter(Boolean).pop() || parsed.hostname;
    return name.length > 60 ? name.slice(0, 57) + "..." : name;
  } catch {
    return url.slice(0, 60);
  }
}

// link: { url, origin? } — το origin είναι η σελίδα/iframe που φόρτωσε το βίντεο.
// Το TVmedia το χρησιμοποιεί ως Referer όταν ο server δεν δίνει το βίντεο χωρίς αυτό.
async function sendToTV(link, button) {
  button.disabled = true;
  statusEl.textContent = msg("sending");
  const body = { url: link.url };
  if (pageTitle) body.title = pageTitle;
  if (selectedTV()) body.target = selectedTV();
  if (currentSubs.length) body.subtitles = currentSubs.map(({ url, lang, label }) => ({ url, lang, label }));
  if (link.origin) {
    body.referer = link.origin + "/";
    body.origin = link.origin;
    body.userAgent = navigator.userAgent;
  }
  try {
    const resp = await fetch(TVMEDIA_ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await resp.json().catch(() => ({}));
    if (resp.ok) {
      statusEl.textContent = msg("sent");
    } else if (data.error === "busy") {
      statusEl.textContent = msg("busy");
    } else {
      statusEl.textContent = `${msg("appError")} (HTTP ${resp.status}${data.error ? " " + data.error : ""})`;
    }
  } catch {
    statusEl.textContent = msg("appNotFound");
  } finally {
    button.disabled = false;
  }
}

// «🎬 Video club»: το link μπαίνει στο video club του TVmedia (με αφίσα και στοιχεία από
// το TMDB) και η TV το παίζει από εκεί και με τον υπολογιστή κλειστό.
async function addToClub(link, button) {
  button.disabled = true;
  statusEl.textContent = msg("clubAdding");
  const body = { url: link.url, title: pageTitle, page: pageUrl };
  if (currentSubs.length) body.subtitles = currentSubs.map(({ url, lang, label }) => ({ url, lang, label }));
  if (link.origin) {
    body.referer = link.origin + "/";
    body.origin = link.origin;
    body.userAgent = navigator.userAgent;
  }
  try {
    const resp = await fetch(TVMEDIA_ENDPOINT.replace("/play", "/library/add"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await resp.json().catch(() => ({}));
    if (resp.ok && data.ok) {
      let text = msg("club_" + data.result).replace("{title}", data.title || "");
      if (!data.has_key) text += " " + msg("clubNoKey");
      else if (!data.matched) text += " " + msg("clubNotMatched");
      statusEl.textContent = text;
      if (data.result !== "exists") button.textContent = "✓";
    } else if (resp.status === 404) {
      statusEl.textContent = msg("clubOldApp");
    } else {
      statusEl.textContent = `${msg("appError")} (HTTP ${resp.status}${data.error ? " " + data.error : ""})`;
    }
  } catch {
    statusEl.textContent = msg("appNotFound");
  } finally {
    button.disabled = false;
  }
}

async function copyToClipboard(url, button) {
  try {
    await navigator.clipboard.writeText(url);
    const old = button.textContent;
    button.textContent = "✓";
    setTimeout(() => (button.textContent = old), 1200);
  } catch {
    statusEl.textContent = msg("copyFailed");
  }
}

function hostOf(url) {
  try {
    return new URL(url).hostname;
  } catch {
    return "";
  }
}

// Players σε iframe (π.χ. embed από άλλο site): αν δεν έχουν ξεκινήσει ακόμα,
// δεν έχουν φορτώσει βίντεο. Δείχνουμε οδηγία και κουμπί να ανοίξει ο player
// σε δική του καρτέλα.
function renderPlayers(players) {
  if (players.length === 0) return;
  const title = document.createElement("div");
  title.className = "section-title";
  title.textContent = msg("playersTitle");
  linksDiv.appendChild(title);

  players.forEach((src) => {
    const item = document.createElement("div");
    item.className = "link-item";

    const label = document.createElement("div");
    label.className = "link-url";
    label.textContent = hostOf(src) + " — " + shortLabel(src);
    label.title = src;

    const row = document.createElement("div");
    row.className = "row";

    const openBtn = document.createElement("button");
    openBtn.className = "secondary grow";
    openBtn.textContent = msg("openPlayer");
    openBtn.title = msg("openPlayerTitle");
    openBtn.addEventListener("click", () => chrome.tabs.create({ url: src }));

    const copyBtn = document.createElement("button");
    copyBtn.className = "secondary";
    copyBtn.textContent = msg("copy");
    copyBtn.addEventListener("click", () => copyToClipboard(src, copyBtn));

    row.append(openBtn, copyBtn);
    item.append(label, row);
    linksDiv.appendChild(item);
  });
}

// Μετάδοση καρτέλας: όταν δεν βρίσκεται link ή το link δεν παίζει, η επέκταση
// καταγράφει την καρτέλα (εικόνα + ήχο) και τη στέλνει live στον TVmedia Player.
let mirroring = false;

function castHint(hasVideos) {
  const box = document.createElement("div");
  box.className = "cast";
  box.id = "cast-hint";
  const title = document.createElement("div");
  title.className = "cast-title";
  title.textContent = msg(hasVideos ? "castTitleVideos" : "castTitle");
  const text = document.createElement("div");
  text.textContent = msg("castBody");
  const button = document.createElement("button");
  button.className = "mirror";
  const label = () => (button.textContent = msg(mirroring ? "mirrorStop" : "mirrorStart"));
  label();
  button.addEventListener("click", async () => {
    if (mirroring) await stopMirror();
    else await startMirror(button);
    label();
  });
  const note = document.createElement("div");
  note.className = "cast-note";
  note.textContent = msg("castNote");
  box.append(title, text, button, note);
  return box;
}

async function startMirror(button) {
  if (currentTabId === undefined) return;
  button.disabled = true;
  statusEl.textContent = msg("mirrorStarting");
  try {
    const streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: currentTabId });
    const result = await chrome.runtime.sendMessage({
      type: "mirror-start",
      streamId,
      tabId: currentTabId,
      title: pageTitle,
      target: selectedTV(),
    });
    if (result?.ok) {
      mirroring = true;
      statusEl.textContent = msg("mirrorStarted");
    } else if (result?.error === "appNotFound" || result?.error === "busy") {
      statusEl.textContent = msg(result.error);
    } else if (result?.error?.startsWith("appError")) {
      statusEl.textContent = msg("mirrorFailed") + " " + result.error.slice("appError".length).trim();
    } else {
      statusEl.textContent = msg("mirrorFailed") + (result?.error ? ` (${result.error})` : "");
    }
  } catch (err) {
    statusEl.textContent = msg("mirrorFailed") + ` (${err?.message || err})`;
  } finally {
    button.disabled = false;
  }
}

async function stopMirror() {
  await chrome.runtime.sendMessage({ type: "mirror-stop" }).catch(() => {});
  mirroring = false;
  statusEl.textContent = msg("mirrorStopped");
}

// ---------- Υπότιτλοι ----------
// Ό,τι βρέθηκε στην καρτέλα πηγαίνει μαζί με το βίντεο στην TV (ο player διαλέγει
// μόνος του τη γλώσσα της TV). Το «Αποθήκευση» τους κατεβάζει ως .srt, για να τους
// βάλεις δίπλα σε βίντεο που κατέβασες (ίδιο όνομα αρχείου).
let currentSubs = [];

// Τα .vtt των players δεν είναι πάντα υπότιτλοι: προεπισκοπήσεις (thumbnails) και κεφάλαια.
const NOT_SUBTITLE_RE = /thumb|sprite|preview|storyboard|chapter|tooltip/i;

const LANGUAGES = [
  ["el", "Ελληνικά", /(^|[^a-z])(el|gr|gre|ell|greek|ellinika)([^a-z]|$)|ελλην/i],
  ["en", "English", /(^|[^a-z])(en|eng|english)([^a-z]|$)/i],
  ["es", "Español", /(^|[^a-z])(es|spa|spanish|espanol)([^a-z]|$)/i],
  ["fr", "Français", /(^|[^a-z])(fr|fre|fra|french)([^a-z]|$)/i],
  ["de", "Deutsch", /(^|[^a-z])(de|ger|deu|german)([^a-z]|$)/i],
  ["it", "Italiano", /(^|[^a-z])(it|ita|italian)([^a-z]|$)/i],
  ["tr", "Türkçe", /(^|[^a-z])(tr|tur|turkish)([^a-z]|$)/i],
];

function describeSubtitle(sub) {
  let file = "";
  try {
    file = decodeURIComponent(new URL(sub.url).pathname.split("/").pop() || "");
  } catch {
    // άκυρο URL
  }
  const text = `${sub.lang || ""} ${sub.label || ""} ${file}`;
  const known = LANGUAGES.find(([code, , re]) => sub.lang === code || re.test(text));
  return {
    ...sub,
    lang: known ? known[0] : sub.lang || undefined,
    label: sub.label || (known ? known[1] : file.replace(/\.[a-z0-9]+$/i, "") || hostOf(sub.url)),
  };
}

function vttToSrt(text) {
  const blocks = text.replace(/\r/g, "").replace(/^\uFEFF/, "").split(/\n{2,}/);
  const out = [];
  for (const block of blocks) {
    const lines = block.split("\n");
    const at = lines.findIndex((l) => l.includes("-->"));
    if (at < 0) continue; // WEBVTT, NOTE, STYLE
    const time = lines[at]
      .replace(/^\s*((?:\d+:)?\d{2}:\d{2})\.(\d{3})/, "$1,$2")
      .replace(/-->\s*((?:\d+:)?\d{2}:\d{2})\.(\d{3}).*$/, "--> $1,$2")
      .replace(/(^|\s)(\d{2}:\d{2},\d{3})/g, "$100:$2");
    const body = lines.slice(at + 1).join("\n").replace(/<(?!\/?[biu]>)[^>]+>/g, "").trim();
    if (body) out.push(`${out.length + 1}\n${time}\n${body}`);
  }
  return out.join("\n\n") + "\n";
}

function safeFileName(text) {
  return (text || "subtitles").replace(/[\\/:*?"<>|]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 120) || "subtitles";
}

// Το κείμενο των υποτίτλων (η επέκταση έχει πρόσβαση σε κάθε site, και με τα cookies του).
async function fetchSubtitle(sub) {
  const resp = await fetch(sub.url, { credentials: "include" });
  if (!resp.ok) throw new Error("HTTP " + resp.status);
  const text = await resp.text();
  const isVtt = text.replace(/^\uFEFF/, "").trimStart().startsWith("WEBVTT");
  const ext = isVtt ? "vtt" : (sub.url.match(/\.(srt|ass|ssa)(\?|#|$)/i)?.[1] || "srt").toLowerCase();
  return { text, ext, isVtt };
}

// «Στην TV»: οι υπότιτλοι μπαίνουν στο βίντεο που παίζει ήδη (και αν παίζει από αρχείο του υπολογιστή).
async function sendSubtitleToTV(sub, button) {
  button.disabled = true;
  statusEl.textContent = msg("sending");
  try {
    let fetched;
    try {
      fetched = await fetchSubtitle(sub);
    } catch {
      statusEl.textContent = msg("subsFetchFailed");
      return;
    }
    const body = {
      text: fetched.text,
      name: safeFileName(pageTitle) + (sub.lang ? "." + sub.lang : "") + "." + fetched.ext,
      lang: sub.lang,
      label: sub.label,
      target: selectedTV(),
    };
    const resp = await fetch(TVMEDIA_ENDPOINT.replace("/play", "/subtitle"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await resp.json().catch(() => ({}));
    if (resp.ok && data.ok) statusEl.textContent = msg("subsSent").replace("{tv}", data.tv || "TV");
    else if (data.error === "not_playing") statusEl.textContent = msg("subsNotPlaying");
    else if (data.error === "old_player") statusEl.textContent = msg("subsOldPlayer");
    else statusEl.textContent = `${msg("appError")} (HTTP ${resp.status}${data.error ? " " + data.error : ""})`;
  } catch {
    statusEl.textContent = msg("appNotFound");
  } finally {
    button.disabled = false;
  }
}

async function saveSubtitle(sub, button) {
  button.disabled = true;
  const base = safeFileName(pageTitle) + (sub.lang ? "." + sub.lang : "");
  try {
    let { text, ext, isVtt } = await fetchSubtitle(sub);
    if (isVtt) {
      text = vttToSrt(text);
      ext = "srt";
    }
    const data = "data:text/plain;charset=utf-8," + encodeURIComponent("\uFEFF" + text);
    await chrome.downloads.download({ url: data, filename: `${base}.${ext}`, saveAs: true });
    statusEl.textContent = msg("subsSaved");
  } catch {
    // Ο server δεν δέχτηκε την επέκταση: το κατεβάζει ο Chrome όπως είναι.
    try {
      await chrome.downloads.download({ url: sub.url, saveAs: true });
      statusEl.textContent = msg("subsSaved");
    } catch {
      statusEl.textContent = msg("subsSaveFailed");
    }
  } finally {
    button.disabled = false;
  }
}

function renderSubtitles() {
  if (!currentSubs.length) return;
  const title = document.createElement("div");
  title.className = "section-title";
  title.textContent = msg("subsTitle") + ` (${currentSubs.length})`;
  const hint = document.createElement("div");
  hint.className = "subs-hint";
  hint.textContent = msg("subsHint");
  linksDiv.append(title, hint);
  currentSubs.forEach((sub) => {
    const item = document.createElement("div");
    item.className = "link-item sub-item";
    const label = document.createElement("div");
    label.className = "link-url";
    label.textContent = sub.label;
    label.title = sub.url;
    const saveBtn = document.createElement("button");
    saveBtn.className = "secondary";
    saveBtn.textContent = msg("subsSave");
    saveBtn.title = msg("subsSaveTitle");
    saveBtn.addEventListener("click", () => saveSubtitle(sub, saveBtn));
    const tvBtn = document.createElement("button");
    tvBtn.className = "to-tv";
    tvBtn.textContent = msg("subsToTv");
    tvBtn.title = msg("subsToTvTitle");
    tvBtn.addEventListener("click", () => sendSubtitleToTV(sub, tvBtn));
    item.append(label, tvBtn, saveBtn);
    linksDiv.appendChild(item);
  });
}

function renderLinks({ videos, players, subtitles = [] }) {
  currentSubs = subtitles;
  linksDiv.replaceChildren();
  if (videos.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.append(
      msg("emptyLine1"),
      document.createElement("br"),
      msg(players.length ? "emptyPlayerHint" : "emptyLine2")
    );
    linksDiv.appendChild(empty);
    if (players.length && currentTabId !== undefined) {
      const findBtn = document.createElement("button");
      findBtn.className = "big";
      findBtn.textContent = msg("findAndPlay");
      findBtn.addEventListener("click", () => findAndSend(currentTabId, findBtn));
      linksDiv.appendChild(findBtn);
    }
    renderPlayers(players);
    renderSubtitles();
    linksDiv.appendChild(castHint(false));
    return;
  }
  videos.forEach((link) => {
    const url = link.url;
    const item = document.createElement("div");
    item.className = "link-item";

    const label = document.createElement("div");
    label.className = "link-url";
    label.textContent = shortLabel(url);
    label.title = url;
    const host = hostOf(url);
    if (host) {
      const hostEl = document.createElement("div");
      hostEl.className = "link-host";
      hostEl.textContent = host;
      label.prepend(hostEl);
    }

    const row = document.createElement("div");
    row.className = "row";

    const playBtn = document.createElement("button");
    playBtn.textContent = msg("playOnTv");
    playBtn.addEventListener("click", () => sendToTV(link, playBtn));

    const clubBtn = document.createElement("button");
    clubBtn.className = "club";
    clubBtn.textContent = msg("toClub");
    clubBtn.title = msg("toClubTitle");
    clubBtn.addEventListener("click", () => addToClub(link, clubBtn));

    const copyBtn = document.createElement("button");
    copyBtn.className = "secondary";
    copyBtn.textContent = "📋";
    copyBtn.title = msg("copyTitle");
    copyBtn.addEventListener("click", () => copyToClipboard(url, copyBtn));

    row.append(playBtn, clubBtn, copyBtn);
    item.append(label, row);
    linksDiv.appendChild(item);
  });
  renderSubtitles();
  linksDiv.appendChild(castHint(true));
}

function playManual() {
  const url = manualInput.value.trim();
  if (!/^https?:\/\//i.test(url)) {
    statusEl.textContent = msg("badUrl");
    return;
  }
  sendToTV({ url }, manualBtn);
}

manualBtn.addEventListener("click", playManual);
manualInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") playManual();
});

// Τρέχει μέσα σε κάθε frame της σελίδας (και στα iframes των players): βρίσκει
// video links που φόρτωσε ήδη, ακόμα κι αν η επέκταση φορτώθηκε/ενημερώθηκε
// αφού άνοιξε η σελίδα, καθώς και τα iframes που μοιάζουν με players.
function scanPageForVideos() {
  const re = /\.(m3u8|mpd|mp4|mkv|webm)(\?|#|$)/i;
  const origin = location.origin;
  const videos = performance
    .getEntriesByType("resource")
    .map((e) => e.name)
    .filter((u) => /^https?:/i.test(u) && re.test(u));
  document.querySelectorAll("video, video source").forEach((el) => {
    const src = el.currentSrc || el.src;
    if (src && /^https?:/i.test(src) && re.test(src)) videos.push(src);
  });
  // Υπότιτλοι: <track> του βίντεο και links σε ρυθμίσεις players (π.χ. "[Greek]https://…/el.vtt"),
  // που βρίσκουν και τις γλώσσες που δεν έχουν φορτωθεί ακόμα.
  const subtitles = [];
  document.querySelectorAll("track[src]").forEach((track) => {
    if (track.kind && !/^(subtitles|captions)$/i.test(track.kind)) return;
    if (/^https?:/i.test(track.src)) {
      subtitles.push({ url: track.src, lang: track.srclang || undefined, label: track.label || undefined, origin });
    }
  });
  let scripts = "";
  for (const el of document.querySelectorAll("script:not([src])")) {
    scripts += el.textContent + "\n";
    if (scripts.length > 2_000_000) break;
  }
  scripts = scripts.replace(/\\\//g, "/");
  const subRe = /(?:\[([^\]\[]{1,40})\]\s*)?(https?:\/\/[^"'\s<>,\]\[]+?\.(?:vtt|srt)(?:\?[^"'\s<>,\]\[]*)?)/gi;
  for (const m of scripts.matchAll(subRe)) {
    subtitles.push({ url: m[2], label: m[1] ? m[1].trim() : undefined, origin });
  }
  const players = [];
  document.querySelectorAll("iframe").forEach((frame) => {
    const src = frame.src;
    if (!/^https?:/i.test(src)) return;
    const box = frame.getBoundingClientRect();
    // μικρά/κρυφά iframes είναι συνήθως διαφημίσεις ή tracking
    if (box.width < 200 || box.height < 120) return;
    players.push(src);
  });
  return { videos: videos.map((url) => ({ url, origin })), players, subtitles };
}

async function loadLinks(tabId) {
  let stored = [];
  try {
    const k = `tab_${tabId}`;
    stored = ((await chrome.storage.session.get(k))[k] || []).map((l) =>
      typeof l === "string" ? { url: l } : l
    );
  } catch {
    // παλιά έκδοση χωρίς άδεια storage — βλ. checkExtensionVersion
  }
  let results = [];
  try {
    results = await chrome.scripting.executeScript({
      target: { tabId, allFrames: true },
      func: scanPageForVideos,
    });
  } catch {
    // σελίδες όπως chrome:// δεν επιτρέπουν scripts
  }

  const videos = new Map();
  for (const link of stored) videos.set(link.url, link);
  for (const r of results) {
    for (const link of r.result?.videos || []) {
      if (!videos.has(link.url)) videos.set(link.url, link);
    }
  }
  const players = [...new Set(results.flatMap((r) => r.result?.players || []))];

  const subs = new Map();
  try {
    const k = `subs_${tabId}`;
    for (const sub of (await chrome.storage.session.get(k))[k] || []) subs.set(sub.url, sub);
  } catch {
    // παλιά έκδοση
  }
  for (const r of results) {
    for (const sub of r.result?.subtitles || []) {
      // Από <track>/ρυθμίσεις έχουμε και γλώσσα/όνομα: συμπληρώνουν ό,τι βρήκε το δίκτυο.
      subs.set(sub.url, { ...subs.get(sub.url), ...Object.fromEntries(Object.entries(sub).filter(([, v]) => v)) });
    }
  }
  const subtitles = [...subs.values()]
    .filter((sub) => !NOT_SUBTITLE_RE.test(sub.url) && !NOT_SUBTITLE_RE.test(sub.label || ""))
    .map(describeSubtitle)
    .slice(0, 20);
  return { videos: [...videos.values()], players, subtitles };
}

// ---------- Αυτόματο: ξεκίνα τον player, βρες το link, στείλ' το στην TV ----------

// Τρέχει μέσα σε κάθε frame: ξεκινά (σε σίγαση) τα βίντεο ή πατάει το κουμπί Play
// του player, ώστε να φορτωθεί το playlist και να το δει η επέκταση.
function startPlayback() {
  let acted = false;
  document.querySelectorAll("video").forEach((video) => {
    video.muted = true;
    const p = video.play();
    if (p) p.catch(() => {});
    acted = true;
  });
  const selectors = [
    "#pl_but", ".jw-icon-display", ".jw-display-icon-container", ".vjs-big-play-button",
    ".plyr__control--overlaid", ".play-button", ".playButton", ".play-btn", "#play", "#player-button",
    "button[aria-label*='play' i]", "[class*='play-icon']", "[class*='bigplay' i]",
  ];
  for (const selector of selectors) {
    const el = document.querySelector(selector);
    if (el && el.getClientRects().length) {
      el.click();
      return true;
    }
  }
  // Players χωρίς γνωστό κουμπί: κλικ στο κέντρο (εκεί είναι το Play). Στη βασική
  // σελίδα μόνο αν είναι σκέτος player (π.χ. ανοιγμένος σε δική του καρτέλα), και
  // ποτέ πάνω σε link (συνήθως διαφήμιση).
  const barePlayerPage = document.querySelectorAll("a[href]").length < 5;
  if (!acted && (window !== window.top || barePlayerPage)) {
    const el = document.elementFromPoint(innerWidth / 2, innerHeight / 2);
    if (el && !el.closest("a")) {
      el.click();
      acted = true;
    }
  }
  return acted;
}

function pausePlayback() {
  document.querySelectorAll("video").forEach((video) => video.pause());
}

// Προτιμάμε το master playlist (όλες οι ποιότητες) και τα m3u8 έναντι των mp4,
// που συχνά είναι διαφημίσεις πριν από το βίντεο.
function pickBest(videos) {
  const score = (url) => {
    if (/\.m3u8/i.test(url) && /master|playlist|index\.m3u8/i.test(url)) return 3;
    if (/\.(m3u8|mpd)/i.test(url)) return 2;
    return 1;
  };
  return videos.reduce((best, link) => (score(link.url) > score(best.url) ? link : best), videos[0]);
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function runInFrames(tabId, func) {
  try {
    await chrome.scripting.executeScript({ target: { tabId, allFrames: true }, func });
  } catch {
    // κάποια frames (π.χ. about:blank διαφημίσεων) δεν δέχονται scripts
  }
}

async function findAndSend(tabId, button) {
  button.disabled = true;
  statusEl.textContent = msg("searching");
  await runInFrames(tabId, startPlayback);
  for (let second = 1; second <= 20; second++) {
    await sleep(1000);
    const found = await loadLinks(tabId);
    if (found.videos.length) {
      // Μικρή αναμονή: το master playlist φορτώνει πρώτο, οι διαφημίσεις μετά.
      await sleep(1000);
      const { videos, players } = await loadLinks(tabId);
      renderLinks({ videos, players });
      await sendToTV(pickBest(videos), button);
      await runInFrames(tabId, pausePlayback);
      return;
    }
    // Κάποιοι players θέλουν δεύτερο κλικ (το πρώτο κλείνει μια διαφήμιση/overlay).
    if (second === 4 || second === 9) await runInFrames(tabId, startPlayback);
  }
  statusEl.textContent = msg("notFound");
  button.disabled = false;
  const hint = document.getElementById("cast-hint");
  if (hint) {
    hint.classList.add("highlight");
    hint.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
}

const EXPECTED_VERSION = "1.10.0";

function checkExtensionVersion() {
  if (chrome.runtime.getManifest().version === EXPECTED_VERSION) return;
  const warn = document.createElement("div");
  warn.className = "warn";
  warn.append(msg("outdated"));
  const btn = document.createElement("button");
  btn.textContent = msg("openExtensions");
  btn.addEventListener("click", () => chrome.tabs.create({ url: "chrome://extensions/?id=" + chrome.runtime.id }));
  warn.appendChild(btn);
  document.body.insertBefore(warn, linksDiv);
}

checkExtensionVersion();

// ---------- Επιλογή τηλεόρασης ----------
// Η λίστα έρχεται από το TVmedia του υπολογιστή. Η επιλογή μένει για την επόμενη φορά.
const tvSelect = document.getElementById("tv-select");
const tvRefresh = document.getElementById("tv-refresh");
document.getElementById("tv-label").textContent = msg("tvLabel");
tvRefresh.title = msg("tvRefresh");

// "" = δεν βρέθηκε TV: αποφασίζει το TVmedia (προεπιλεγμένη TV ή ερώτηση)
const selectedTV = () => (tvSelect.disabled ? "" : tvSelect.value);

async function loadTVs(refresh = false, retry = true) {
  tvSelect.disabled = true;
  tvRefresh.disabled = true;
  tvSelect.replaceChildren(new Option(msg(refresh ? "tvSearching" : "tvLoading"), ""));
  let data;
  try {
    const resp = await fetch(TVS_ENDPOINT + (refresh ? "?refresh=1" : ""));
    data = await resp.json();
  } catch {
    // Το TVmedia ίσως ξεκινάει τώρα: μία ακόμα προσπάθεια σε 2″.
    if (retry) {
      setTimeout(() => loadTVs(refresh, false), 2000);
      return;
    }
    tvSelect.replaceChildren(new Option(msg("tvAppMissing"), ""));
    tvRefresh.disabled = false;
    return;
  }
  const { tvTarget } = await chrome.storage.local.get("tvTarget");
  tvSelect.replaceChildren();
  for (const tv of data.tvs || []) {
    tvSelect.append(new Option(tv.name && tv.name !== tv.ip ? `${tv.name} (${tv.ip})` : tv.ip, tv.address));
  }
  const values = [...tvSelect.options].map((o) => o.value);
  tvRefresh.disabled = false;
  if (values.length === 0) {
    // Καμία γνωστή TV: ψάχνουμε αυτόματα μία φορά στο δίκτυο.
    if (retry && !refresh) return loadTVs(true, false);
    tvSelect.replaceChildren(new Option(msg("tvNone"), ""));
    return;
  }
  tvSelect.value = values.includes(tvTarget) ? tvTarget : values.includes(data.default) ? data.default : values[0];
  tvSelect.disabled = false;
}

tvSelect.addEventListener("change", () => chrome.storage.local.set({ tvTarget: tvSelect.value }));
tvRefresh.addEventListener("click", () => loadTVs(true));
loadTVs();
// Ο τίτλος της σελίδας γίνεται τίτλος του βίντεο στον TVmedia Player (και στο ιστορικό του).
let pageTitle = "";
let pageUrl = "";
let currentTabId;

chrome.tabs.query({ active: true, currentWindow: true }, async (tabs) => {
  const tabId = tabs[0]?.id;
  currentTabId = tabId;
  pageTitle = (tabs[0]?.title || "").trim().slice(0, 200);
  pageUrl = tabs[0]?.url || "";
  try {
    const { mirror } = await chrome.storage.session.get("mirror");
    mirroring = mirror?.tabId === tabId;
  } catch {
    // παλιά έκδοση χωρίς storage
  }
  renderLinks(tabId === undefined ? { videos: [], players: [], subtitles: [] } : await loadLinks(tabId));
});
