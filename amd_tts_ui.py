import os
import sys
import asyncio
import base64
import time
import traceback

# =======================
# PORTABLE INSTALLATION
# =======================

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

MODELS_DIR = os.path.join(BASE_DIR, "models")
TTS_CACHE_DIR = os.path.join(MODELS_DIR, "tts")
TORCH_CACHE_DIR = os.path.join(MODELS_DIR, "torch_cache")

os.makedirs(TTS_CACHE_DIR, exist_ok=True)
os.makedirs(TORCH_CACHE_DIR, exist_ok=True)

os.environ.setdefault("TTS_HOME", TTS_CACHE_DIR)
os.environ.setdefault("TORCH_HOME", TORCH_CACHE_DIR)
os.environ["MIOPEN_FIND_MODE"] = "FAST"

# =======================
# IMPORTS
# =======================

import torch
import soundfile as sf
import torchaudio

from aiohttp import web
import aiohttp_cors

# =======================
# SETTINGS
# =======================

HOST = "0.0.0.0"
PORT = 5010
MODEL = "tts_models/multilingual/multi-dataset/xtts_v2"

VOICE_PATH = os.path.join(BASE_DIR, "voice.wav")
OUTPUT_DIR = os.path.join(BASE_DIR, "output")
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Model status is exposed to the web interface.
MODEL_STATUS = "loading"  # loading / ready / error
MODEL_ERROR = None
GPU_NAME = None
tts = None

# Synthesis is strictly sequential: XTTS is not called concurrently.
tts_lock = asyncio.Lock()

# =======================
# ROCm COMPATIBILITY FIXES
# =======================

_original_torch_load = torch.load


def xtts_torch_load(*args, **kwargs):
    kwargs["weights_only"] = False
    return _original_torch_load(*args, **kwargs)


torch.load = xtts_torch_load


def load_audio_soundfile(filepath, target_sr):
    audio, sr = sf.read(filepath, dtype="float32")

    # Stereo -> mono
    if audio.ndim == 2:
        audio = audio.mean(axis=1)

    audio = torch.from_numpy(audio)

    # Resample
    if sr != target_sr:
        audio = torchaudio.functional.resample(audio, sr, target_sr)

    # XTTS expects [1, num_samples]
    return audio.unsqueeze(0)


# Replace the default loader used by XTTS.
import TTS.tts.models.xtts
TTS.tts.models.xtts.load_audio = load_audio_soundfile

from TTS.api import TTS

# =======================
# MODEL LOADING
# =======================


def load_model_sync():
    """Load XTTS in a worker thread so the web page can open meanwhile."""
    global tts, GPU_NAME

    print("PyTorch:", torch.__version__)
    print("ROCm:", torch.version.hip)
    print("CUDA/HIP доступен:", torch.cuda.is_available())

    if not torch.cuda.is_available():
        raise RuntimeError(
            "A compatible AMD GPU was not detected by PyTorch. "
            "Check the AMD driver and the installed PyTorch/ROCm build."
        )

    GPU_NAME = torch.cuda.get_device_name(0)
    print("GPU:", GPU_NAME)
    print("Папка моделей:", TTS_CACHE_DIR)
    print("Загрузка XTTS v2...")

    model = TTS(MODEL, gpu=False)
    model = model.to("cuda")
    tts = model

    print("Модель XTTS v2 загружена!")


async def load_model_background(app):
    global MODEL_STATUS, MODEL_ERROR

    try:
        MODEL_STATUS = "loading"
        await asyncio.to_thread(load_model_sync)
        MODEL_STATUS = "ready"
    except Exception as exc:
        MODEL_ERROR = str(exc)
        MODEL_STATUS = "error"
        print("\n❌ Ошибка загрузки модели:", exc)
        traceback.print_exc()


# =======================
# WEB INTERFACE
# =======================

