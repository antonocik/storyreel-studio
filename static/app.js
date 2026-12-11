const $ = (id) => document.getElementById(id);
const state = { options: null, story: null, style: "period-drama", jobId: null, poll: null };

const PREMISES = [
  "Gadis yatim dirampas warisannya, lalu kembali sebagai pedagang kaya untuk membalas budi keluarga yang menolongnya.",
  "Nelayan miskin menemukan gua berlian, tetapi setiap kekayaan menuntut satu pengorbanan.",
  "Putri yang dibuang lahir kembali di keluarga petani dan menuntut keadilan bagi ibunya.",
  "Tukang masak desa diangkat jadi kepala rumah tangga bangsawan, lalu difitnah meracuni tuannya.",
  "Anak yatim diasuh keluarga miskin, dan kebijaksanaannya menyelamatkan seluruh desa dari kelaparan.",
];

const STYLE_SWATCH = {
  "period-drama": "linear-gradient(135deg,#5c3c20,#a8743e,#e0b873)",
  "rural-china": "linear-gradient(135deg,#1c2a22,#3c5442,#a89860)",
  "modern-thriller": "linear-gradient(135deg,#0a1018,#183848,#c47a2c)",
  "fantasy": "linear-gradient(135deg,#0e0c16,#2c223e,#966c4a)",
  "watercolor": "linear-gradient(135deg,#f6eee2,#c4b096,#788476)",
  "cinematic-realism": "linear-gradient(135deg,#1a1c1e,#4a5058,#c4b296)",
  "noir-bw": "linear-gradient(135deg,#0a0a0c,#2a2a2e,#d0d0d0)",
  "neon-scifi": "linear-gradient(135deg,#04060f,#1c2860,#2ee0ff)",
};

function toast(message, ms = 3200) {
  const el = $("toast");
  el.textContent = message;
  el.classList.add("show");
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove("show"), ms);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || data.detail || `HTTP ${res.status}`);
  return data;
}

/* ------------------------------------------------------------------ options */
async function loadOptions() {
  state.options = await api("/api/options");
  const { options } = state;

  $("language").innerHTML = options.languages
    .map((l) => `<option value="${l.code}" data-voice="${l.voice}">${l.label}</option>`)
    .join("");
  $("aspect").innerHTML = options.aspects
    .map((a) => `<option value="${a.id}">${a.label}</option>`)
    .join("");
  $("voice").innerHTML = options.voices
    .map((v) => `<option value="${v.id}">${v.label}</option>`)
    .join("");

  $("styleGrid").innerHTML = options.styles
    .map((s) => `<button type="button" class="style-card${s.id === state.style ? " active" : ""}" data-style="${s.id}">
        <i style="background:${STYLE_SWATCH[s.id] || "linear-gradient(135deg,#5c3c20,#e0b873)"}"></i>${s.label}</button>`)
    .join("");
  $("styleGrid").addEventListener("click", (event) => {
    const card = event.target.closest(".style-card");
    if (!card) return;
    state.style = card.dataset.style;
    document.querySelectorAll(".style-card").forEach((c) => c.classList.toggle("active", c === card));
  });

  $("premiseChips").innerHTML = PREMISES
    .map((p) => `<button type="button" class="chip">${p.slice(0, 46)}…</button>`).join("");
  $("premiseChips").addEventListener("click", (event) => {
    const chip = event.target.closest(".chip");
    if (chip) $("premise").value = PREMISES[[...$("premiseChips").children].indexOf(chip)];
  });

  $("language").addEventListener("change", () => {
    const voice = $("language").selectedOptions[0].dataset.voice;
    if (voice) $("voice").value = voice;
  });

  const p = options.providers;
  const NAMES = { freellm: "FreeLLMAPI", gemini: "Gemini", groq: "Groq", ollama: "Ollama",
    procedural: "prosedural", offline: "offline", auto: "otomatis" };
  const name = (slug) => NAMES[slug] || slug;
  const llmLabel = [name(p.llm_active || p.llm), p.llm_model].filter(Boolean).join(" · ");
  const imageLabel = [name(p.image), p.image === "freellm" ? "" : p.image_model]
    .filter(Boolean).join(" · ");
  const llmTitle = p.llm_state === "key"
    ? `Kunci ${name(p.llm)} ditolak. Salin ulang unified key dari dasbor router ke FREELLM_API_KEY.`
    : p.llm_state === "down"
      ? `Router ${name(p.llm)} tidak menjawab di ${p.llm_base || "alamat yang diset"}. Jalankan routernya lalu muat ulang.`
      : `Naskah: ${p.llm}${p.llm_model ? ` (${p.llm_model})` : ""}${p.llm_fallback ? ` · fallback ${p.llm_fallback}` : ""}`;
  const imageWarn = p.image === "freellm" && p.llm_state !== "ok";
  const imageTitle = imageWarn
    ? `Router ${name(p.image)} sedang bermasalah; babak akan memakai latar sinematik lokal.`
    : `Gambar: ${p.image}${p.image_model ? ` (${p.image_model})` : ""}`;
  $("providerBadges").innerHTML = [
    `<span class="badge${p.llm_ready === false ? " warn" : ""}" title="${llmTitle}">Naskah <b>${llmLabel}</b></span>`,
    `<span class="badge${imageWarn ? " warn" : ""}" title="${imageTitle}">Gambar <b>${imageLabel}</b></span>`,
    `<span class="badge">Suara <b>edge-tts</b></span>`,
    `<span class="badge">Render <b>ffmpeg</b></span>`,
  ].join("");

  const aiOption = document.querySelector('#imageMode option[value="ai"]');
  if (aiOption) {
    aiOption.textContent = {
      freellm: "Gambar AI · FreeLLMAPI (router)",
      gemini: `${p.image_model || "Gemini"} · ±10 detik per babak`,
    }[p.image] || "AI image · butuh FREELLM_API_KEY atau GEMINI_API_KEY";
  }
  const note = $("imageNote");
  if (note) {
    note.textContent = {
      freellm: "Lewat router FreeLLMAPI; babak yang ditolak router memakai latar sinematik.",
      gemini: "Lewat Gemini image; babak yang ditolak memakai latar sinematik.",
      procedural: "Semua babak memakai latar sinematik lokal, tanpa jaringan.",
    }[p.image] || note.textContent;
  }
}

