/* GhostTone AI – streaming frontend (FIXED duration display) */
const els = {
  form: document.getElementById('cloneForm'),
  dropzone: document.getElementById('dropzone'),
  fileInput: document.getElementById('fileInput'),
  dzTitle: document.getElementById('dzTitle'),
  dzSub: document.getElementById('dzSub'),
  samplePreview: document.getElementById('samplePreview'),
  recordBtn: document.getElementById('recordBtn'),
  recordLabel: document.getElementById('recordLabel'),
  recordTimer: document.getElementById('recordTimer'),
  textInput: document.getElementById('textInput'),
  languageSelect: document.getElementById('languageSelect'),
  charCount: document.getElementById('charCount'),
  generateBtn: document.getElementById('generateBtn'),
  emptyState: document.getElementById('emptyState'),
  loadingState: document.getElementById('loadingState'),
  successState: document.getElementById('successState'),
  errorState: document.getElementById('errorState'),
  loadingMsg: document.getElementById('loadingMsg'),
  loadingSub: document.getElementById('loadingSub'),
  resultAudio: document.getElementById('resultAudio'),
  downloadLink: document.getElementById('downloadLink'),
  resultMetaTime: document.getElementById('resultMetaTime'),
  errorMsg: document.getElementById('errorMsg'),
  statusDot: document.getElementById('statusDot'),
  statusText: document.getElementById('statusText'),
};

let audioFile = null;
let mediaRecorder = null;
let mediaChunks = [];
let recordTimerInt = null;
let recordStart = 0;
let MIN_SEC = 6;
let MAX_SEC = 30;

// Track download URL for proper duration reading
let currentDownloadUrl = null;

async function init() {
  await Promise.all([loadLanguages(), pollHealth()]);
  setInterval(pollHealth, 8000);
}

async function loadLanguages() {
  const names = {
    en: 'English', es: 'Spanish', fr: 'French', de: 'German', it: 'Italian',
    pt: 'Portuguese', pl: 'Polish', tr: 'Turkish', ru: 'Russian', nl: 'Dutch',
    cs: 'Czech', ar: 'Arabic', 'zh-cn': 'Chinese', ja: 'Japanese',
    hu: 'Hungarian', ko: 'Korean', hi: 'Hindi',
  };
  try {
    const res = await fetch('/api/languages');
    const data = await res.json();
    if (data.min_seconds) MIN_SEC = data.min_seconds;
    if (data.max_seconds) MAX_SEC = data.max_seconds;
    els.languageSelect.innerHTML = '';
    data.languages.forEach(code => {
      const opt = document.createElement('option');
      opt.value = code;
      opt.textContent = `${names[code] || code.toUpperCase()}  ·  ${code}`;
      if (code === 'en') opt.selected = true;
      els.languageSelect.appendChild(opt);
    });
  } catch (e) {
    console.error('language load failed', e);
  }
}

async function pollHealth() {
  try {
    const res = await fetch('/api/health');
    const data = await res.json();
    const s = data.model || {};
    els.statusDot.className = 'dot';
    if (s.state === 'ready') {
      els.statusDot.classList.add('ready');
      els.statusText.textContent = 'engine ready';
    } else if (s.state === 'loading' || s.state === 'pending') {
      els.statusDot.classList.add('loading');
      els.statusText.textContent = 'engine warming…';
    } else {
      els.statusDot.classList.add('error');
      els.statusText.textContent = 'engine offline';
    }
  } catch (e) {
    els.statusDot.className = 'dot error';
    els.statusText.textContent = 'engine unreachable';
  }
}

// -------------------------- file picker --------------------------
els.dropzone.addEventListener('click', () => els.fileInput.click());
els.dropzone.addEventListener('dragover', e => {
  e.preventDefault();
  els.dropzone.classList.add('active');
});
els.dropzone.addEventListener('dragleave', () => els.dropzone.classList.remove('active'));
els.dropzone.addEventListener('drop', e => {
  e.preventDefault();
  els.dropzone.classList.remove('active');
  if (e.dataTransfer.files.length) handleFile(e.dataTransfer.files[0]);
});
els.fileInput.addEventListener('change', e => {
  if (e.target.files.length) handleFile(e.target.files[0]);
});