INDEX_HTML = r'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#10131b">
  <title>AMD TTS Studio</title>
  <style>
    :root {
      color-scheme: dark;
      --bg: #0b0e14;
      --panel: rgba(22, 27, 38, .88);
      --panel-2: #171d29;
      --line: rgba(182, 197, 224, .12);
      --text: #eef2fb;
      --muted: #8f9aaf;
      --accent: #9b8cff;
      --accent-2: #6fdbd0;
      --danger: #ff7e8a;
      --success: #73dfb2;
      --radius: 22px;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0; min-height: 100vh; color: var(--text);
      font-family: Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
      background:
        radial-gradient(900px 500px at 8% -10%, rgba(120, 104, 255, .17), transparent 65%),
        radial-gradient(700px 420px at 100% 10%, rgba(69, 194, 184, .10), transparent 65%),
        var(--bg);
    }
    button, textarea, select { font: inherit; }
    .shell { width: min(1180px, calc(100% - 40px)); margin: 0 auto; padding: 30px 0 48px; }
    .topbar { display:flex; align-items:center; justify-content:space-between; gap:18px; margin-bottom:42px; }
    .brand { display:flex; align-items:center; gap:13px; }
    .brand-mark {
      width:44px; height:44px; border-radius:15px; display:grid; place-items:center;
      background: linear-gradient(145deg, rgba(155,140,255,.25), rgba(111,219,208,.13));
      border:1px solid rgba(169,160,255,.28); color:#c7bdff;
      box-shadow: 0 8px 30px rgba(116,99,255,.12);
    }
    .brand-mark svg { width:23px; height:23px; }
    .brand-name { font-size:15px; font-weight:750; letter-spacing:.04em; }
    .brand-sub { margin-top:3px; color:var(--muted); font-size:11px; letter-spacing:.12em; text-transform:uppercase; }
    .top-actions { display:flex; align-items:center; gap:10px; }
    .lang-toggle { min-width:44px; height:38px; padding:0 12px; border:1px solid var(--line); border-radius:12px; color:#dce4f2; background:rgba(23,29,41,.82); font-size:11px; font-weight:800; letter-spacing:.08em; cursor:pointer; transition:background .15s,border-color .15s; }
    .lang-toggle:hover { background:rgba(155,140,255,.12); border-color:rgba(155,140,255,.4); }
    .server-pill { display:flex; align-items:center; gap:9px; padding:10px 14px; border:1px solid var(--line); background:rgba(23,29,41,.72); border-radius:999px; color:#cbd4e5; font-size:12px; }
    .dot { width:8px; height:8px; border-radius:50%; background:#e6b86c; box-shadow:0 0 12px currentColor; }
    .dot.ready { background:var(--success); color:var(--success); }
    .dot.error { background:var(--danger); color:var(--danger); }
    .intro { margin-bottom:28px; }
    .eyebrow { color:#aaa0ff; font-size:11px; letter-spacing:.19em; text-transform:uppercase; font-weight:750; }
    h1 { margin:12px 0 9px; font-size:clamp(30px, 4vw, 43px); line-height:1.08; letter-spacing:-.045em; font-weight:760; }
    .intro p { margin:0; color:var(--muted); font-size:14px; line-height:1.65; max-width:630px; }
    .layout { display:grid; grid-template-columns:minmax(0, 1.45fr) minmax(290px, .8fr); gap:18px; align-items:start; }
    .panel { background:linear-gradient(150deg, rgba(25,31,44,.96), rgba(17,22,32,.95)); border:1px solid var(--line); border-radius:var(--radius); box-shadow:0 20px 70px rgba(0,0,0,.19); }
    .composer { padding:24px; }
    .panel-heading { display:flex; align-items:center; justify-content:space-between; gap:12px; margin-bottom:18px; }
    .panel-title { font-size:15px; font-weight:700; }
    .subtle { font-size:11px; color:var(--muted); }
    .textarea-wrap { position:relative; }
    textarea {
      display:block; width:100%; min-height:260px; resize:vertical; padding:18px 18px 42px;
      color:var(--text); background:#0e131c; border:1px solid rgba(177,190,216,.14); border-radius:16px;
      outline:none; line-height:1.7; font-size:14px; transition:border-color .2s, box-shadow .2s;
    }
    textarea:focus, select:focus { border-color:rgba(155,140,255,.72); box-shadow:0 0 0 3px rgba(155,140,255,.10); }
    textarea::placeholder { color:#677286; }
    .char-count { position:absolute; bottom:14px; right:16px; color:#6f7a8e; font-size:11px; pointer-events:none; }
    .controls { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-top:17px; }
    .field label { display:block; margin:0 0 8px 2px; color:var(--muted); font-size:11px; font-weight:650; letter-spacing:.04em; }
    select { width:100%; height:46px; padding:0 13px; color:#e8edf8; background:#111722; border:1px solid var(--line); border-radius:12px; outline:none; }
    .actions { display:flex; align-items:center; gap:12px; margin-top:20px; }
    .primary {
      min-height:48px; padding:0 20px; display:inline-flex; align-items:center; justify-content:center; gap:10px;
      color:#111321; font-weight:760; border:0; border-radius:13px; cursor:pointer;
      background:linear-gradient(110deg, #b5a9ff, #82ded4); box-shadow:0 9px 26px rgba(130,170,220,.15);
      transition:transform .15s, filter .15s, opacity .15s;
    }
    .primary:hover { transform:translateY(-1px); filter:brightness(1.06); }
    .primary:disabled { cursor:not-allowed; opacity:.46; transform:none; }
    .secondary { min-height:43px; padding:0 14px; color:#aab5c8; background:transparent; border:1px solid var(--line); border-radius:12px; cursor:pointer; }
    .secondary:hover { background:rgba(255,255,255,.035); color:var(--text); }
    .hint { margin-left:auto; color:#768196; font-size:11px; text-align:right; line-height:1.5; }
    .side { display:grid; gap:18px; }
    .status-card, .output-card { padding:21px; }
    .card-title { font-weight:700; font-size:14px; margin-bottom:17px; }
    .model-box { display:flex; align-items:center; gap:13px; padding:14px; border-radius:15px; background:rgba(12,17,26,.7); border:1px solid var(--line); }
    .model-icon { width:40px; height:40px; display:grid; place-items:center; flex:none; border-radius:13px; color:#b8adff; background:rgba(155,140,255,.13); }
    .model-icon svg { width:21px; height:21px; }
    .model-name { font-size:13px; font-weight:700; }
    .model-desc { font-size:11px; color:var(--muted); margin-top:4px; }
    .info-list { margin-top:17px; display:grid; gap:13px; }
    .info-row { display:flex; justify-content:space-between; gap:12px; font-size:12px; }
    .info-row span:first-child { color:var(--muted); }
    .info-row span:last-child { color:#dce4f2; text-align:right; overflow-wrap:anywhere; }
    .endpoint { margin-top:17px; padding:12px; border:1px solid var(--line); border-radius:12px; background:rgba(9,13,20,.55); }
    .endpoint-label { color:var(--muted); font-size:10px; text-transform:uppercase; letter-spacing:.1em; margin-bottom:7px; }
    .endpoint-line { display:flex; gap:8px; align-items:center; justify-content:space-between; }
    code { color:#b7e9e3; font-size:11px; overflow-wrap:anywhere; }
    .copy { flex:none; border:0; color:#a9b4c8; background:transparent; cursor:pointer; font-size:11px; padding:5px; }
    .output-empty { min-height:130px; display:flex; align-items:center; justify-content:center; flex-direction:column; gap:10px; border:1px dashed rgba(172,187,214,.18); border-radius:15px; color:#778297; text-align:center; font-size:12px; padding:20px; }
    .output-empty svg { width:28px; height:28px; opacity:.65; }
    audio { display:none; width:100%; height:42px; margin-top:8px; }
    .output-meta { display:none; margin-top:13px; padding-top:13px; border-top:1px solid var(--line); color:var(--muted); font-size:11px; }
    .error-text { display:none; margin-top:13px; color:#ff9ca6; font-size:12px; line-height:1.5; overflow-wrap:anywhere; }
    .notice { display:none; padding:12px 14px; margin-top:15px; border:1px solid rgba(255,126,138,.22); border-radius:12px; color:#ffabb3; background:rgba(255,126,138,.06); font-size:12px; line-height:1.5; }
    .footer { display:flex; justify-content:space-between; gap:15px; margin-top:22px; color:#667186; font-size:11px; }
    .spin { width:15px; height:15px; border:2px solid rgba(17,19,33,.25); border-top-color:#17192a; border-radius:50%; animation:spin .7s linear infinite; }
    @keyframes spin { to { transform:rotate(360deg); } }
    @media (max-width:850px) { .layout { grid-template-columns:1fr; } .side { grid-template-columns:1fr 1fr; } }
    @media (max-width:590px) { .shell { width:calc(100% - 24px); padding-top:18px; } .topbar { margin-bottom:30px; } .server-pill { font-size:0; padding:11px; } .server-pill .dot { margin:0; } .composer { padding:17px; } .side { grid-template-columns:1fr; } .controls { grid-template-columns:1fr; } .actions { flex-wrap:wrap; } .hint { width:100%; margin:0; text-align:left; } textarea { min-height:220px; } .footer { flex-direction:column; } .top-actions { gap:7px; } .lang-toggle { min-width:40px; height:36px; } }
  </style>
</head>
<body>
  <main class="shell">
    <header class="topbar">
      <div class="brand">
        <div class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h2l2.2-6 4.1 12 3.3-9 2.2 6H21"/></svg>
        </div>
        <div><div class="brand-name">AMD TTS STUDIO</div><div class="brand-sub" data-i18n="brandSub">Local voice synthesis</div></div>
      </div>
      <div class="top-actions">
        <button class="lang-toggle" id="langToggle" type="button" aria-label="Switch interface language">RU</button>
        <div class="server-pill"><span id="statusDot" class="dot"></span><span id="serverStatus">Connecting to server</span></div>
      </div>
    </header>

    <section class="intro">
      <div class="eyebrow">XTTS v2 · AMD GPU</div>
      <h1><span data-i18n="headline1">Turn text into</span><br><span data-i18n="headline2">natural-sounding speech.</span></h1>
      <p data-i18n="introText">Local voice synthesis using a voice sample. Your text is processed on this computer, and the generated audio can be played back instantly.</p>
    </section>

    <section class="layout">
      <div class="panel composer">
        <div class="panel-heading"><div class="panel-title" data-i18n="composerTitle">Text to speech</div><div class="subtle">XTTS v2</div></div>
        <div class="textarea-wrap">
          <textarea id="textInput" maxlength="10000" data-i18n-placeholder="textPlaceholder">Hello! This is a test speech generation. XTTS v2 is ready to use.</textarea>
          <div class="char-count"><span id="charCount">69</span> / 10,000</div>
        </div>
        <div class="controls">
          <div class="field"><label for="language" data-i18n="speechLanguage">SPEECH LANGUAGE</label>
            <select id="language">
              <option value="ru" selected>Russian</option><option value="en">English</option>
              <option value="de">German</option><option value="fr">French</option>
              <option value="es">Spanish</option><option value="it">Italian</option>
              <option value="pt">Portuguese</option><option value="pl">Polish</option>
              <option value="tr">Turkish</option><option value="nl">Dutch</option>
            </select>
          </div>
          <div class="field"><label data-i18n="voiceSample">VOICE SAMPLE</label><div id="voiceState" style="height:46px;display:flex;align-items:center;padding:0 13px;border:1px solid var(--line);border-radius:12px;background:#111722;color:#9aa7bb;font-size:12px;">Checking voice.wav…</div></div>
        </div>
        <div class="actions">
          <button class="primary" id="generateBtn" disabled><span id="buttonIcon">✦</span><span id="buttonText">Generate audio</span></button>
          <button class="secondary" id="clearBtn" type="button" data-i18n="clear">Clear</button>
          <div class="hint" data-i18n="generationHint">Generation is processed<br>one request at a time</div>
        </div>
        <div class="notice" id="notice"></div>
      </div>

      <aside class="side">
        <div class="panel status-card">
          <div class="card-title" data-i18n="systemStatus">System status</div>
          <div class="model-box">
            <div class="model-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"><rect x="4" y="4" width="16" height="16" rx="4"/><path d="M9 9h6v6H9zM9 1v3m6-3v3M9 20v3m6-3v3M1 9h3m-3 6h3m16-6h3m-3 6h3"/></svg></div>
            <div><div class="model-name">Coqui XTTS v2</div><div class="model-desc" id="modelState">Waiting for model initialization</div></div>
          </div>
          <div class="info-list">
            <div class="info-row"><span data-i18n="gpuLabel">Graphics processor</span><span id="gpuName">Detecting…</span></div>
            <div class="info-row"><span data-i18n="deviceLabel">Device</span><span>AMD / ROCm</span></div>
            <div class="info-row"><span data-i18n="serverLabel">Server</span><span>Port 5010</span></div>
          </div>
          <div class="endpoint"><div class="endpoint-label" data-i18n="apiAddress">API address</div><div class="endpoint-line"><code id="apiAddressValue">http://localhost:5010</code><button class="copy" id="copyBtn" type="button" data-i18n="copy">Copy</button></div></div>
        </div>

        <div class="panel output-card">
          <div class="panel-heading"><div class="card-title" style="margin:0" data-i18n="resultTitle">Output</div><div class="subtle" id="resultTag">No audio yet</div></div>
          <div class="output-empty" id="outputEmpty">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 10v4m4-7v10m4-14v18m4-13v8m4-11v14"/></svg>
            <span data-i18n="outputPlaceholder">Your generated audio will appear here.</span>
          </div>
          <audio id="audioPlayer" controls></audio>
          <div class="output-meta" id="outputMeta"></div>
          <div class="error-text" id="outputError"></div>
        </div>
      </aside>
    </section>

    <footer class="footer"><span>AMD TTS Studio · XTTS v2</span><span data-i18n="footerText">Local processing · No external API</span></footer>
  </main>

  <script>
    const $ = (id) => document.getElementById(id);
    const translations = {
      en: {
        brandSub:'Local voice synthesis', headline1:'Turn text into', headline2:'natural-sounding speech.',
        introText:'Local voice synthesis using a voice sample. Your text is processed on this computer, and the generated audio can be played back instantly.',
        composerTitle:'Text to speech', textPlaceholder:'Enter the text you want to turn into speech…', speechLanguage:'SPEECH LANGUAGE',
        voiceSample:'VOICE SAMPLE', voiceChecking:'Checking voice.wav…', generate:'Generate audio', generating:'Generating audio…', clear:'Clear',
        generationHint:'Generation is processed<br>one request at a time', systemStatus:'System status', modelWaiting:'Waiting for model initialization',
        modelLoading:'Loading model…', modelReady:'Model loaded and ready', modelError:'Model loading failed', modelUnavailable:'Server unavailable',
        gpuLabel:'Graphics processor', gpuUnknown:'Not detected', deviceLabel:'Device', serverLabel:'Server', apiAddress:'API ADDRESS', copy:'Copy', copied:'Copied',
        copyUnavailable:'Unavailable', resultTitle:'Output', noAudio:'No audio yet', outputPlaceholder:'Your generated audio will appear here.', footerText:'Local processing · No external API',
        connecting:'Connecting to server', serverLoading:'Loading XTTS v2', serverReady:'Server ready', serverError:'Model error', serverUnavailable:'Server unavailable',
        voiceFound:'voice.wav found', voiceMissing:'voice.wav not found', processing:'Processing', complete:'Ready', failed:'Failed',
        noText:'Please enter some text first.', resultMeta:'Language: {language} · Generation time: {seconds} s · WAV'
      },
      ru: {
        brandSub:'Локальный синтез речи', headline1:'Преобразуй текст', headline2:'в естественную речь.',
        introText:'Локальный синтез речи с использованием голосового образца. Текст обрабатывается на этом компьютере, а готовое аудио можно сразу прослушать.',
        composerTitle:'Текст для озвучивания', textPlaceholder:'Введите текст, который нужно озвучить…', speechLanguage:'ЯЗЫК ОЗВУЧИВАНИЯ',
        voiceSample:'ГОЛОСОВОЙ ОБРАЗЕЦ', voiceChecking:'Проверка voice.wav…', generate:'Создать аудио', generating:'Создаю аудио…', clear:'Очистить',
        generationHint:'Генерация выполняется<br>последовательно', systemStatus:'Состояние системы', modelWaiting:'Ожидание загрузки модели',
        modelLoading:'Загрузка модели…', modelReady:'Модель загружена и готова', modelError:'Ошибка загрузки модели', modelUnavailable:'Сервер недоступен',
        gpuLabel:'Графический процессор', gpuUnknown:'Не определён', deviceLabel:'Устройство', serverLabel:'Сервер', apiAddress:'АДРЕС API', copy:'Копировать', copied:'Скопировано',
        copyUnavailable:'Недоступно', resultTitle:'Результат', noAudio:'Нет аудио', outputPlaceholder:'Здесь появится готовая запись после синтеза.', footerText:'Локальная обработка · Без внешнего API',
        connecting:'Подключение к серверу', serverLoading:'Загрузка XTTS v2', serverReady:'Сервер готов', serverError:'Ошибка модели', serverUnavailable:'Нет связи с сервером',
        voiceFound:'Файл voice.wav найден', voiceMissing:'Файл voice.wav не найден', processing:'Обработка', complete:'Готово', failed:'Ошибка',
        noText:'Сначала введите текст.', resultMeta:'Язык: {language} · Время генерации: {seconds} с · WAV'
      }
    };

    let locale = localStorage.getItem('amd-tts-ui-language') || 'en';
    if (!translations[locale]) locale = 'en';
    let audioUrl = null;
    let ready = false;
    let serverStateKey = 'connecting';
    let modelStateKey = 'modelWaiting';
    let voiceStateKey = 'voiceChecking';
    let resultStateKey = 'noAudio';
    let isGenerating = false;
    let lastResult = null;

    function t(key) { return translations[locale][key] || translations.en[key] || key; }

    function updateRuntimeText() {
      $('serverStatus').textContent = t(serverStateKey);
      $('modelState').textContent = t(modelStateKey);
      $('voiceState').textContent = t(voiceStateKey);
      $('resultTag').textContent = t(resultStateKey);
      $('buttonText').textContent = t(isGenerating ? 'generating' : 'generate');
      if (lastResult) {
        const languageName = $('language').selectedOptions[0].textContent;
        $('outputMeta').textContent = t('resultMeta')
          .replace('{language}', languageName)
          .replace('{seconds}', Number(lastResult.elapsed).toLocaleString(locale === 'ru' ? 'ru-RU' : 'en-US', {minimumFractionDigits:1, maximumFractionDigits:1}));
      }
    }

    function applyLocale() {
      document.documentElement.lang = locale;
      document.querySelectorAll('[data-i18n]').forEach((element) => {
        const key = element.dataset.i18n;
        if (key === 'generationHint') element.innerHTML = t(key);
        else element.textContent = t(key);
      });
      document.querySelectorAll('[data-i18n-placeholder]').forEach((element) => {
        element.placeholder = t(element.dataset.i18nPlaceholder);
      });
      $('langToggle').textContent = locale === 'en' ? 'RU' : 'EN';
      $('langToggle').setAttribute('aria-label', locale === 'en' ? 'Switch interface to Russian' : 'Switch interface to English');
      syncTextCount();
      updateRuntimeText();
    }

    $('langToggle').addEventListener('click', () => {
      locale = locale === 'en' ? 'ru' : 'en';
      localStorage.setItem('amd-tts-ui-language', locale);
      applyLocale();
    });

    function setServerState(stateKey, dotState) {
      serverStateKey = stateKey;
      $('statusDot').className = 'dot' + (dotState === 'ready' ? ' ready' : dotState === 'error' ? ' error' : '');
      updateRuntimeText();
    }

    function syncTextCount() {
      $('charCount').textContent = $('textInput').value.length.toLocaleString(locale === 'ru' ? 'ru-RU' : 'en-US');
    }
    $('textInput').addEventListener('input', syncTextCount);
    $('language').addEventListener('change', updateRuntimeText);

    async function refreshHealth() {
      try {
        const response = await fetch('/health', {cache:'no-store'});
        const data = await response.json();
        $('gpuName').textContent = data.gpu || t('gpuUnknown');
        voiceStateKey = data.voice_exists ? 'voiceFound' : 'voiceMissing';
        $('voiceState').style.color = data.voice_exists ? '#83dfb5' : '#ff9ca6';
        $('apiAddressValue').textContent = location.origin;

        if (data.model_status === 'ready') {
          ready = true;
          modelStateKey = 'modelReady';
          $('generateBtn').disabled = false;
          setServerState('serverReady', 'ready');
          $('notice').style.display = 'none';
        } else if (data.model_status === 'error') {
          ready = false;
          modelStateKey = 'modelError';
          $('generateBtn').disabled = true;
          setServerState('serverError', 'error');
          $('notice').textContent = data.error || 'The model could not be loaded. Check the server console for details.';
          $('notice').style.display = 'block';
        } else {
          ready = false;
          modelStateKey = 'modelLoading';
          $('generateBtn').disabled = true;
          setServerState('serverLoading', 'loading');
        }
        updateRuntimeText();
      } catch (error) {
        ready = false;
        $('generateBtn').disabled = true;
        modelStateKey = 'modelUnavailable';
        setServerState('serverUnavailable', 'error');
      }
    }

    $('generateBtn').addEventListener('click', async () => {
      const text = $('textInput').value.trim();
      if (!text || !ready) {
        if (!text) {
          $('outputError').textContent = t('noText');
          $('outputError').style.display = 'block';
        }
        return;
      }

      isGenerating = true;
      $('generateBtn').disabled = true;
      $('buttonIcon').innerHTML = '<span class="spin"></span>';
      updateRuntimeText();
      $('outputError').style.display = 'none';
      $('notice').style.display = 'none';
      resultStateKey = 'processing';
      updateRuntimeText();

      try {
        const response = await fetch('/synthesize', {
          method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({text, language:$('language').value})
        });
        const data = await response.json();
        if (!response.ok || data.error) throw new Error(data.error || `HTTP ${response.status}`);

        const binary = atob(data.audio_base64);
        const bytes = new Uint8Array(binary.length);
        for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
        const blob = new Blob([bytes], {type:'audio/wav'});
        if (audioUrl) URL.revokeObjectURL(audioUrl);
        audioUrl = URL.createObjectURL(blob);
        $('audioPlayer').src = audioUrl;
        $('audioPlayer').style.display = 'block';
        $('outputEmpty').style.display = 'none';
        lastResult = {elapsed: Number(data.elapsed_seconds || 0)};
        $('outputMeta').style.display = 'block';
        resultStateKey = 'complete';
        updateRuntimeText();
        $('audioPlayer').play().catch(() => {});
      } catch (error) {
        resultStateKey = 'failed';
        updateRuntimeText();
        $('outputError').textContent = error.message;
        $('outputError').style.display = 'block';
      } finally {
        isGenerating = false;
        $('generateBtn').disabled = !ready;
        $('buttonIcon').textContent = '✦';
        updateRuntimeText();
      }
    });

    $('clearBtn').addEventListener('click', () => {
      $('textInput').value = '';
      syncTextCount();
      $('textInput').focus();
    });

    $('copyBtn').addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(location.origin);
        $('copyBtn').textContent = t('copied');
        setTimeout(() => $('copyBtn').textContent = t('copy'), 1400);
      } catch (_) { $('copyBtn').textContent = t('copyUnavailable'); }
    });

    applyLocale();
    refreshHealth();
    setInterval(refreshHealth, 2500);
  </script>
</body>
</html>'''


async def index_handler(request):
    return web.Response(text=INDEX_HTML, content_type="text/html", charset="utf-8")


# =======================
# HTTP API
# =======================

async def synthesize_handler(request):
    global tts

    if MODEL_STATUS != "ready" or tts is None:
        return web.json_response(
            {"error": "The model is still loading or failed to start."},
            status=503
        )

    if not os.path.exists(VOICE_PATH):
        return web.json_response(
            {"error": f"Voice sample file not found: {VOICE_PATH}"},
            status=500
        )

    try:
        data = await request.json()
    except (ValueError, web.HTTPException):
        return web.json_response({"error": "Invalid JSON request."}, status=400)

    text = (data.get("text") or "").strip()
    language = (data.get("language") or "ru").strip().lower()

    if not text:
        return web.json_response({"error": "Please enter text to synthesize."}, status=400)
    if len(text) > 10000:
        return web.json_response({"error": "Text exceeds the 10,000 character limit."}, status=413)

    output_path = os.path.join(OUTPUT_DIR, f"tts_{time.time_ns()}.wav")
    started_at = time.perf_counter()
    loop = asyncio.get_running_loop()

    def generate():
        tts.tts_to_file(
            text=text,
            speaker_wav=VOICE_PATH,
            language=language,
            file_path=output_path
        )

    try:
        async with tts_lock:
            await loop.run_in_executor(None, generate)

        with open(output_path, "rb") as audio_file:
            audio_bytes = audio_file.read()

        audio_b64 = base64.b64encode(audio_bytes).decode("ascii")
        elapsed = time.perf_counter() - started_at

        return web.json_response({
            "status": "ok",
            "audio_base64": audio_b64,
            "elapsed_seconds": round(elapsed, 2),
            "language": language
        })

    except Exception as exc:
        print(f"❌ Ошибка синтеза: {exc}")
        traceback.print_exc()
        return web.json_response({"error": str(exc)}, status=500)

    finally:
        try:
            if os.path.exists(output_path):
                os.remove(output_path)
        except OSError:
            pass


async def health_handler(request):
    return web.json_response({
        # Keep status="ok" when ready for compatibility with existing clients.
        "status": "ok" if MODEL_STATUS == "ready" else MODEL_STATUS,
        "model_status": MODEL_STATUS,
        "gpu": GPU_NAME,
        "model": MODEL,
        "voice_exists": os.path.isfile(VOICE_PATH),
        "torch": torch.__version__,
        "rocm": getattr(torch.version, "hip", None),
        "error": MODEL_ERROR
    })


# =======================
# SERVER STARTUP
# =======================

async def on_startup(app):
    app["model_loading_task"] = asyncio.create_task(load_model_background(app))


async def on_cleanup(app):
    task = app.get("model_loading_task")
    if task and not task.done():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


def main():
    app = web.Application(client_max_size=128 * 1024)
    app.router.add_get("/", index_handler)
    app.router.add_post("/synthesize", synthesize_handler)
    app.router.add_get("/health", health_handler)

    # The frontend is served from this server. Wildcard CORS remains enabled
    # for clients such as a separate local application calling the API.
    cors = aiohttp_cors.setup(
        app,
        defaults={
            "*": aiohttp_cors.ResourceOptions(
                allow_credentials=False,
                expose_headers="*",
                allow_headers="*",
                allow_methods=["GET", "POST", "OPTIONS"]
            )
        }
    )
    for route in list(app.router.routes()):
        cors.add(route)

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)

    print("=" * 60)
    print(f"🌐 AMD TTS Studio: http://127.0.0.1:{PORT}")
    print(f"API: http://127.0.0.1:{PORT}/synthesize")
    print(f"Голосовой образец: {VOICE_PATH}")
    print(f"Папка моделей: {TTS_CACHE_DIR}")
    print("Для доступа с другого устройства используйте LAN-IP этого ПК.")
    print("=" * 60)

    web.run_app(app, host=HOST, port=PORT)


if __name__ == "__main__":
    main()