/* ------------------------------------------------------------------ sliders */
function bindSliders() {
  const scenes = $("scenes"), words = $("words");
  const fill = (input) => {
    const pct = ((input.value - input.min) / (input.max - input.min)) * 100;
    input.style.setProperty("--fill", `${pct}%`);
  };
  const sync = () => {
    $("scenesValue").textContent = scenes.value;
    $("wordsValue").textContent = words.value;
    const minutes = (scenes.value * words.value) / 155 + 0.25;
    $("durationEstimate").textContent = `≈ ${minutes.toFixed(1)} menit video`;
    fill(scenes);
    fill(words);
  };
  scenes.addEventListener("input", sync);
  words.addEventListener("input", sync);
  sync();
}

/* --------------------------------------------------------------- reference */
const reference = { data: null };

async function analyzeReference() {
  const url = $("refUrl").value.trim();
  if (!url) {
    toast("Tempel tautan YouTube dulu.");
    $("refUrl").focus();
    return;
  }
  const btn = $("btnRef");
  btn.disabled = true;
  btn.textContent = "Membaca…";
  $("refOut").hidden = false;
  $("refOut").textContent = "yt-dlp sedang membaca metadata dan babak…";
  $("btnRefApply").hidden = true;
  try {
    const data = await api("/api/reference", { method: "POST", body: JSON.stringify({ url }) });
    reference.data = data;
    const bp = data.blueprint;
    $("refOut").innerHTML =
      `<b>${data.title}</b> · ${data.channel || "?"} · ${data.duration_label} · ` +
      `${bp.chapters} babak × ${bp.minutes_per_chapter} menit · ± ${bp.words_per_chapter} kata/babak`;
    $("btnRefApply").hidden = false;
  } catch (err) {
    reference.data = null;
    $("refOut").textContent = err.message;
  } finally {
    btn.disabled = false;
    btn.textContent = "Analisa";
  }
}

function applyReference() {
  if (!reference.data) return;
  const bp = reference.data.blueprint;
  const scenes = Math.min(40, Math.max(2, bp.chapters));
  // our scenes run about a sixth of a recap chapter; keep the ratio, not the raw length
  const words = Math.min(320, Math.max(60, Math.round(bp.words_per_chapter / 60) * 10));
  $("scenes").value = scenes;
  $("scenes").dispatchEvent(new Event("input"));
  $("words").value = words;
  $("words").dispatchEvent(new Event("input"));
  toast(`Struktur ${scenes} babak dipakai (${words} kata/babak).`);
}

