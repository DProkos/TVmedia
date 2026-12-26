// Τρέχει μέσα στη σελίδα (και σε κάθε iframe) πριν από τα scripts της. Players
// όπως το hls.js κατεβάζουν το HLS playlist με XHR/fetch, συχνά από URL χωρίς
// κατάληξη .m3u8 και με άσχετο Content-Type, οπότε το webRequest δεν το
// αναγνωρίζει. Εδώ κοιτάμε μόνο τα πρώτα bytes κάθε απάντησης κειμένου: αν
// ξεκινά με "#EXTM3U" είναι playlist και το αναφέρουμε στο relay.js. Το ίδιο
// για υπότιτλους WebVTT ("WEBVTT"), που επίσης έρχονται συχνά χωρίς κατάληξη.
(() => {
  if (window.__tvmediaSniffer) return;
  window.__tvmediaSniffer = true;

  const MAX_BYTES = 2 * 1024 * 1024; // μεγάλες απαντήσεις είναι κομμάτια βίντεο, όχι playlists
  const seen = new Set();

  function report(url, kind) {
    try {
      url = new URL(url, location.href).href;
    } catch {
      return;
    }
    if (!/^https?:/i.test(url) || seen.has(url)) return;
    seen.add(url);
    window.postMessage({ __tvmedia: kind, url }, "*");
  }

  function check(url, head) {
    if (typeof head !== "string") return;
    head = head.replace(/^\uFEFF/, "").trimStart();
    if (head.startsWith("#EXTM3U")) report(url, "playlist");
    else if (head.startsWith("WEBVTT")) report(url, "subtitle");
  }

  const xhrOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {
    this.__tvmediaUrl = url;
    return xhrOpen.apply(this, arguments);
  };

  const xhrSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {
    this.addEventListener("load", () => {
      try {
        const type = this.responseType;
        let head = null;
        if (type === "" || type === "text") {
          head = this.responseText.slice(0, 32);
        } else if (type === "arraybuffer" && this.response && this.response.byteLength < MAX_BYTES) {
          const bytes = new Uint8Array(this.response, 0, Math.min(32, this.response.byteLength));
          head = new TextDecoder().decode(bytes);
        }
        check(this.responseURL || this.__tvmediaUrl, head);
      } catch {
        // ποτέ δεν χαλάμε τη σελίδα
      }
    });
    return xhrSend.apply(this, arguments);
  };

  const originalFetch = window.fetch;
  window.fetch = function () {
    const promise = originalFetch.apply(this, arguments);
    promise
      .then((resp) => {
        const type = resp.headers.get("content-type") || "";
        const size = Number(resp.headers.get("content-length") || 0);
        if (/^(video|audio|image)\//i.test(type) || size > MAX_BYTES) return;
        resp
          .clone()
          .text()
          .then((text) => check(resp.url, text.slice(0, 32)))
          .catch(() => {});
      })
      .catch(() => {});
    return promise;
  };
})();
