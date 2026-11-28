const qs = (id) => document.getElementById(id);

let currentPendingId = null;

async function refreshState() {
  const res = await fetch('/api/state');
  const data = await res.json();

  const ts = data.tailscale_ip ? `Tailscale: ${data.tailscale_ip}:${data.port}` : 'Tailscale: Kapalı/Oturum Yok';
  qs('networkInfo').textContent = `${ts} • Wi-Fi LAN: ${data.lan_ip}:${data.port}`;

  const phonePill = qs('phonePill');
  phonePill.textContent = data.phone_connected ? 'Telefon: Bağlı' : 'Telefon: Çevrimdışı';
  phonePill.classList.toggle('ok', Boolean(data.phone_connected));

  const voicePill = qs('voicePill');
  voicePill.textContent = `Mikrofon: ${data.voice_status}`;
  voicePill.classList.toggle('ok', Boolean(data.voice_running));

  qs('userNameInput').value = data.user_name || 'Dion';
  if (qs('wakeModeSelect') && data.wake_mode) qs('wakeModeSelect').value = data.wake_mode;
  if (qs('pauseSecSelect') && data.speech_pause_seconds) qs('pauseSecSelect').value = String(Number(data.speech_pause_seconds).toFixed(1));
  qs('maskedKeyLabel').textContent = data.masked_api_key || '-';
  qs('pairMeta').textContent = `Jarvis ID: ${data.jarvis_id || '-'} • Şifre: ${data.pair_pin || '-'} (Telefona bu iki kodu girin, ek program gerekmez)`;

  renderPending(data.pending_action);
  renderHistory(data.history || []);
  renderFacts(data.facts || []);
  renderNotes(data.notes || []);
  renderTasks(data.tasks || []);
  await refreshAudioDevices();
}

async function refreshAudioDevices() {
  const res = await fetch('/api/audio/devices');
  if (!res.ok) return;
  const audio = await res.json();
  const micSel = qs('micSelect');
  const spkSel = qs('speakerSelect');
  if (!micSel || !spkSel) return;

  micSel.innerHTML = '<option value="">Otomatik (Canlı Mikrofon)</option>';
  (audio.inputs || []).forEach((d) => {
    const opt = document.createElement('option');
    opt.value = String(d.index);
    opt.textContent = `[${d.index}] ${d.name}`;
    if (audio.selected_input === d.index) opt.selected = true;
    micSel.appendChild(opt);
  });

  spkSel.innerHTML = '<option value="">Varsayılan Çıkış</option>';
  (audio.outputs || []).forEach((d) => {
    const opt = document.createElement('option');
    opt.value = String(d.index);
    opt.textContent = `[${d.index}] ${d.name}`;
    if (audio.selected_output === d.index) opt.selected = true;
    spkSel.appendChild(opt);
  });
}

function renderPending(pending) {
  const box = qs('pendingBox');
  if (!pending) {
    currentPendingId = null;
    box.classList.add('hidden');
    return;
  }
  currentPendingId = pending.action_id;
  qs('pendingSummary').textContent = pending.summary;
  box.classList.remove('hidden');
}

function renderHistory(items) {
  const ul = qs('historyList');
  ul.innerHTML = '';
  for (const item of items) {
    const li = document.createElement('li');
    li.innerHTML = `<span><span class="src">[${escapeHtml(item.source)}]</span> ${escapeHtml(item.user_text)} → ${escapeHtml(item.jarvis_reply)}</span>`;
    ul.appendChild(li);
  }
  if (items.length > 0) {
    qs('lastReply').textContent = items[0].jarvis_reply;
  }
}

function renderFacts(facts) {
  const ul = qs('factsList');
  if (!ul) return;
  ul.innerHTML = '';
  for (const f of facts) {
    const li = document.createElement('li');
    li.innerHTML = `<span><strong>${escapeHtml(f.key)}:</strong> ${escapeHtml(f.value)}</span>`;
    ul.appendChild(li);
  }
}

function renderNotes(notes) {
  const ul = qs('notesList');
  ul.innerHTML = '';
  for (const n of notes) {
    const li = document.createElement('li');
    li.innerHTML = `<span>${escapeHtml(n.content)}</span><span class="src">${escapeHtml(n.source)}</span>`;
    ul.appendChild(li);
  }
}