function bindReference() {
  $("btnRef").addEventListener("click", analyzeReference);
  $("btnRefApply").addEventListener("click", applyReference);
  $("refUrl").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      analyzeReference();
    }
  });
}

/* ------------------------------------------------------------------ script */
function brief() {
  return {
    premise: $("premise").value.trim(),
    language: $("language").value,
    genre: $("genre").value,
    tone: $("tone").value,
    scenes: Number($("scenes").value),
    words_per_scene: Number($("words").value),
    style: state.style,
    outline: (reference.data?.chapters || []).map((c) => c.title),
  };
}

async function generateScript() {
  const payload = brief();
  if (payload.premise.length < 12) {
    toast("Tulis premis cerita minimal satu kalimat.");
    return;
  }
  const btn = $("btnScript");
  btn.disabled = true;
  btn.textContent = "Menulis…";
  $("formHint").textContent = "Model sedang menyusun babak, karakter, dan hook… (bisa 20–60 detik)";
  try {
    state.story = await api("/api/script", { method: "POST", body: JSON.stringify(payload) });
    renderStory();
    toast("Naskah siap. Sunting bila perlu, lalu render.");
  } catch (err) {
    toast(`Gagal menulis naskah: ${err.message}`, 6000);
  } finally {
    btn.disabled = false;
    btn.textContent = "Tulis naskah dulu";
    $("formHint").textContent = "Tip: tulis naskah dulu, sunting babak yang kurang pas, lalu render.";
  }
}

function renderStory() {
  const story = state.story;
  $("emptyState").classList.add("hidden");
  $("storyBlock").classList.remove("hidden");
  $("storyTitle").value = story.title || "";
  $("storyLogline").value = story.logline || "";
  const words = story.scenes.reduce((sum, s) => sum + s.narration.split(/\s+/).length, 0);
  $("storyStats").textContent =
    `${story.scenes.length} babak · ${words} kata · ±${(words / 155).toFixed(1)} menit narasi`;

  $("sceneList").innerHTML = story.scenes.map((scene, i) => `
    <div class="scene" data-index="${i}">
      <div class="scene-head">
        <span class="scene-no">${String(i + 1).padStart(2, "0")}</span>
        <input class="scene-heading" value="${escapeAttr(scene.heading)}" />
        <button class="icon-btn" data-remove="${i}" title="Hapus babak">✕</button>
      </div>
      <div class="row">
        <textarea class="scene-narration" rows="4">${escapeHtml(scene.narration)}</textarea>
      </div>
      <div class="words">${scene.narration.split(/\s+/).filter(Boolean).length} kata</div>
      <details class="scene-details">
        <summary>Prompt visual</summary>
        <textarea class="scene-prompt" rows="2">${escapeHtml(scene.image_prompt || "")}</textarea>
      </details>
    </div>`).join("");

  $("sceneList").oninput = syncStoryFromDom;
  $("sceneList").onclick = (event) => {
    const btn = event.target.closest("[data-remove]");
    if (!btn) return;
    state.story.scenes.splice(Number(btn.dataset.remove), 1);
    renderStory();
  };
}

function syncStoryFromDom() {
  const scenes = [...document.querySelectorAll(".scene")];
  state.story.scenes = scenes.map((el) => ({
    heading: el.querySelector(".scene-heading").value,
    narration: el.querySelector(".scene-narration").value,
    image_prompt: el.querySelector(".scene-prompt").value,
  }));
  state.story.title = $("storyTitle").value;
  state.story.logline = $("storyLogline").value;
}

