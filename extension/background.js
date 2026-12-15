// Παρακολουθεί τα network requests κάθε καρτέλας και κρατάει όσα .m3u8/.mp4
// βρεθούν, ώστε το popup να τα δείχνει χωρίς χειροκίνητο ψάξιμο στο DevTools.
//
// Το service worker του MV3 τερματίζεται μετά από ~30s αδράνειας και χάνει ό,τι
// είναι στη μνήμη, οπότε τα links γράφονται στο chrome.storage.session (το popup
// τα διαβάζει από εκεί απευθείας).

const key = (tabId) => `tab_${tabId}`;

// Σειριακές εγγραφές, ώστε πολλά requests μαζί να μη σβήνουν το ένα το άλλο.
// Ένα σφάλμα σε μία εγγραφή δεν πρέπει να μπλοκάρει τις επόμενες.
let writeChain = Promise.resolve();
function enqueue(task) {
  writeChain = writeChain.then(task).catch((err) => console.error("TVmedia:", err));
}

function isVideoUrl(url) {
  return /\.m3u8(\?|$)/i.test(url) || /\.mp4(\?|$)/i.test(url);
}

async function updateBadge(tabId, count) {
  try {
    await chrome.action.setBadgeText({ tabId, text: count ? String(count) : "" });
    await chrome.action.setBadgeBackgroundColor({ tabId, color: "#4CAF50" });
  } catch {
    // η καρτέλα μπορεί να έκλεισε στο μεταξύ
  }
}

chrome.webRequest.onBeforeRequest.addListener(
  (details) => {
    if (details.tabId < 0 || !isVideoUrl(details.url)) {
      return;
    }
    enqueue(async () => {
      const data = await chrome.storage.session.get(key(details.tabId));
      const links = data[key(details.tabId)] || [];
      if (links.includes(details.url)) {
        return;
      }
      links.push(details.url);
      await chrome.storage.session.set({ [key(details.tabId)]: links });
      await updateBadge(details.tabId, links.length);
    });
  },
  { urls: ["<all_urls>"] }
);

// Καθαρίζουμε τη λίστα όταν η καρτέλα πηγαίνει σε νέα σελίδα, ώστε να μη
// μαζεύονται links από προηγούμενα video.
chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status === "loading" && changeInfo.url) {
    enqueue(async () => {
      await chrome.storage.session.remove(key(tabId));
      await updateBadge(tabId, 0);
    });
  }
});

chrome.tabs.onRemoved.addListener((tabId) => {
  enqueue(() => chrome.storage.session.remove(key(tabId)));
});