function renderTasks(tasks) {
  const ul = qs('tasksList');
  ul.innerHTML = '';
  for (const t of tasks) {
    const li = document.createElement('li');
    const mark = t.done ? '✓ ' : '';
    li.innerHTML = `<span>${mark}${escapeHtml(t.title)}</span><span class="src">${escapeHtml(t.source)}</span>`;
    ul.appendChild(li);
  }
}

function escapeHtml(str) {
  return String(str)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;');
}

async function sendCommand(text) {
  const res = await fetch('/api/command', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, source: 'pc-hud' }),
  });
  const data = await res.json();
  qs('lastReply').textContent = data.reply;
  renderPending(data.pending);
  await refreshState();
}

qs('cmdForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const val = qs('cmdInput').value.trim();
  if (!val) return;
  qs('cmdInput').value = '';
  await sendCommand(val);
});

document.querySelectorAll('.chip').forEach((btn) => {
  btn.addEventListener('click', () => sendCommand(btn.dataset.cmd));
});

qs('confirmBtn').addEventListener('click', async () => {
  if (!currentPendingId) return;
  const res = await fetch(`/api/confirm/${currentPendingId}`, { method: 'POST' });
  const data = await res.json();
  qs('lastReply').textContent = data.reply;
  await refreshState();
});

qs('cancelBtn').addEventListener('click', async () => {
  if (!currentPendingId) return;
  const res = await fetch(`/api/cancel/${currentPendingId}`, { method: 'POST' });
  const data = await res.json();
  qs('lastReply').textContent = data.reply;
  await refreshState();
});

qs('saveSettingsBtn').addEventListener('click', async () => {
  const payload = {
    user_name: qs('userNameInput').value.trim(),
    gemini_api_key: qs('apiKeyInput').value.trim() || null,
    wake_mode: qs('wakeModeSelect')?.value || null,
    speech_pause_seconds: qs('pauseSecSelect') ? Number(qs('pauseSecSelect').value) : null,
  };
  const res = await fetch('/api/settings', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (res.ok) {
    qs('apiKeyInput').value = '';
    qs('settingsFeedback').textContent = 'Ayarlar PC üzerine kaydedildi.';
    await refreshState();
  }
});

qs('testGeminiBtn').addEventListener('click', async () => {
  const key = qs('apiKeyInput').value.trim();
  if (!key) {
    qs('settingsFeedback').textContent = 'Test etmek için önce yukarıya anahtar yapıştırın.';
    return;
  }
  qs('settingsFeedback').textContent = 'Gemini test ediliyor...';
  const res = await fetch('/api/test-gemini', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ gemini_api_key: key }),
  });
  const data = await res.json();
  qs('settingsFeedback').textContent = data.message;
});

qs('voiceToggleBtn').addEventListener('click', async () => {
  const res = await fetch('/api/voice/toggle', { method: 'POST' });
  const data = await res.json();
  qs('lastReply').textContent = data.status;
  await refreshState();
});

qs('listenNowBtn').addEventListener('click', async () => {
  await fetch('/api/voice/listen', { method: 'POST' });
  await refreshState();
});

qs('testAudioBtn')?.addEventListener('click', async () => {
  await fetch('/api/audio/test', { method: 'POST' });
  qs('settingsFeedback').textContent = 'Ses testi gönderildi.';
});

qs('rotatePinBtn')?.addEventListener('click', async () => {
  const res = await fetch('/api/pair/rotate-pin', { method: 'POST' });
  if (res.ok) {
    qs('settingsFeedback').textContent = 'Yeni 6 haneli eşleştirme şifresi üretildi.';
    await refreshState();
  }
});

const saveAudioSelection = async () => {
  const inVal = qs('micSelect')?.value;
  const outVal = qs('speakerSelect')?.value;
  await fetch('/api/audio/select', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      input_device: inVal ? Number(inVal) : null,
      output_device: outVal ? Number(outVal) : null,
    }),
  });
  qs('settingsFeedback').textContent = 'Ses cihazı güncellendi.';
};

qs('micSelect')?.addEventListener('change', saveAudioSelection);
qs('speakerSelect')?.addEventListener('change', saveAudioSelection);

function connectHudWs() {
  const proto = location.protocol === 'https:' ? 'wss' : 'ws';
  const ws = new WebSocket(`${proto}://${location.host}/ws/hud`);
  ws.onmessage = () => refreshState();
  ws.onclose = () => setTimeout(connectHudWs, 3000);
}

refreshState();
connectHudWs();