function getAudioDuration(file) {
  return new Promise(resolve => {
    const a = document.createElement('audio');
    a.preload = 'metadata';
    a.src = URL.createObjectURL(file);
    a.onloadedmetadata = () => resolve(isFinite(a.duration) ? a.duration : null);
    a.onerror = () => resolve(null);
  });
}

async function handleFile(file) {
  if (!file.type.startsWith('audio/') && !/\.(wav|mp3|ogg|flac|m4a|webm|oga)$/i.test(file.name)) {
    showError('Please choose an audio file (WAV, MP3, OGG, FLAC, M4A).');
    return;
  }
  const dur = await getAudioDuration(file);
  audioFile = file;
  els.dzTitle.textContent = file.name;
  if (dur && dur < MIN_SEC) {
    els.dzSub.textContent = `⚠ Only ${dur.toFixed(1)}s — please use at least ${MIN_SEC}s`;
    els.dropzone.classList.remove('filled');
    els.dropzone.classList.add('short');
  } else {
    const meta = dur ? `${dur.toFixed(1)}s · ready` : `${(file.size / 1024).toFixed(1)} KB · ready`;
    els.dzSub.textContent = meta;
    els.dropzone.classList.remove('short');
    els.dropzone.classList.add('filled');
  }
  els.samplePreview.src = URL.createObjectURL(file);
  els.samplePreview.hidden = false;
  updateButton();
}

