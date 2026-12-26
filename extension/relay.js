// Το sniffer.js τρέχει στον "κόσμο" της σελίδας και δεν έχει πρόσβαση στα APIs
// της επέκτασης· περνάει ό,τι βρει από εδώ στο background.
window.addEventListener("message", (event) => {
  if (event.source !== window || !event.data || event.data.__tvmedia !== "playlist") return;
  const url = String(event.data.url || "");
  if (!/^https?:\/\//i.test(url)) return;
  try {
    chrome.runtime.sendMessage({ type: "tvmedia-playlist", url }).catch(() => {});
  } catch {
    // η επέκταση ενημερώθηκε· η σελίδα χρειάζεται refresh
  }
});
