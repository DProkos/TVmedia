// Παρακολουθεί τα network requests κάθε καρτέλας (και των iframes της, π.χ.
// embedded players) και κρατάει όσα είναι βίντεο, ώστε το popup να τα δείχνει
// χωρίς χειροκίνητο ψάξιμο στο DevTools.
//
// Το service worker του MV3 τερματίζεται μετά από ~30s αδράνειας και χάνει ό,τι
// είναι στη μνήμη, οπότε τα links γράφονται στο chrome.storage.session (το popup
// τα διαβάζει από εκεί απευθείας).
//
// Κάθε link αποθηκεύεται ως { url, origin }: origin είναι η σελίδα/iframe που το
// ζήτησε. Πολλοί servers δίνουν το βίντεο μόνο με το σωστό Referer, οπότε το
// TVmedia το χρειάζεται για να το περάσει στην TV.

const key = (tabId) => `tab_${tabId}`;

// Σειριακές εγγραφές, ώστε πολλά requests μαζί να μη σβήνουν το ένα το άλλο.
// Ένα σφάλμα σε μία εγγραφή δεν πρέπει να μπλοκάρει τις επόμενες.
let writeChain = Promise.resolve();
function enqueue(task) {
  writeChain = writeChain.then(task).catch((err) => console.error("TVmedia:", err));
}

// Playlists (HLS/DASH) και ολόκληρα αρχεία. Τα κομμάτια .ts/.m4s αγνοούνται.
const VIDEO_URL_RE = /\.(m3u8|mpd|mp4|mkv|webm)(\?|#|$)/i;
const VIDEO_TYPES = [
  "application/vnd.apple.mpegurl",
  "application/x-mpegurl",
  "audio/mpegurl",
  "audio/x-mpegurl",
  "application/dash+xml",
  "video/mp4",
  "video/webm",
  "video/x-matroska",
];

function isVideoUrl(url) {
  return /^https?:/i.test(url) && VIDEO_URL_RE.test(url);
}

async function updateBadge(tabId, count) {
  try {
    await chrome.action.setBadgeText({ tabId, text: count ? String(count) : "" });
    await chrome.action.setBadgeBackgroundColor({ tabId, color: "#4CAF50" });
  } catch {
    // η καρτέλα μπορεί να έκλεισε στο μεταξύ
  }
}

// ---------- Υπότιτλοι ----------
// Αρχεία υποτίτλων που φόρτωσε ο player (συνήθως μόνο η γλώσσα που είναι ενεργή).
// Κρατιούνται χωριστά από τα βίντεο, στο subs_<tabId>, και πάνε μαζί με το βίντεο στην TV.
const subsKey = (tabId) => `subs_${tabId}`;
const SUBTITLE_URL_RE = /\.(vtt|srt|ass|ssa|ttml|dfxp)(\?|#|$)/i;
const SUBTITLE_TYPES = ["text/vtt", "application/x-subrip", "text/srt", "application/ttml+xml", "text/x-ssa"];

function isSubtitleUrl(url) {
  return /^https?:/i.test(url) && SUBTITLE_URL_RE.test(url);
}

function addSubtitle(tabId, url, origin) {
  enqueue(async () => {
    const data = await chrome.storage.session.get(subsKey(tabId));
    const subs = data[subsKey(tabId)] || [];
    if (subs.some((s) => s.url === url) || subs.length >= 30) return;
    subs.push({ url, origin: origin && origin !== "null" ? origin : undefined });
    await chrome.storage.session.set({ [subsKey(tabId)]: subs });
  });
}

function addLink(tabId, url, origin) {
  enqueue(async () => {
    const data = await chrome.storage.session.get(key(tabId));
    const links = (data[key(tabId)] || []).map((l) => (typeof l === "string" ? { url: l } : l));
    if (links.some((l) => l.url === url)) {
      return;
    }
    links.push({ url, origin: origin && origin !== "null" ? origin : undefined });
    await chrome.storage.session.set({ [key(tabId)]: links });
    await updateBadge(tabId, links.length);
  });
}

chrome.webRequest.onBeforeRequest.addListener(
  (details) => {
    if (details.tabId >= 0 && isVideoUrl(details.url)) {
      addLink(details.tabId, details.url, details.initiator);
    } else if (details.tabId >= 0 && isSubtitleUrl(details.url)) {
      addSubtitle(details.tabId, details.url, details.initiator);
    }
  },
  { urls: ["<all_urls>"] }
);

// Πολλοί players κρύβουν το playlist σε URL χωρίς κατάληξη (π.χ. /stream/abc?token=..)
// — τότε το αναγνωρίζουμε από το Content-Type της απάντησης.
chrome.webRequest.onHeadersReceived.addListener(
  (details) => {
    if (details.tabId < 0 || isVideoUrl(details.url) || isSubtitleUrl(details.url) || !/^https?:/i.test(details.url)) {
      return;
    }
    const header = (details.responseHeaders || []).find((h) => h.name.toLowerCase() === "content-type");
    const type = (header?.value || "").split(";")[0].trim().toLowerCase();
    if (VIDEO_TYPES.includes(type)) {
      addLink(details.tabId, details.url, details.initiator);
    } else if (SUBTITLE_TYPES.includes(type)) {
      addSubtitle(details.tabId, details.url, details.initiator);
    }
  },
  { urls: ["<all_urls>"], types: ["xmlhttprequest", "media", "other"] },
  ["responseHeaders"]
);

// Playlists που βρήκε το sniffer.js μέσα στη σελίδα ή σε iframe της. Το origin
// είναι του frame που τα κατέβασε (για το Referer).
chrome.runtime.onMessage.addListener((message, sender) => {
  const kind = message?.type;
  if ((kind !== "tvmedia-playlist" && kind !== "tvmedia-subtitle") || !(sender.tab?.id >= 0)) return;
  const url = String(message.url || "");
  if (!/^https?:\/\//i.test(url)) return;
  if (kind === "tvmedia-subtitle") addSubtitle(sender.tab.id, url, sender.origin);
  else addLink(sender.tab.id, url, sender.origin);
});

// ---------- Μετάδοση καρτέλας στην TV ----------
// Η καταγραφή γίνεται σε offscreen document (το service worker δεν έχει
// getUserMedia). Στο storage.session κρατάμε ποια καρτέλα μεταδίδεται, για το popup.

// Διάγνωση: κάθε βήμα της μετάδοσης γράφεται στις Λεπτομέρειες του TVmedia.
function dbg(text) {
  fetch("http://127.0.0.1:8765/ext-log", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ msg: text }),
  }).catch(() => {});
}

