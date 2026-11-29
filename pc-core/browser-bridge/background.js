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

async function resolveTargetTab(tabQuery, strict = false) {
  const tabs = await chrome.tabs.query({});
  const q = foldTr(tabQuery);
  if (q) {
    const words = q.split(/\s+/).filter((w) => w.length >= 2);
    let best = null, bestScore = 0;
    for (const t of tabs) {
      const hay = foldTr((t.title || "") + " " + (t.url || ""));
      let sc = hay.includes(q) ? 10 : 0;
      for (const w of words) if (hay.includes(w)) sc += 2;
      if ((q.includes("youtube") || q.includes("video")) && (t.url || "").includes("youtube.com")) sc += 1;
      if ((q.includes("twitter") || q.includes("x.com")) && ((t.url || "").includes("x.com") || (t.url || "").includes("twitter.com"))) sc += 1;
      if (sc > bestScore) { bestScore = sc; best = t; }
    }
    if (best) return best;
    if (strict) return null;
  }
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

  const strictMatch = Boolean((msg.tab_query || "").trim()) && ["close_tab", "mute_tab", "switch_tab"].includes(action);
  const tab = await resolveTargetTab(msg.tab_query || "", strictMatch);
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
    const [{ result }] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: runPageAction,
      args: [action, { seconds: msg.seconds ?? null, rate: msg.rate ?? null, targetText: msg.target_text ?? "", targetId: msg.target_id ?? null, text: msg.text ?? "", pressEnter: !!msg.press_enter, direction: msg.direction ?? "down", amount: msg.amount ?? 500 }],
    });
    return result || { ok: false, message: "Sayfa aksiyonu yanıt vermedi." };
  } catch (err) {
    return { ok: false, message: `Sekme erişim hatası: ${String(err)}` };
  }
}

function runPageAction(action, payload) {
  const { seconds, rate, targetText, targetId, text, pressEnter, direction, amount } = payload || {};
  const vids = Array.from(document.querySelectorAll("video"));
  const v = vids.find((x) => !x.paused && x.readyState > 0) || vids.find((x) => x.duration > 0) || vids[0] || null;
  if (action === "seek_video") {
    if (!v) return { ok: false, message: "Sayfada video oynatıcı bulunamadı." };
    const t = Math.max(0, Math.min(Number.isFinite(v.duration) ? v.duration : 99999, Number(seconds || 0)));
    v.currentTime = t;
    return { ok: true, message: `'${document.title.slice(0, 40)}' videosu ${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")} konumuna alındı.` };
  }
  if (action === "set_rate") {
    if (!v) return { ok: false, message: "Video bulunamadı." };
    const r = Math.max(0.25, Math.min(4.0, Number(rate || 1.0)));
    v.playbackRate = r;
    return { ok: true, message: `Oynatma hızı ${r}x yapıldı.` };
  }
  if (action === "play_video") { if (!v) return { ok: false, message: "Video bulunamadı." }; v.play(); return { ok: true, message: "Video oynatılıyor." }; }
  if (action === "pause_video") { if (!v) return { ok: false, message: "Video bulunamadı." }; v.pause(); return { ok: true, message: "Video duraklatıldı." }; }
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
setInterval(connectBridge, 10000);
