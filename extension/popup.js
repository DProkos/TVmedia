const TVMEDIA_ENDPOINT = "http://127.0.0.1:8765/play";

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

async function sendToTV(url, button) {
  button.disabled = true;
  statusEl.textContent = msg("sending");
  try {
    const resp = await fetch(TVMEDIA_ENDPOINT, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    });
    const data = await resp.json().catch(() => ({}));
    if (resp.ok) {
      statusEl.textContent = msg("sent");
    } else if (data.error === "busy") {
      statusEl.textContent = msg("busy");
    } else {
      statusEl.textContent = msg("appError");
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

function renderLinks(links) {
  linksDiv.replaceChildren();
  if (links.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.append(msg("emptyLine1"), document.createElement("br"), msg("emptyLine2"));
    linksDiv.appendChild(empty);
    return;
  }
  links.forEach((url) => {
    const item = document.createElement("div");
    item.className = "link-item";

    const label = document.createElement("div");
    label.className = "link-url";
    label.textContent = shortLabel(url);
    label.title = url;

    const row = document.createElement("div");
    row.className = "row";

    const playBtn = document.createElement("button");
    playBtn.textContent = msg("playOnTv");
    playBtn.addEventListener("click", () => sendToTV(url, playBtn));

    const copyBtn = document.createElement("button");
    copyBtn.className = "secondary";
    copyBtn.textContent = msg("copy");
    copyBtn.title = msg("copyTitle");
    copyBtn.addEventListener("click", () => copyToClipboard(url, copyBtn));

    row.append(playBtn, copyBtn);
    item.append(label, row);
    linksDiv.appendChild(item);
  });
}

function playManual() {
  const url = manualInput.value.trim();
  if (!/^https?:\/\//i.test(url)) {
    statusEl.textContent = msg("badUrl");
    return;
  }
  sendToTV(url, manualBtn);
}

manualBtn.addEventListener("click", playManual);
manualInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") playManual();
});

// Τρέχει μέσα στη σελίδα: βρίσκει video links που φόρτωσε ήδη, ακόμα κι αν η
// επέκταση φορτώθηκε/ενημερώθηκε αφού άνοιξε η σελίδα.
function scanPageForVideos() {
  const re = /\.(m3u8|mp4)(\?|$)/i;
  const urls = performance.getEntriesByType("resource").map((e) => e.name).filter((u) => re.test(u));
  document.querySelectorAll("video, video source").forEach((el) => {
    const src = el.currentSrc || el.src;
    if (src && /^https?:/i.test(src) && re.test(src)) urls.push(src);
  });
  return urls;
}

async function loadLinks(tabId) {
  let stored = [];
  try {
    const k = `tab_${tabId}`;
    stored = (await chrome.storage.session.get(k))[k] || [];
  } catch {
    // παλιά έκδοση χωρίς άδεια storage — βλ. checkExtensionVersion
  }
  let scanned = [];
  try {
    const results = await chrome.scripting.executeScript({
      target: { tabId, allFrames: true },
      func: scanPageForVideos,
    });
    scanned = results.flatMap((r) => r.result || []);
  } catch {
    // σελίδες όπως chrome:// δεν επιτρέπουν scripts
  }
  return [...new Set([...stored, ...scanned])];
}

const EXPECTED_VERSION = "1.3.0";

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
chrome.tabs.query({ active: true, currentWindow: true }, async (tabs) => {
  const tabId = tabs[0]?.id;
  renderLinks(tabId === undefined ? [] : await loadLinks(tabId));
});