async function ensureOffscreen() {
  const existing = await chrome.runtime.getContexts({ contextTypes: ["OFFSCREEN_DOCUMENT"] });
  dbg("bg: offscreen exists=" + existing.length);
  if (existing.length) return;
  await chrome.offscreen.createDocument({
    url: "offscreen.html",
    reasons: ["USER_MEDIA"],
    justification: "Capture the tab to show it on the TV",
  });
}

async function closeOffscreen() {
  try {
    await chrome.offscreen.closeDocument();
  } catch {
    // δεν υπήρχε
  }
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "mirror-start") {
    (async () => {
      try {
        await ensureOffscreen();
        dbg("bg: sending start to offscreen");
        const result = await chrome.runtime.sendMessage({
          target: "offscreen",
          type: "start",
          streamId: message.streamId,
          title: message.title,
          tv: message.target, // όχι "target": αυτό λέει σε ποια σελίδα πάει το μήνυμα
        });
        dbg("bg: offscreen replied " + JSON.stringify(result));
        if (result?.ok) await chrome.storage.session.set({ mirror: { tabId: message.tabId } });
        else await closeOffscreen();
        sendResponse(result || { ok: false, error: "no reply from the capture page" });
      } catch (err) {
        dbg("bg: error " + (err?.message || err));
        sendResponse({ ok: false, error: String(err?.message || err) });
      }
    })();
    return true;
  }
  if (message?.type === "mirror-stop") {
    chrome.runtime.sendMessage({ target: "offscreen", type: "stop" }).catch(() => {});
    sendResponse({ ok: true });
    return;
  }
  if (message?.type === "mirror-ended") {
    dbg("bg: mirror-ended");
    enqueue(async () => {
      await chrome.storage.session.remove("mirror");
      // λίγος χρόνος για να φύγει το τελευταίο μήνυμα "stop" προς το TVmedia
      await new Promise((resolve) => setTimeout(resolve, 1000));
      // Αν στο μεταξύ ξεκίνησε νέα μετάδοση, η σελίδα καταγραφής μένει ανοιχτή.
      const { mirror } = await chrome.storage.session.get("mirror");
      if (!mirror) await closeOffscreen();
    });
  }
});

// Καθαρίζουμε τη λίστα όταν η καρτέλα πηγαίνει σε νέα σελίδα, ώστε να μη
// μαζεύονται links από προηγούμενα video.
chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status === "loading" && changeInfo.url) {
    enqueue(async () => {
      await chrome.storage.session.remove([key(tabId), subsKey(tabId)]);
      await updateBadge(tabId, 0);
    });
  }
});

chrome.tabs.onRemoved.addListener((tabId) => {
  enqueue(() => chrome.storage.session.remove([key(tabId), subsKey(tabId)]));
});
