const WS_URL = "ws://127.0.0.1:8765/ws/browser";
let ws = null;
let reconnectTimer = null;

function connectBridge() {
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  try {
    ws = new WebSocket(WS_URL);
  } catch (_) {
    scheduleReconnect();
    return;
  }
  ws.onopen = () => {
    pushTabSnapshot();
  };
  ws.onmessage = async (ev) => {
    let msg = null;
    try { msg = JSON.parse(ev.data); } catch (_) { return; }
    if (!msg || msg.type !== "browser_rpc") return;
    const result = await handleRpc(msg);
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "browser_rpc_result", request_id: msg.request_id, ...result }));
    }
  };
  ws.onclose = () => { ws = null; scheduleReconnect(); };
  ws.onerror = () => { try { ws.close(); } catch (_) {} };
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => { reconnectTimer = null; connectBridge(); }, 3000);
}

async function pushTabSnapshot() {
  if (!ws || ws.readyState !== WebSocket.OPEN) return;
  try {
    const tabs = await chrome.tabs.query({});
    ws.send(JSON.stringify({
      type: "browser_tabs",
      tabs: tabs.map((t) => ({ id: t.id, title: t.title || "", url: t.url || "", active: !!t.active, audible: !!t.audible })),
    }));
  } catch (_) {}
}

async function resolveTargetTab(tabQuery) {
  const tabs = await chrome.tabs.query({});
  const q = (tabQuery || "").trim().toLowerCase();
  if (q) {
    const matched = tabs.find((t) => (t.title || "").toLowerCase().includes(q) || (t.url || "").toLowerCase().includes(q));
    if (matched) return matched;
  }
  const active = tabs.find((t) => t.active && !(t.url || "").startsWith("chrome://"));
  return active || tabs.find((t) => (t.url || "").startsWith("http")) || tabs[0] || null;
}

async function handleRpc(msg) {
  const action = String(msg.action || "").toLowerCase();
  const tab = await resolveTargetTab(msg.tab_query || "");
  if (!tab || !tab.id) return { ok: false, message: "Uygun tarayıcı sekmesi bulunamadı." };

  if (action === "switch_tab") {
    await chrome.tabs.update(tab.id, { active: true });
    return { ok: true, message: `'${tab.title}' sekmesine geçildi.` };
  }
  if (action === "close_tab") {
    await chrome.tabs.remove(tab.id);
    return { ok: true, message: `'${tab.title}' sekmesi kapatıldı.` };
  }
  if (action === "mute_tab") {
    const muted = !(tab.mutedInfo && tab.mutedInfo.muted);
    await chrome.tabs.update(tab.id, { muted });
    return { ok: true, message: `'${tab.title}' sekmesi ${muted ? "susturuldu" : "sesi açıldı"}.` };
  }

  try {
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: runPageAction,
      args: [action, msg.seconds ?? null, msg.rate ?? null, msg.target_text ?? ""],
    });
    return result || { ok: false, message: "Sayfa aksiyonu yanıt vermedi." };
  } catch (err) {
    return { ok: false, message: `Sekme erişim hatası: ${String(err)}` };
  }
}

function runPageAction(action, seconds, rate, targetText) {
  const pickVideo = () => {
    const vids = Array.from(document.querySelectorAll("video"));
    return vids.find((v) => !v.paused && v.readyState > 0) || vids.find((v) => v.duration > 0) || vids[0] || null;
  };
  const v = pickVideo();
  if (action === "seek_video") {
    if (!v) return { ok: false, message: "Sayfada video oynatıcı bulunamadı." };
    const target = Math.max(0, Math.min(Number.isFinite(v.duration) ? v.duration : 99999, Number(seconds || 0)));
    v.currentTime = target;
    return { ok: true, message: `Video ${Math.floor(target / 60)}:${String(Math.floor(target % 60)).padStart(2, "0")} konumuna alındı.` };
  }
  if (action === "set_rate") {
    if (!v) return { ok: false, message: "Video bulunamadı." };
    const r = Math.max(0.25, Math.min(4.0, Number(rate || 1.0)));
    v.playbackRate = r;
    return { ok: true, message: `Oynatma hızı ${r}x yapıldı.` };
  }
  if (action === "play_video") {
    if (!v) return { ok: false, message: "Video bulunamadı." };
    v.play();
    return { ok: true, message: "Video oynatılıyor." };
  }
  if (action === "pause_video") {
    if (!v) return { ok: false, message: "Video bulunamadı." };
    v.pause();
    return { ok: true, message: "Video duraklatıldı." };
  }
  if (action === "skip_ad") {
    const btn = document.querySelector(".ytp-skip-ad-button, .ytp-ad-skip-button, .ytp-ad-skip-button-modern, button[class*='skip']");
    if (btn) { btn.click(); return { ok: true, message: "Reklam geçildi." }; }
    return { ok: false, message: "Geçilecek reklam butonu görünmüyor." };
  }
  if (action === "click_text") {
    const needle = String(targetText || "").trim().toLowerCase();
    if (!needle) return { ok: false, message: "Tıklanacak metin belirtilmedi." };
    const els = Array.from(document.querySelectorAll("a, button, [role='button'], [role='menuitem'], [role='tab'], input[type='submit']"));
    const hit = els.find((el) => (el.innerText || el.getAttribute("aria-label") || "").toLowerCase().includes(needle));
    if (hit) { hit.click(); return { ok: true, message: `'${needle}' öğesine tıklandı.` }; }
    return { ok: false, message: `'${needle}' sayfasında bulunamadı.` };
  }
  if (action === "inspect_dom") {
    const items = Array.from(document.querySelectorAll("a, button, input, [role='button'], video")).slice(0, 35).map((el, i) => ({
      id: i + 1,
      tag: el.tagName.toLowerCase(),
      text: (el.innerText || el.getAttribute("aria-label") || el.placeholder || "").trim().slice(0, 60),
    }));
    return { ok: true, message: JSON.stringify(items), video: v ? { currentTime: v.currentTime, duration: v.duration, paused: v.paused, rate: v.playbackRate } : null };
  }
  return { ok: false, message: `Desteklenmeyen eylem: ${action}` };
}

chrome.tabs.onUpdated.addListener(() => pushTabSnapshot());
chrome.tabs.onActivated.addListener(() => pushTabSnapshot());
chrome.tabs.onRemoved.addListener(() => pushTabSnapshot());
connectBridge();
setInterval(connectBridge, 10000);
