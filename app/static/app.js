const DAYS_PL = {
  mon: "Poniedziałek",
  tue: "Wtorek",
  wed: "Środa",
  thu: "Czwartek",
  fri: "Piątek",
  sat: "Sobota",
  sun: "Niedziela",
};

let currentConfig = null;
let currentSchedule = { events: [] };
let currentPresets = [];
let toastTimer = null;

function esc(val) {
  return String(val ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function showToast(msg, kind = "ok") {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.className = `toast ${kind}`;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, 3500);
}

async function api(path, options = {}) {
  const opts = { headers: { "Content-Type": "application/json" }, ...options };
  const res = await fetch(path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Błąd HTTP ${res.status}`);
  }
  return data;
}

function switchTab(name) {
  document.querySelectorAll(".tab").forEach((t) => {
    t.classList.toggle("active", t.dataset.tab === name);
  });
  document.querySelectorAll(".panel").forEach((p) => {
    p.classList.toggle("active", p.id === `tab-${name}`);
  });
  if (name === "logs") loadLogs();
}

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

function fmtIso(iso) {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString("pl-PL");
  } catch {
    return iso;
  }
}

function fmtMinutes(min) {
  if (min == null) return "—";
  const d = Math.floor(min / 1440);
  const h = Math.floor((min % 1440) / 60);
  const m = min % 60;
  const parts = [];
  if (d > 0) parts.push(`${d}d`);
  if (h > 0) parts.push(`${h}h`);
  parts.push(`${m}m`);
  return parts.join(" ");
}

function kvRow(k, v, cls = "") {
  return `<div class="kv"><span class="kv-k">${esc(k)}</span><span class="kv-v ${cls}">${v}</span></div>`;
}

async function refreshStatus() {
  try {
    const s = await api("/api/status");
    const live = s.stream.running;
    const mode = s.control.mode;

    document.getElementById("clockText").textContent = `${s.schedule.now_local} (${s.schedule.tz})`;
    document.getElementById("liveDot").className = `brand-dot ${live ? "live" : ""}`;

    const streamBadge = document.getElementById("streamBadge");
    streamBadge.textContent = live ? (s.stream.dry_run_active ? "LIVE (DRY-RUN)" : "LIVE") : "STOPPED";
    streamBadge.className = `badge ${live ? "badge-live" : "badge-stop"}`;

    const modeMap = {
      auto: ["TRYB: AUTO", "badge-ok"],
      manual_start: ["TRYB: RĘCZNY START", "badge-warn"],
      manual_stop: ["TRYB: RĘCZNY STOP", "badge-warn"],
    };
    const [mText, mCls] = modeMap[mode] || [mode, "badge-neutral"];
    const modeBadge = document.getElementById("modeBadge");
    modeBadge.textContent = mText;
    modeBadge.className = `badge ${mCls}`;

    document.getElementById("dryRunBadge").hidden = !s.config_summary.dry_run;

    const heroState = document.getElementById("heroState");
    heroState.textContent = live ? (s.stream.dry_run_active ? "LIVE (SYMULACJA)" : "LIVE") : "STOPPED";
    heroState.className = `hero-state ${live ? "live" : ""}`;

    let detail = s.stream.last_error
      ? `Ostatni błąd: ${s.stream.last_error}`
      : live
        ? `Aktywny od: ${fmtIso(s.stream.started_at)} | Restartów: ${s.stream.restart_count}`
        : `Stan spoczynku. Tryb: ${mText}`;
    document.getElementById("heroDetail").textContent = detail;

    // Schedule card
    const act = s.schedule.active_event;
    const nxt = s.schedule.next_event;
    const cue = s.schedule.active_cue;
    document.getElementById("dashSchedule").innerHTML = [
      kvRow("Aktywne okno", act ? `${esc(act.name)} (${esc(act.start)}–${esc(act.end)})` : "Brak", act ? "ok-text" : ""),
      kvRow("Aktywny cue", cue ? `Preset ${cue.preset} ${cue.label ? `(${esc(cue.label)})` : ""}` : "—"),
      kvRow("Następna transmisja", nxt ? `${esc(nxt.name)} (${esc(nxt.weekday_pl)} ${esc(nxt.start)})` : "Brak włączonych"),
      kvRow("Za ile start", nxt ? fmtMinutes(nxt.in_minutes) : "—"),
    ].join("");

    // Health card
    const h = s.health;
    document.getElementById("dashHealth").innerHTML = [
      kvRow("Port RTSP kamery", h.camera_rtsp_port ? `OK (${esc(h.camera_endpoint || "dry-run")})` : `Niedostępny (${esc(h.camera_endpoint || "brak")})`, h.camera_rtsp_port ? "ok-text" : "err-text"),
      kvRow("YouTube RTMPS", h.youtube_reachable ? "Dostępny" : "Brak połączenia", h.youtube_reachable ? "ok-text" : "err-text"),
      kvRow("FFmpeg / FFprobe", `${s.stream.ffmpeg_available ? "OK" : "Brak"} / ${s.stream.ffprobe_available ? "OK" : "Brak"}`, s.stream.ffmpeg_available ? "ok-text" : "err-text"),
      kvRow("Klucz YouTube", s.config_summary.youtube_stream_key_set ? "Skonfigurowany" : "Nie ustawiony", s.config_summary.youtube_stream_key_set ? "ok-text" : "warn-text"),
    ].join("");

    // Watchdog card
    const w = s.watchdog;
    const pw = s.power || {};
    const pwLabel = pw.active
      ? `AKTYWNA (${esc(pw.backend)})`
      : pw.mode === "off"
        ? "Wyłączona"
        : pw.mode === "streaming"
          ? "Czuwa (włączy się przy LIVE)"
          : `Nieaktywna (${esc(pw.backend || "brak")})`;
    document.getElementById("dashWatchdog").innerHTML = [
      kvRow("Blokada usypiania", pwLabel, pw.active ? "ok-text" : pw.mode === "off" ? "" : "warn-text"),
      kvRow("Uruchomienia (boot)", String(w.boot_count)),
      kvRow("Ostatni udany stream", fmtIso(w.last_successful_stream_at)),
      kvRow("Retencja YouTube 24h", s.youtube.deletion_enabled ? "Aktywna" : "Fail-closed (wyłączona)", "warn-text"),
    ].join("");

    // Quick presets
    document.getElementById("dashLastPreset").textContent =
      s.ptz.last_preset != null
        ? `Ostatni preset: #${s.ptz.last_preset} (${fmtIso(s.ptz.last_preset_at)})`
        : "Ostatni preset: —";

    const strip = document.getElementById("dashPresets");
    const presets = s.ptz.presets || [];
    strip.innerHTML = presets.map((p) =>
      `<button class="btn btn-secondary preset-btn" onclick="recallPreset(${p.id})">Preset ${p.id}<small>${esc(p.name)}</small></button>`
    ).join("");

    // System info
    document.getElementById("sysInfo").innerHTML = [
      kvRow("Platforma", esc(s.system.platform)),
      kvRow("Python", esc(s.system.python)),
      kvRow("Katalog danych", esc(s.system.data_dir)),
      kvRow("Błąd PTZ", esc(s.ptz.last_ptz_error || "Brak"), s.ptz.last_ptz_error ? "err-text" : "ok-text"),
    ].join("");
  } catch (err) {
    console.error(err);
  }
}

async function loadLogs() {
  try {
    const data = await api("/api/logs");
    const cat = document.getElementById("logCategoryFilter").value;
    const filtered = cat ? data.events.filter((e) => e.category === cat) : data.events;

    const renderList = (items) => {
      if (!items.length) return `<div class="muted">Brak wpisów.</div>`;
      return items.map((e) => {
        const t = e.ts ? new Date(e.ts).toLocaleTimeString("pl-PL") : "";
        return `<div class="log-item ${esc(e.level)}"><span>${esc(t)}</span><span>[${esc(e.category)}]</span><span>${esc(e.message)}</span></div>`;
      }).join("");
    };

    document.getElementById("dashLogs").innerHTML = renderList(data.events.slice(0, 8));
    document.getElementById("fullLogs").innerHTML = renderList(filtered);
    document.getElementById("ffmpegLogs").textContent =
      data.ffmpeg_stderr.length ? data.ffmpeg_stderr.join("\n") : "Brak logów FFmpeg.";
  } catch (err) {
    console.error(err);
  }
}

// Stream & Mode buttons
document.getElementById("btnStart").addEventListener("click", async () => {
  try {
    await api("/api/stream/start", { method: "POST" });
    showToast("Uruchomiono ręcznie (tryb MANUAL START)");
    refreshStatus();
    loadLogs();
  } catch (e) { showToast(e.message, "error"); }
});

document.getElementById("btnStop").addEventListener("click", async () => {
  try {
    await api("/api/stream/stop", { method: "POST" });
    showToast("Zatrzymano ręcznie (tryb MANUAL STOP)");
    refreshStatus();
    loadLogs();
  } catch (e) { showToast(e.message, "error"); }
});

document.getElementById("btnAuto").addEventListener("click", async () => {
  try {
    await api("/api/mode/auto", { method: "POST" });
    showToast("Przywrócono tryb AUTO (harmonogram aktywny)");
    refreshStatus();
    loadLogs();
  } catch (e) { showToast(e.message, "error"); }
});

// SCHEDULE EDITOR
function renderSchedule() {
  const container = document.getElementById("scheduleList");
  if (!currentSchedule.events.length) {
    container.innerHTML = `<div class="muted">Brak zaplanowanych transmisji. Kliknij „+ Dodaj transmisję”.</div>`;
    return;
  }

  container.innerHTML = currentSchedule.events.map((ev, idx) => {
    const dayOptions = Object.entries(DAYS_PL).map(([k, v]) =>
      `<option value="${k}" ${ev.weekday === k ? "selected" : ""}>${v}</option>`
    ).join("");

    const cuesHtml = (ev.cues || []).map((c, cIdx) => `
      <div class="cue-row">
        <select onchange="updateCue(${idx},${cIdx},'type',this.value)">
          <option value="relative" ${c.type === "relative" ? "selected" : ""}>Względny (START + min)</option>
          <option value="absolute" ${c.type === "absolute" ? "selected" : ""}>Absolutny (HH:MM)</option>
        </select>
        ${c.type === "relative"
          ? `<input type="number" min="0" max="720" value="${c.offset_minutes ?? 10}" placeholder="Minuty po starcie" onchange="updateCue(${idx},${cIdx},'offset_minutes',Number(this.value))">`
          : `<input type="time" value="${esc(c.time || ev.start)}" onchange="updateCue(${idx},${cIdx},'time',this.value)">`
        }
        <input type="number" min="0" max="255" value="${c.preset}" title="Numer presetu" onchange="updateCue(${idx},${cIdx},'preset',Number(this.value))">
        <input type="text" value="${esc(c.label || "")}" placeholder="Opis (np. Kazanie)" onchange="updateCue(${idx},${cIdx},'label',this.value)">
        <button type="button" class="btn btn-sm btn-ghost" onclick="removeCue(${idx},${cIdx})">✕</button>
      </div>
    `).join("");

    return `
      <div class="event-card">
        <div class="event-grid">
          <label class="field">
            <span>Nazwa</span>
            <input type="text" value="${esc(ev.name)}" onchange="updateEvent(${idx},'name',this.value)">
          </label>
          <label class="field">
            <span>Dzień tygodnia</span>
            <select onchange="updateEvent(${idx},'weekday',this.value)">${dayOptions}</select>
          </label>
          <label class="field">
            <span>Start</span>
            <input type="time" value="${esc(ev.start)}" onchange="updateEvent(${idx},'start',this.value)">
          </label>
          <label class="field">
            <span>Koniec</span>
            <input type="time" value="${esc(ev.end)}" onchange="updateEvent(${idx},'end',this.value)">
          </label>
          <label class="field">
            <span>Preset start</span>
            <input type="number" min="0" max="255" value="${ev.preset}" onchange="updateEvent(${idx},'preset',Number(this.value))">
          </label>
          <div class="row-actions" style="padding-bottom:12px">
            <label class="checkbox-field" style="margin:0">
              <input type="checkbox" ${ev.enabled ? "checked" : ""} onchange="updateEvent(${idx},'enabled',this.checked)">
              <span>Aktywne</span>
            </label>
            <button type="button" class="btn btn-sm btn-danger" onclick="removeEvent(${idx})">Usuń</button>
          </div>
        </div>
        <div class="cues-box">
          <div class="card-head" style="margin-bottom:4px">
            <span class="muted"><strong>Zmiany presetów w trakcie transmisji (Cues):</strong></span>
            <button type="button" class="btn btn-sm btn-secondary" onclick="addCue(${idx})">+ Dodaj zmianę presetu</button>
          </div>
          ${cuesHtml || `<div class="muted">Brak dodatkowych zmian presetów.</div>`}
        </div>
      </div>
    `;
  }).join("");
}

window.updateEvent = (idx, field, val) => { currentSchedule.events[idx][field] = val; };
window.removeEvent = (idx) => { currentSchedule.events.splice(idx, 1); renderSchedule(); };
window.addCue = (idx) => {
  currentSchedule.events[idx].cues = currentSchedule.events[idx].cues || [];
  currentSchedule.events[idx].cues.push({ type: "relative", offset_minutes: 10, preset: 2, label: "" });
  renderSchedule();
};
window.updateCue = (idx, cIdx, field, val) => {
  const cue = currentSchedule.events[idx].cues[cIdx];
  cue[field] = val;
  if (field === "type") {
    if (val === "relative") {
      cue.offset_minutes = cue.offset_minutes ?? 10;
      delete cue.time;
    } else {
      cue.time = cue.time || currentSchedule.events[idx].start;
      delete cue.offset_minutes;
    }
    renderSchedule();
  }
};
window.removeCue = (idx, cIdx) => {
  currentSchedule.events[idx].cues.splice(cIdx, 1);
  renderSchedule();
};

document.getElementById("btnAddEvent").addEventListener("click", () => {
  currentSchedule.events.push({
    name: "Nowa transmisja",
    weekday: "sun",
    start: "12:00",
    end: "13:00",
    preset: 1,
    enabled: true,
    cues: [],
  });
  renderSchedule();
});

document.getElementById("btnSaveSchedule").addEventListener("click", async () => {
  try {
    currentSchedule = await api("/api/schedule", {
      method: "PUT",
      body: JSON.stringify(currentSchedule),
    });
    renderSchedule();
    showToast("Harmonogram zapisany i zsynchronizowany");
    refreshStatus();
    loadLogs();
  } catch (e) {
    showToast(e.message, "error");
  }
});

// PTZ CONTROLS
window.recallPreset = async (id) => {
  try {
    const r = await api(`/api/ptz/preset/${id}`, { method: "POST" });
    document.getElementById("ptzFeedback").textContent = `Wysłano: ${r.description}${r.dry_run ? " (DRY-RUN)" : ""}`;
    showToast(`Wywołano preset ${id}`);
    refreshStatus();
  } catch (e) {
    document.getElementById("ptzFeedback").textContent = `Błąd: ${e.message}`;
    showToast(e.message, "error");
  }
};

window.saveCameraPreset = async (id) => {
  if (!confirm(`Czy zapisać aktualną pozycję kamery jako Preset ${id}?`)) return;
  try {
    const r = await api(`/api/ptz/preset/${id}/set`, { method: "POST" });
    document.getElementById("ptzFeedback").textContent = `Zapisano: ${r.description}`;
    showToast(`Zapisano pozycję w presecie ${id}`);
  } catch (e) {
    showToast(e.message, "error");
  }
};

const ptzSpeed = document.getElementById("ptzSpeed");
ptzSpeed.addEventListener("input", () => {
  document.getElementById("ptzSpeedVal").textContent = ptzSpeed.value;
});

async function sendMove(direction) {
  const spd = Number(ptzSpeed.value);
  try {
    const r = await api("/api/ptz/move", {
      method: "POST",
      body: JSON.stringify({ direction, pan_speed: spd, tilt_speed: spd }),
    });
    document.getElementById("ptzFeedback").textContent = r.description;
  } catch (e) {
    document.getElementById("ptzFeedback").textContent = `Błąd: ${e.message}`;
    showToast(e.message, "error");
  }
}

document.querySelectorAll(".ptz-move").forEach((btn) => {
  const dir = btn.dataset.dir;
  btn.addEventListener("pointerdown", (e) => { e.preventDefault(); sendMove(dir); });
  btn.addEventListener("pointerup", () => sendMove("stop"));
  btn.addEventListener("pointerleave", (e) => { if (e.buttons) sendMove("stop"); });
});

document.getElementById("btnPtzStop").addEventListener("click", () => sendMove("stop"));
document.getElementById("btnPtzHome").addEventListener("click", async () => {
  try {
    const r = await api("/api/ptz/home", { method: "POST" });
    document.getElementById("ptzFeedback").textContent = r.description;
    showToast("Wysłano komendę HOME");
  } catch (e) { showToast(e.message, "error"); }
});

document.querySelectorAll(".ptz-zoom").forEach((btn) => {
  const act = btn.dataset.action;
  const sendZoom = async (action) => {
    try {
      const r = await api("/api/ptz/zoom", { method: "POST", body: JSON.stringify({ action, speed: 4 }) });
      document.getElementById("ptzFeedback").textContent = r.description;
    } catch (e) { showToast(e.message, "error"); }
  };
  btn.addEventListener("pointerdown", (e) => { e.preventDefault(); sendZoom(act); });
  btn.addEventListener("pointerup", () => sendZoom("stop"));
});

function renderPresetManager() {
  const el = document.getElementById("ptzPresetGrid");
  el.innerHTML = currentPresets.map((p, i) => `
    <div class="preset-row">
      <input type="number" min="0" max="255" value="${p.id}" onchange="currentPresets[${i}].id=Number(this.value)">
      <input type="text" value="${esc(p.name)}" onchange="currentPresets[${i}].name=this.value">
      <button type="button" class="btn btn-sm btn-primary" onclick="recallPreset(${p.id})">Wywołaj</button>
      <button type="button" class="btn btn-sm btn-secondary" onclick="saveCameraPreset(${p.id})">Zapisz kadr</button>
      <button type="button" class="btn btn-sm btn-ghost" onclick="currentPresets.splice(${i},1);renderPresetManager()">✕</button>
    </div>
  `).join("");
}

document.getElementById("btnAddPresetRow").addEventListener("click", () => {
  const nextId = currentPresets.length ? Math.max(...currentPresets.map((p) => p.id)) + 1 : 1;
  currentPresets.push({ id: nextId, name: `Preset ${nextId}` });
  renderPresetManager();
});

document.getElementById("btnSavePresets").addEventListener("click", async () => {
  try {
    currentConfig = await api("/api/config", {
      method: "PUT",
      body: JSON.stringify({ presets: currentPresets }),
    });
    currentPresets = currentConfig.presets || [];
    renderPresetManager();
    refreshStatus();
    showToast("Zapisano listę presetów");
  } catch (e) { showToast(e.message, "error"); }
});

// CONFIG FORM
async function loadConfig() {
  currentConfig = await api("/api/config");
  currentPresets = (currentConfig.presets || []).map((p) => ({ ...p }));
  renderPresetManager();

  const form = document.getElementById("configForm");
  for (const [k, v] of Object.entries(currentConfig)) {
    const input = form.elements.namedItem(k);
    if (!input) continue;
    if (input.type === "checkbox") {
      input.checked = Boolean(v);
    } else if (input.type !== "password") {
      input.value = v ?? "";
    }
  }
  form.elements.namedItem("youtube_stream_key").value = "";
  document.getElementById("streamKeyStatus").textContent = currentConfig.youtube_stream_key_set
    ? `(zapisany: ${currentConfig.youtube_stream_key_masked})`
    : "(brak)";
}

document.getElementById("configForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const payload = {
    camera_host: fd.get("camera_host"),
    camera_rtsp_url: fd.get("camera_rtsp_url"),
    rtsp_transport: fd.get("rtsp_transport"),
    camera_visca_port: Number(fd.get("camera_visca_port")),
    camera_visca_transport: fd.get("camera_visca_transport"),
    camera_visca_framing: fd.get("camera_visca_framing"),
    startup_preset: Number(fd.get("startup_preset")),
    idle_preset: Number(fd.get("idle_preset")),
    return_to_idle_preset: e.target.elements.namedItem("return_to_idle_preset").checked,
    youtube_rtmps_url: fd.get("youtube_rtmps_url"),
    video_mode: fd.get("video_mode"),
    audio_bitrate: fd.get("audio_bitrate"),
    stream_restart_seconds: Number(fd.get("stream_restart_seconds")),
    tz: fd.get("tz"),
    keep_awake_mode: fd.get("keep_awake_mode"),
    dry_run: e.target.elements.namedItem("dry_run").checked,
  };
  const newKey = String(fd.get("youtube_stream_key") || "").trim();
  if (newKey) payload.youtube_stream_key = newKey;

  try {
    await api("/api/config", { method: "PUT", body: JSON.stringify(payload) });
    await loadConfig();
    await refreshStatus();
    showToast("Konfiguracja zapisana");
  } catch (err) {
    showToast(err.message, "error");
  }
});

