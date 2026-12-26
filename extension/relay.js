// Το sniffer.js τρέχει στον "κόσμο" της σελίδας και δεν έχει πρόσβαση στα APIs
// της επέκτασης· περνάει ό,τι βρει από εδώ στο background.
window.addEventListener("message", (event) => {
  if (event.source !== window || !event.data) return;
  const kind = event.data.__tvmedia;
  if (kind !== "playlist" && kind !== "subtitle") return;
  const url = String(event.data.url || "");
  if (!/^https?:\/\//i.test(url)) return;
  try {
    chrome.runtime.sendMessage({ type: "tvmedia-" + kind, url }).catch(() => {});
  } catch {
    // η επέκταση ενημερώθηκε· η σελίδα χρειάζεται refresh
  }
});