const escapeHtml = (s = "") => s.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
const escapeAttr = (s = "") => escapeHtml(String(s)).replace(/"/g, "&quot;");

/* ------------------------------------------------------------------ render */
async function rerunJob(jobId) {
  try {
    const { job_id } = await api(`/api/jobs/${jobId}/rerun`, { method: "POST" });
    state.jobId = job_id;
    toast("Render ulang dimulai.");
    showProgress();
    pollJob(job_id);
    loadHistory();
  } catch (err) {
    toast(`Gagal mengulang render: ${err.message}`);
  }
}

async function startRender(useStory) {
  const payload = {
    ...brief(),
    language_label: $("language").selectedOptions[0].textContent,
    aspect: $("aspect").value,
    voice: $("voice").value,
    rate: $("rate").value,
    image_mode: $("imageMode").value,
    burn_subtitles: $("burnSubs").checked,
    highlight_words: $("highlightWords").checked && $("burnSubs").checked,
    script_text: $("scriptText").value,
  };
  if (useStory) {
    syncStoryFromDom();
    payload.story = state.story;
    payload.language = state.story.language || payload.language;
  } else if (!payload.premise && !payload.script_text.trim()) {
    toast("Isi premis cerita atau tempel naskah dulu.");
    return;
  }

  document.querySelectorAll("#btnRender, #btnRenderStory").forEach((b) => (b.disabled = true));
  try {
    const { job_id } = await api("/api/jobs", { method: "POST", body: JSON.stringify(payload) });
    state.jobId = job_id;
    showProgress();
    pollJob(job_id);
  } catch (err) {
    toast(`Gagal memulai render: ${err.message}`, 6000);
    document.querySelectorAll("#btnRender, #btnRenderStory").forEach((b) => (b.disabled = false));
  }
}

function showProgress() {
  $("emptyState").classList.add("hidden");
  $("resultBlock").classList.add("hidden");
  $("progressBlock").classList.remove("hidden");
  $("progressFill").style.width = "0%";
  $("progressPct").textContent = "0%";
  $("progressStage").textContent = "menyiapkan";
  $("progressMsg").textContent = "Menyiapkan mesin render…";
  $("btnCancel").classList.remove("hidden");
  document.querySelectorAll("#steps li").forEach((li) => li.className = "");
}

const STAGE_ORDER = ["script", "art", "voice", "scenes", "mix", "done"];

function paintProgress(job) {
  $("progressFill").style.width = `${job.progress}%`;
  $("progressPct").textContent = `${Math.round(job.progress)}%`;
  $("progressStage").textContent = job.stage;
  $("progressMsg").textContent = job.message || "";
  const live = job.status === "running" || job.status === "queued";
  $("btnCancel").classList.toggle("hidden", !live);
  $("btnCancel").disabled = Boolean(job.cancelling);
  const current = STAGE_ORDER.indexOf(job.stage);
  document.querySelectorAll("#steps li").forEach((li) => {
    const idx = STAGE_ORDER.indexOf(li.dataset.stage);
    li.className = idx < current || job.status === "done" ? "done" : idx === current ? "active" : "";
  });
}

function pollJob(jobId) {
  clearInterval(state.poll);
  const tick = async () => {
    try {
      const job = await api(`/api/jobs/${jobId}`);
      paintProgress(job);
      if (job.status === "done") {
        clearInterval(state.poll);
        $("btnCancel").classList.add("hidden");
        showResult(job);
        document.querySelectorAll("#btnRender, #btnRenderStory").forEach((b) => (b.disabled = false));
        toast("Video selesai dirender 🎬");
        loadHistory();
      } else if (job.status === "cancelled") {
        clearInterval(state.poll);
        $("progressMsg").textContent = "Produksi dihentikan.";
        $("btnCancel").classList.add("hidden");
        document.querySelectorAll("#btnRender, #btnRenderStory").forEach((b) => (b.disabled = false));
        toast("Render dihentikan.");
        loadHistory();
      } else if (job.status === "error") {
        clearInterval(state.poll);
        $("btnCancel").classList.add("hidden");
        $("progressMsg").textContent = job.error || "Render gagal.";
        document.querySelectorAll("#btnRender, #btnRenderStory").forEach((b) => (b.disabled = false));
        toast(`Render gagal: ${job.error || "lihat pesan"}`, 8000);
        loadHistory();
      }
    } catch (err) {
      clearInterval(state.poll);
      toast(`Koneksi terputus: ${err.message}`);
    }
  };
  tick();
  state.poll = setInterval(tick, 2000);
}

async function showResult(job) {
  $("progressBlock").classList.add("hidden");
  $("resultBlock").classList.remove("hidden");
  const stats = job.stats || {};
  $("statDuration").textContent = stats.duration ? `${(stats.duration / 60).toFixed(1)}m` : "–";
  $("statSize").textContent = stats.size_mb ? `${stats.size_mb} MB` : "–";
  $("statRes").textContent = stats.resolution || "–";
  $("statScenes").textContent = stats.scenes || "–";

  const base = `/files/${job.id}`;
  $("player").src = `${base}/video.mp4`;
  $("btnDownload").href = `/api/jobs/${job.id}/download`;
  $("btnSrt").href = `${base}/subtitles.srt`;
  $("btnThumb").href = `${base}/thumbnail.jpg`;
  $("btnBundle").href = `/api/jobs/${job.id}/bundle`;
  $("thumbPreview").src = `${base}/thumbnail.jpg`;
  $("thumbPreview").classList.remove("hidden");

  try {
    const text = await fetch(`${base}/description.txt`).then((r) => r.text());
    $("description").value = text;
  } catch {
    $("description").value = "";
  }
}

function adoptConfig(job) {
  const cfg = job.config || {};
  if (cfg.style) {
    state.style = cfg.style;
    document.querySelectorAll(".style-card")
      .forEach((card) => card.classList.toggle("active", card.dataset.style === cfg.style));
  }
  if (cfg.aspect) $("aspect").value = cfg.aspect;
  if (cfg.voice) $("voice").value = cfg.voice;
  if (cfg.image_mode) $("imageMode").value = cfg.image_mode;
  if (job.story && job.story.scenes?.length) {
    state.story = job.story;
    renderStory();
    $("btnRender").textContent = "Buat ulang video";
  }
}

/* ------------------------------------------------------------------ history */
async function loadHistory() {
  try {
    const jobs = await api("/api/jobs");
    $("jobList").innerHTML = jobs.map((job) => `
      <li><button class="job-row ${job.status}" data-job="${job.id}">
        <i class="dot"></i>
        <span>${escapeHtml(job.title || job.message || job.id)}</span>
        <em>${job.status === "done" ? `${Math.round((job.stats?.duration || 0) / 60)}m` : job.status}</em>
      </button><button class="job-del" data-rerun="${job.id}" title="Render ulang dengan setelan ini">↻</button><button class="job-del" data-del="${job.id}" title="Hapus render">×</button></li>`).join("");
    $("jobList").onclick = (event) => {
      const del = event.target.closest("[data-del]");
      if (del) {
        event.stopPropagation();
        removeJob(del.dataset.del);
        return;
      }
      const rerun = event.target.closest("[data-rerun]");
      if (rerun) {
        event.stopPropagation();
        rerunJob(rerun.dataset.rerun);
        return;
      }
      const row = event.target.closest("[data-job]");
      if (!row) return;
      state.jobId = row.dataset.job;
      const job = jobs.find((j) => j.id === state.jobId);
      if (!job) return;
      api(`/api/jobs/${job.id}`).then((full) => {
        adoptConfig(full);
        showProgress();
        paintProgress(full);
        if (full.status === "done") showResult(full);
        if (full.status === "running") pollJob(full.id);
      });
    };
  } catch { /* history is optional */ }
}

/* ------------------------------------------------------------------ init */
async function init() {
  await loadOptions();
  bindSliders();
  bindReference();

  $("btnScript").onclick = generateScript;
  $("btnRender").onclick = () => startRender(Boolean(state.story));
  $("btnRenderStory").onclick = () => startRender(true);
  $("btnRegen").onclick = generateScript;
  $("btnCancel").onclick = cancelJob;
  $("burnSubs").onchange = () => {
    $("highlightWords").disabled = !$("burnSubs").checked;
  };
  $("btnAddScene").onclick = () => {
    syncStoryFromDom();
    const n = state.story.scenes.length + 1;
    state.story.scenes.push({ heading: `Chapter ${n} · Babak baru`, narration: "", image_prompt: "" });
    renderStory();
  };
  $("btnCopy").onclick = async () => {
    await navigator.clipboard.writeText($("description").value);
    toast("Deskripsi disalin.");
  };

  await loadHistory();
  const running = (await api("/api/jobs").catch(() => []))[0];
  if (running && running.status === "running") {
    state.jobId = running.id;
    showProgress();
    pollJob(running.id);
  }
}

init();

async function removeJob(jobId) {
  try {
    const res = await api(`/api/jobs/${jobId}`, { method: "DELETE" });
    if (res.cancelling) {
      toast("Menghentikan render…");
      if (state.jobId === jobId) pollJob(jobId);
    } else {
      toast("Render dihapus.");
    }
    loadHistory();
  } catch (err) {
    toast(`Gagal menghapus: ${err.message}`);
  }
}

async function cancelJob() {
  if (!state.jobId) return;
  $("btnCancel").disabled = true;
  try {
    await api(`/api/jobs/${state.jobId}`, { method: "DELETE" });
    toast("Menghentikan render…");
  } catch (err) {
    $("btnCancel").disabled = false;
    toast(`Gagal menghentikan: ${err.message}`);
  }
}