document.getElementById("btnClearKey").addEventListener("click", async () => {
  if (!confirm("Czy wyczyścić zapisany klucz streamu YouTube?")) return;
  try {
    await api("/api/config", { method: "PUT", body: JSON.stringify({ clear_stream_key: true }) });
    await loadConfig();
    await refreshStatus();
    showToast("Wyczyszczono klucz YouTube");
  } catch (err) { showToast(err.message, "error"); }
});

document.getElementById("btnProbeRtsp").addEventListener("click", async () => {
  const box = document.getElementById("probeResult");
  const url = document.getElementById("configForm").elements.namedItem("camera_rtsp_url").value;
  box.hidden = false;
  box.innerHTML = "Testowanie strumienia RTSP (do 10 s)...";
  try {
    const res = await api("/api/diagnostics/probe-rtsp", {
      method: "POST",
      body: JSON.stringify({ rtsp_url: url }),
    });
    if (!res.ok) {
      box.innerHTML = `<span class="err-text">Błąd: ${esc(res.error)}</span>`;
    } else {
      const v = res.video ? `${res.video.codec} ${res.video.width}x${res.video.height} (${res.video.fps})` : "BRAK";
      const a = res.audio ? `${res.audio.codec} ${res.audio.channels}ch ${res.audio.sample_rate}Hz` : "BRAK AUDIO!";
      box.innerHTML = `<div class="ok-text"><strong>Połączenie RTSP OK</strong></div><div>Wideo: ${esc(v)}</div><div class="${res.has_audio ? "ok-text" : "warn-text"}">Audio: ${esc(a)}</div>`;
    }
    loadLogs();
  } catch (err) {
    box.innerHTML = `<span class="err-text">Błąd: ${esc(err.message)}</span>`;
  }
});

document.getElementById("logCategoryFilter").addEventListener("change", loadLogs);
document.getElementById("btnClearLogs").addEventListener("click", async () => {
  await api("/api/logs/clear", { method: "POST" });
  loadLogs();
  showToast("Wyczyszczono dziennik zdarzeń");
});

async function init() {
  try {
    await loadConfig();
    currentSchedule = await api("/api/schedule");
    renderSchedule();
    await refreshStatus();
    await loadLogs();
  } catch (err) {
    showToast(`Błąd inicjalizacji: ${err.message}`, "error");
  }
  setInterval(refreshStatus, 5000);
  setInterval(loadLogs, 10000);
}

init();
