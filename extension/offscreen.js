// Μετάδοση καρτέλας στην TV. Η καρτέλα (εικόνα + ήχος) καταγράφεται ως WebM
// και στέλνεται σε κομμάτια στο TVmedia του υπολογιστή, που τη σερβίρει live
// στον TVmedia Player της τηλεόρασης.

const ENDPOINT = "http://127.0.0.1:8765";
const CHUNK_MS = 500;

// Διάγνωση (offscreen): κάθε βήμα της μετάδοσης γράφεται στις Λεπτομέρειες του TVmedia.
function dbg(text) {
  fetch("http://127.0.0.1:8765/ext-log", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ msg: text }),
  }).catch(() => {});
}

let stream = null;
let recorder = null;
let session = null;
let stopped = true;
let uploads = Promise.resolve();

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.target !== "offscreen") return;
  if (message.type === "start") {
    dbg("offscreen: start received");
    start(message).then(
      (result) => {
        dbg("offscreen: start result " + JSON.stringify(result));
        sendResponse(result);
      },
      (err) => {
        dbg("offscreen: start error " + (err?.name || "") + " " + (err?.message || err));
        sendResponse({ ok: false, error: String(err?.message || err) });
      },
    );
    return true;
  }
  if (message.type === "stop") {
    stop(true);
    sendResponse({ ok: true });
  }
});

function pickMimeType() {
  // VP8/VP9: το WebM του Chrome με H.264 δεν έχει CodecPrivate και ο player
  // της TV (ExoPlayer) δεν το ανοίγει. Οι Android TV αποκωδικοποιούν VP8/VP9 με hardware.
  return [
    "video/webm;codecs=vp8,opus",
    "video/webm;codecs=vp9,opus",
    "video/webm",
  ].find((type) => MediaRecorder.isTypeSupported(type));
}

async function start({ streamId, title, tv }) {
  if (!stopped) stop(true, false);
  dbg("offscreen: getUserMedia");

  stream = await navigator.mediaDevices.getUserMedia({
    audio: { mandatory: { chromeMediaSource: "tab", chromeMediaSourceId: streamId } },
    video: {
      mandatory: {
        chromeMediaSource: "tab",
        chromeMediaSourceId: streamId,
        maxWidth: 1920,
        maxHeight: 1080,
        maxFrameRate: 30,
      },
    },
  });

  dbg("offscreen: got stream, tracks=" + stream.getTracks().map((t) => t.kind).join(","));
  let data = {};
  let resp;
  try {
    resp = await fetch(`${ENDPOINT}/mirror/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(tv ? { title, target: tv } : { title }),
    });
    data = await resp.json().catch(() => ({}));
  } catch {
    releaseStream();
    return { ok: false, error: "appNotFound" };
  }
  if (!resp.ok || !data.session) {
    releaseStream();
    return { ok: false, error: data.error === "busy" ? "busy" : `appError (HTTP ${resp.status} ${data.error || ""})` };
  }

  session = data.session;
  stopped = false;
  uploads = Promise.resolve();
  recorder = new MediaRecorder(stream, {
    mimeType: pickMimeType(),
    videoBitsPerSecond: 6_000_000,
    audioBitsPerSecond: 160_000,
    videoKeyFrameIntervalDuration: 2000, // keyframe κάθε 2″: η TV μπορεί να ξανασυνδεθεί γρήγορα
  });
  recorder.ondataavailable = (event) => {
    if (event.data.size) upload(event.data);
  };
  // Η καρτέλα έκλεισε ή ο Chrome σταμάτησε την καταγραφή.
  stream.getVideoTracks()[0]?.addEventListener("ended", () => stop(true));
  recorder.start(CHUNK_MS);
  return { ok: true };
}

function upload(blob) {
  const current = session;
  uploads = uploads
    .then(async () => {
      if (stopped || current !== session) return;
      const resp = await fetch(`${ENDPOINT}/mirror/chunk?session=${encodeURIComponent(current)}`, {
        method: "POST",
        body: blob,
      });
      // 410: σταμάτησε από τον υπολογιστή (Stop στο TVmedia) ή δεν βρέθηκε TV.
      if (!resp.ok) stop(false);
    })
    .catch(() => stop(false));
}

function releaseStream() {
  stream?.getTracks().forEach((track) => track.stop());
  stream = null;
}

function stop(notifyApp, ended = true) {
  if (stopped) return;
  dbg(`offscreen: stop notifyApp=${notifyApp} ended=${ended}`);
  stopped = true;
  try {
    if (recorder && recorder.state !== "inactive") recorder.stop();
  } catch {
    // ήδη σταματημένο
  }
  recorder = null;
  releaseStream();
  if (notifyApp && session) {
    fetch(`${ENDPOINT}/mirror/stop?session=${encodeURIComponent(session)}`, { method: "POST" }).catch(() => {});
  }
  session = null;
  if (ended) chrome.runtime.sendMessage({ type: "mirror-ended" }).catch(() => {});
}

dbg("offscreen: loaded");