// -------------------------- mic recorder --------------------------
els.recordBtn.addEventListener('click', async () => {
  if (mediaRecorder && mediaRecorder.state === 'recording') {
    mediaRecorder.stop();
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    mediaChunks = [];
    const mime = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : '';
    mediaRecorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);

    mediaRecorder.ondataavailable = e => { if (e.data.size) mediaChunks.push(e.data); };
    mediaRecorder.onstop = () => {
      clearInterval(recordTimerInt);
      els.recordBtn.classList.remove('recording');
      els.recordLabel.textContent = 'Record from mic (8 s)';
      stream.getTracks().forEach(t => t.stop());
      const blob = new Blob(mediaChunks, { type: mediaRecorder.mimeType || 'audio/webm' });
      const file = new File([blob], 'mic-sample.webm', { type: blob.type });
      handleFile(file);
    };
    mediaRecorder.start();
    recordStart = Date.now();
    els.recordBtn.classList.add('recording');
    els.recordLabel.textContent = 'Stop recording';
    recordTimerInt = setInterval(() => {
      const s = Math.floor((Date.now() - recordStart) / 1000);
      els.recordTimer.textContent = `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
      if (s >= MAX_SEC) mediaRecorder.stop();
    }, 250);
  } catch (e) {
    showError('Microphone access denied or unavailable.');
  }
});

// -------------------------- text/textarea --------------------------
els.textInput.addEventListener('input', () => {
  els.charCount.textContent = els.textInput.value.length;
  updateButton();
});

function updateButton() {
  els.generateBtn.disabled = !(audioFile && els.textInput.value.trim());
}

// Helper: Format duration as M:SS or H:MM:SS
function formatDuration(seconds) {
  if (!isFinite(seconds) || seconds < 0) return '—';
  const s = Math.floor(seconds);
  const mins = Math.floor(s / 60);
  const secs = s % 60;
  if (mins < 60) {
    return `${mins}:${String(secs).padStart(2, '0')}`;
  }
  const hrs = Math.floor(mins / 60);
  const remainMins = mins % 60;
  return `${hrs}:${String(remainMins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

// Helper: Get true audio duration from download URL (proper WAV with correct headers)
function getTrueDuration(url) {
  return new Promise(resolve => {
    const audio = new Audio();
    audio.preload = 'metadata';
    audio.src = url;
    audio.onloadedmetadata = () => {
      // Check if duration is valid (not the streaming placeholder value)
      if (isFinite(audio.duration) && audio.duration < 86400) { // Less than 24 hours = valid
        resolve(audio.duration);
      } else {
        resolve(null);
      }
    };
    audio.onerror = () => resolve(null);
    // Timeout fallback
    setTimeout(() => resolve(null), 5000);
  });
}

// -------------------------- submit (prepare + stream) --------------------------
els.form.addEventListener('submit', async e => {
  e.preventDefault();
  if (!audioFile || !els.textInput.value.trim()) return;

  showLoading('Analyzing speaker…', 'Computing speaker embedding from your sample');
  els.generateBtn.classList.add('working');
  els.generateBtn.disabled = true;
  const labelEl = els.generateBtn.querySelector('.primary-label');
  const oldLabel = labelEl.textContent;
  labelEl.textContent = 'Generating…';

  const fd = new FormData();
  fd.append('text', els.textInput.value);
  fd.append('language', els.languageSelect.value);
  fd.append('sample', audioFile, audioFile.name);

  const tStart = Date.now();
  const elapsedTimer = setInterval(() => {
    const s = Math.floor((Date.now() - tStart) / 1000);
    els.loadingSub.textContent = `${els.loadingState.dataset.phase || 'Working'} · ${s}s elapsed`;
  }, 1000);

  try {
    els.loadingState.dataset.phase = 'Preparing speaker';
    const prep = await fetch('/api/prepare', { method: 'POST', body: fd });
    if (!prep.ok) {
      const err = await prep.json().catch(() => ({ detail: 'Unknown error' }));
      throw new Error(err.detail || `HTTP ${prep.status}`);
    }
    const job = await prep.json();

    els.loadingMsg.textContent = 'Streaming voice…';
    els.loadingState.dataset.phase = 'Synthesizing on CPU';

    // Store download URL for duration fix
    currentDownloadUrl = job.download_url;

    // Hand off to the <audio> element directly. Browser streams the WAV in.
    els.resultAudio.src = job.stream_url;
    els.downloadLink.href = job.download_url;
    els.downloadLink.download = `ghosttone-${job.job_id}.wav`;

    let firstPlayAt = null;
    
    const onPlaying = () => {
      if (firstPlayAt) return;
      firstPlayAt = (Date.now() - tStart) / 1000;
      hideAll();
      els.resultMetaTime.textContent = `first audio in ${firstPlayAt.toFixed(1)}s · streaming`;
      els.successState.hidden = false;
    };
    
    const onEnded = async () => {
      const total = (Date.now() - tStart) / 1000;
      
      // FIXED: Get true duration from the download URL (which has proper WAV headers)
      let trueDuration = null;
      if (currentDownloadUrl) {
        trueDuration = await getTrueDuration(currentDownloadUrl);
      }
      
      // Also try to get duration from the result audio element after switching source
      if (!trueDuration && currentDownloadUrl) {
        // Switch to download URL for proper duration/scrubbing
        els.resultAudio.src = currentDownloadUrl;
        await new Promise(resolve => {
          els.resultAudio.onloadedmetadata = () => {
            if (isFinite(els.resultAudio.duration) && els.resultAudio.duration < 86400) {
              trueDuration = els.resultAudio.duration;
            }
            resolve();
          };
          els.resultAudio.onerror = resolve;
          setTimeout(resolve, 2000);
        });
      }
      
      // Display duration info
      const durationText = trueDuration ? formatDuration(trueDuration) : '—';
      if (firstPlayAt) {
        els.resultMetaTime.textContent = `duration: ${durationText} · generated in ${total.toFixed(1)}s`;
      } else {
        els.resultMetaTime.textContent = `duration: ${durationText} · total ${total.toFixed(1)}s`;
      }
    };
    
    const onErr = () => showError('Audio stream failed. Please try again.');

    els.resultAudio.addEventListener('playing', onPlaying, { once: true });
    els.resultAudio.addEventListener('ended', onEnded, { once: true });
    els.resultAudio.addEventListener('error', onErr, { once: true });

    try { await els.resultAudio.play(); } catch (_) { /* autoplay denied — user clicks play */ }
  } catch (err) {
    showError(err.message || 'Generation failed.');
  } finally {
    clearInterval(elapsedTimer);
    els.generateBtn.classList.remove('working');
    labelEl.textContent = oldLabel;
    updateButton();
  }
});

function hideAll() {
  els.emptyState.hidden = true;
  els.loadingState.hidden = true;
  els.successState.hidden = true;
  els.errorState.hidden = true;
}
function showLoading(msg, sub) {
  hideAll();
  els.loadingMsg.textContent = msg;
  els.loadingSub.textContent = sub;
  els.loadingState.hidden = false;
}
function showError(msg) {
  hideAll();
  els.errorMsg.textContent = msg;
  els.errorState.hidden = false;
}

init();
