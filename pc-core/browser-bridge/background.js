const WS_URL = "ws://127.0.0.1:8765/ws/browser";
let ws = null;
let reconnectTimer = null;

function foldTr(str) {
  return String(str || "")
    .replace(/[çÇ]/g, "c").replace(/[ğĞ]/g, "g").replace(/[ıİ]/g, "i")
    .replace(/[öÖ]/g, "o").replace(/[şŞ]/g, "s").replace(/[üÜ]/g, "u")
    .toLowerCase()
    .replace(/\bkiks?\b/g, "kick").replace(/\btwich\b/g, "twitch").replace(/\binsta\b/g, "instagram")
    .trim();
}

function connectBridge() {
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  try { ws = new WebSocket(WS_URL); } catch (_) { scheduleReconnect(); return; }
  ws.onopen = () => { pushTabSnapshot(); };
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

try {
  chrome.alarms.create("jarvis_keepalive", { periodInMinutes: 0.5 });
  chrome.alarms.onAlarm.addListener(() => connectBridge());
} catch (_) {}

setInterval(() => {
  if (ws && ws.readyState === WebSocket.OPEN) {
    try { ws.send('{"type":"ping"}'); } catch (_) {}
  } else {
    connectBridge();
  }
}, 15000);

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

async function resolveTargetTab(tabQuery, strict = false, preferAudible = false) {
  const tabs = await chrome.tabs.query({});
  const q = foldTr(tabQuery);
  const words = q ? q.split(/\s+/).filter((w) => w.length >= 2) : [];
  let best = null, bestScore = 0;
  for (const t of tabs) {
    const hay = foldTr((t.title || "") + " " + (t.url || ""));
    let sc = 0;
    if (q) {
      if (hay.includes(q)) sc += 10;
      for (const w of words) if (hay.includes(w)) sc += 2;
      if ((q.includes("youtube") || q.includes("video")) && (t.url || "").includes("youtube.com")) sc += 2;
      if ((q.includes("twitter") || q.includes("x.com")) && ((t.url || "").includes("x.com") || (t.url || "").includes("twitter.com"))) sc += 2;
      if (sc === 0) continue;
    } else if (!(t.url || "").startsWith("http")) {
      continue;
    }
    if (preferAudible && t.audible) sc += 50;
    if (t.active) sc += 25;
    if (sc > bestScore) { bestScore = sc; best = t; }
  }
  if (best) return best;
  if (q && strict) return null;
  const active = tabs.find((t) => t.active && !(t.url || "").startsWith("chrome://"));
  return active || tabs.find((t) => (t.url || "").startsWith("http")) || tabs[0] || null;
}

async function waitTabLoad(tabId) {
  for (let i = 0; i < 15; i++) {
    await new Promise((r) => setTimeout(r, 300));
    try {
      const t = await chrome.tabs.get(tabId);
      if (t && t.status === "complete") break;
    } catch (_) { break; }
  }
  await new Promise((r) => setTimeout(r, 650));
}

async function execOnTab(tabId, action, msg) {
  const [{ result }] = await chrome.scripting.executeScript({
    target: { tabId },
    func: runPageAction,
    args: [action, { seconds: msg.seconds ?? null, rate: msg.rate ?? null, volumePercent: msg.volume_percent ?? null, targetText: msg.target_text ?? "", targetId: msg.target_id ?? null, text: msg.text ?? "", pressEnter: !!msg.press_enter, direction: msg.direction ?? "down", amount: msg.amount ?? 500 }],
  });
  return result;
}

async function handleRpc(msg) {
  const action = String(msg.action || "").toLowerCase();
  if (action === "open_url" && msg.url) {
    const targetUrl = String(msg.url);
    let host = "";
    try { host = new URL(targetUrl).hostname.replace(/^www\./, ""); } catch (_) {}
    const tabs = await chrome.tabs.query({});
    const existing = msg.reuse_tab !== false && host ? tabs.find((t) => (t.url || "").includes(host)) : null;
    if (existing && existing.id) {
      await chrome.tabs.update(existing.id, { active: true });
      await waitTabLoad(existing.id);
      return { ok: true, message: `'${existing.title || host}' sekmesine geçildi.` };
    }
    const created = await chrome.tabs.create({ url: targetUrl, active: true });
    if (created && created.id) await waitTabLoad(created.id);
    return { ok: true, message: `'${targetUrl}' açıldı.` };
  }

  if (action === "stop_shorts_auto_advance") {
    const tabs = await chrome.tabs.query({});
    for (const xt of tabs) {
      if (xt.id && (xt.url || "").startsWith("http")) {
        try { await execOnTab(xt.id, action, msg); } catch (_) {}
      }
    }
    return { ok: true, message: "Otomatik geçiş durduruldu." };
  }
  const strictMatch = Boolean((msg.tab_query || "").trim()) && ["close_tab", "mute_tab", "switch_tab", "set_volume"].includes(action);
  const preferAudible = ["pause_video", "mute_tab", "seek_video", "set_rate", "set_volume", "skip_ad"].includes(action);
  const tab = await resolveTargetTab(msg.tab_query || "", strictMatch, preferAudible);
  if (!tab || !tab.id) {
    return { ok: false, message: strictMatch ? `'${msg.tab_query}' ile eşleşen açık sekme bulunamadı.` : "Uygun tarayıcı sekmesi bulunamadı." };
  }
  if (action === "switch_tab") { await chrome.tabs.update(tab.id, { active: true }); return { ok: true, message: `'${tab.title}' sekmesine geçildi.` }; }
  if (action === "close_tab") { await chrome.tabs.remove(tab.id); return { ok: true, message: `'${tab.title}' sekmesi kapatıldı.` }; }
  if (action === "mute_tab") {
    const muted = !(tab.mutedInfo && tab.mutedInfo.muted);
    await chrome.tabs.update(tab.id, { muted });
    return { ok: true, message: `'${tab.title}' sekmesi ${muted ? "susturuldu" : "sesi açıldı"}.` };
  }

  try {
    const res = await execOnTab(tab.id, action, msg);
    if (action === "seek_video" && res && !res.ok) {
      const tabs = await chrome.tabs.query({});
      const ordered = tabs.filter((t) => t.id && t.id !== tab.id && (t.url || "").startsWith("http"))
        .sort((a, b) => Number((b.url || "").includes("youtube.com/watch")) - Number((a.url || "").includes("youtube.com/watch")));
      for (const xt of ordered) {
        try {
          const xr = await execOnTab(xt.id, action, msg);
          if (xr && xr.ok) return xr;
        } catch (_) {}
      }
    }
    if (action === "pause_video" && res && res.alreadyPaused) {
      const q = foldTr(msg.tab_query || "");
      const tabs = await chrome.tabs.query({});
      const extras = tabs.filter((t) => t.id && t.id !== tab.id && (t.url || "").startsWith("http") && (t.audible || (q && foldTr((t.title || "") + " " + (t.url || "")).includes(q))));
      let totalPaused = 0, lastMsg = "";
      for (const xt of extras) {
        try {
          const xr = await execOnTab(xt.id, action, msg);
          if (xr && xr.ok) { totalPaused += xr.pausedCount || 1; lastMsg = xr.message; }
        } catch (_) {}
      }
      if (totalPaused > 0) return { ok: true, message: lastMsg };
      return { ok: false, message: "Tarayıcıda şu an oynatılan aktif bir video bulunamadı." };
    }
    return res || { ok: false, message: "Sayfa aksiyonu yanıt vermedi." };
  } catch (err) {
    return { ok: false, message: `Sekme erişim hatası: ${String(err)}` };
  }
}

function runPageAction(action, payload) {
  const { seconds, rate, volumePercent, targetText, targetId, text, pressEnter, direction, amount } = payload || {};
  const vids = Array.from(document.querySelectorAll("video"));
  const v = vids.find((x) => !x.paused && x.readyState > 0) || vids.find((x) => x.duration > 0) || vids[0] || null;
  if (action === "stop_shorts_auto_advance") {
    if (window.__jarvisShortsTimer) { clearInterval(window.__jarvisShortsTimer); window.__jarvisShortsTimer = null; }
    return { ok: true, message: "Otomatik geçiş durduruldu." };
  }
  if (action === "seek_video") {
    if (!v) return { ok: false, message: "Sayfada video oynatıcı bulunamadı." };
    const reqSec = Math.max(0, Number(seconds || 0));
    if (Number.isFinite(v.duration) && v.duration > 0 && reqSec > v.duration + 5) {
      const dm = Math.floor(v.duration / 60), ds = String(Math.floor(v.duration % 60)).padStart(2, "0");
      const rm = Math.floor(reqSec / 60), rs = String(Math.floor(reqSec % 60)).padStart(2, "0");
      return { ok: false, tooShort: true, message: `Açık video yalnızca ${dm}:${ds} uzunluğunda olduğu için ${rm}:${rs} konumuna alınamadı.` };
    }
    const t = Math.max(0, Math.min(Number.isFinite(v.duration) ? v.duration : 99999, reqSec));
    v.currentTime = t;
    return { ok: true, message: `'${document.title.slice(0, 40)}' videosu ${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")} konumuna alındı.` };
  }
  if (action === "set_rate") {
    if (!v) return { ok: false, message: "Video bulunamadı." };
    const r = Math.max(0.25, Math.min(4.0, Number(rate || 1.0)));
    v.playbackRate = r;
    return { ok: true, message: `Oynatma hızı ${r}x yapıldı.` };
  }
  if (action === "set_volume") {
    const media = Array.from(document.querySelectorAll("video, audio"));
    if (!media.length) return { ok: false, message: "Sayfada ses/video oynatıcı bulunamadı." };
    const pct = Math.max(0, Math.min(100, Math.round(Number(volumePercent ?? 50))));
    media.forEach((m) => { m.volume = pct / 100; m.muted = pct === 0; });
    return { ok: true, message: `'${document.title.slice(0, 36)}' ses seviyesi %${pct} yapıldı.` };
  }
  if (action === "play_video") { if (!v) return { ok: false, message: "Video bulunamadı." }; v.play(); return { ok: true, message: `'${document.title.slice(0, 42)}' oynatılıyor.` }; }
  if (action === "pause_video") {
    const playing = vids.filter((x) => !x.paused && x.readyState > 0);
    if (!playing.length) return { ok: false, alreadyPaused: true, message: "Bu sekmede oynatılan aktif video yok." };
    playing.forEach((x) => x.pause());
    return { ok: true, pausedCount: playing.length, message: `'${document.title.slice(0, 42)}' videosu duraklatıldı.` };
  }
  if (action === "next_short") {
    const nextBtn = document.querySelector("#navigation-button-down button, button[aria-label*='Next video'], button[aria-label*='Sonraki video']");
    if (nextBtn) { nextBtn.click(); return { ok: true, message: "Sonraki videoya geçildi." }; }
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", code: "ArrowDown", keyCode: 40, bubbles: true }));
    window.scrollBy(0, Math.round(window.innerHeight * 0.9));
    return { ok: true, message: "Sonraki içeriğe kaydırıldı." };
  }
  if (action === "skip_ad") {
    const btn = document.querySelector(".ytp-skip-ad-button, .ytp-ad-skip-button, .ytp-ad-skip-button-modern, button[class*='skip']");
    if (btn) { btn.click(); return { ok: true, message: "Reklam geçildi." }; }
    return { ok: false, message: "Geçilecek reklam butonu görünmüyor." };
  }
  if (action === "dom_scroll") {
    window.scrollBy(0, direction === "up" ? -Math.abs(Number(amount || 500)) : Math.abs(Number(amount || 500)));
    return { ok: true, message: "Sayfa kaydırıldı." };
  }
  if (action === "dom_click") {
    const el = document.querySelector(`[data-jarvis-id="${targetId}"]`);
    if (!el) return { ok: false, message: `[${targetId}] öğesi bulunamadı.` };
    el.scrollIntoView({ block: "center", inline: "center" });
    ["pointerdown", "mousedown", "pointerup", "mouseup"].forEach((ev) => el.dispatchEvent(new MouseEvent(ev, { bubbles: true, cancelable: true, view: window })));
    el.click();
    return { ok: true, message: `[${targetId}] öğesine tıklandı.` };
  }
  if (action === "dom_type") {
    const el = document.querySelector(`[data-jarvis-id="${targetId}"]`);
    if (!el) return { ok: false, message: `[${targetId}] yazı alanı bulunamadı.` };
    el.scrollIntoView({ block: "center", inline: "center" });
    el.focus();
    if (el.isContentEditable) {
      document.execCommand("insertText", false, String(text || ""));
    } else {
      const proto = Object.getOwnPropertyDescriptor(el.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, "value");
      if (proto && proto.set) proto.set.call(el, String(text || "")); else el.value = String(text || "");
      el.dispatchEvent(new Event("input", { bubbles: true }));
      el.dispatchEvent(new Event("change", { bubbles: true }));
    }
    if (pressEnter) el.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", keyCode: 13, bubbles: true }));
    return { ok: true, message: `[${targetId}] alanına yazıldı.` };
  }
  if (action === "click_text") {
    const needle = String(targetText || "").trim().toLowerCase();
    const els = Array.from(document.querySelectorAll("a, button, [role='button'], [role='menuitem'], [role='tab'], input[type='submit']"));
    const hit = els.find((el) => (el.innerText || el.getAttribute("aria-label") || "").toLowerCase().includes(needle));
    if (hit) { hit.click(); return { ok: true, message: `'${needle}' öğesine tıklandı.` }; }
    return { ok: false, message: `'${needle}' sayfasında bulunamadı.` };
  }
  if (action === "inspect_dom") {
    const sel = "a, button, input, textarea, select, [role='button'], [role='menuitem'], [role='option'], [role='tab'], [role='checkbox'], [contenteditable='true'], [data-testid='like'], [data-testid='unlike'], [data-testid='retweet'], [data-testid='unretweet'], [data-testid='retweetConfirm'], [data-testid='tweetButtonInline'], [data-testid='tweetTextarea_0']";
    const cards = Array.from(document.querySelectorAll("article, [data-testid='tweet'], ytd-rich-item-renderer, ytd-video-renderer"));
    const items = [];
    for (const el of document.querySelectorAll(sel)) {
      const r = el.getBoundingClientRect();
      if (r.width < 8 || r.height < 8 || r.bottom < -100 || r.top > window.innerHeight + 250) continue;
      const idx = items.length + 1;
      el.setAttribute("data-jarvis-id", String(idx));
      const card = el.closest("article, [data-testid='tweet'], ytd-rich-item-renderer, ytd-video-renderer");
      const cIdx = card ? cards.indexOf(card) + 1 : 0;
      const cTxt = card ? (card.innerText || "").replace(/\s+/g, " ").trim().slice(0, 45) : "";
      items.push({
        id: idx, tag: el.tagName.toLowerCase(), role: el.getAttribute("role") || "",
        text: (el.innerText || "").replace(/\s+/g, " ").trim().slice(0, 45),
        aria: (el.getAttribute("aria-label") || el.placeholder || "").trim().slice(0, 45),
        testid: (el.getAttribute("data-testid") || "").slice(0, 30),
        card: cIdx ? `Post#${cIdx}:${cTxt}` : "",
      });
      if (items.length >= 65) break;
    }
    return {
      ok: true, page: { title: document.title, url: location.href }, elements: items, message: "DOM okundu.",
      video: v ? { currentTime: Math.round(v.currentTime), duration: Math.round(v.duration || 0), paused: v.paused, rate: v.playbackRate } : null,
    };
  }
  return { ok: false, message: `Desteklenmeyen eylem: ${action}` };
}

chrome.tabs.onUpdated.addListener(() => pushTabSnapshot());
chrome.tabs.onActivated.addListener(() => pushTabSnapshot());
chrome.tabs.onRemoved.addListener(() => pushTabSnapshot());
connectBridge();
