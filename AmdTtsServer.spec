# -*- mode: python ; coding: utf-8 -*-
#
# Сборка: pyinstaller AmdTtsServer.spec
# Результат: dist/AmdTtsServer/AmdTtsServer.exe (--onedir)
#
# Скрипт: amd_tts_server.py - синтез речи (XTTS v2 через Coqui TTS) на
# AMD GPU через ROCm-сборку torch. Сочетает в себе оба набора фиксов, с
# которыми мы уже разбирались по отдельности:
#   - TTS/Coqui-специфичные (как в Ophris.spec): trainer/gruut/языковые
#     пакеты фонемизации + typeguard-хак для inflect
#   - ROCm-специфичные (как в Whisper.spec): динамический сбор всех
#     rocm-* пакетов + исключение nltk (баг scipy при "урезанных" докстрингах)
#
# ЕСЛИ ИМЯ ФАЙЛА СКРИПТА ДРУГОЕ - поправьте строку Analysis([...]) ниже.
#
# ВАЖНО ПРО voice.wav: скрипт ищет "voice.wav" как ОТНОСИТЕЛЬНЫЙ путь (от
# текущей рабочей директории на момент запуска), а не рядом с exe через
# sys.executable, как это сделано в Ophris.py. Для большинства случаев (запуск
# двойным щелчком из папки с exe) это одно и то же, но если планируете
# запускать exe из ярлыка/планировщика с другой "рабочей папкой" - положите
# voice.wav именно в ту директорию, откуда реально стартует процесс, либо
# заранее поправьте код скрипта на BASE_DIR-подход, как в Ophris.py.

import sys
import importlib.metadata as _im
from PyInstaller.utils.hooks import collect_all, copy_metadata

block_cipher = None

datas = []
binaries = []
hiddenimports = []

# =======================
# TTS / Coqui-специфичные зависимости (см. Ophris.spec) - нужны для загрузки
# и работы XTTS v2 (многоязычная фонемизация тянет кучу вспомогательных
# пакетов под конкретные языки)
# =======================
for pkg in (
    "TTS",
    "torch",
    "torchaudio",   # скрипт явно делает `import torchaudio` - своя нативная часть,
                     # НЕ входит в collect_all("torch")
    "soundfile",    # явный `import soundfile as sf` - обёртка над libsndfile
                     # (нативная .dll/.so, которую PyInstaller может не найти сам)
    "scipy",        # TTS.tts.utils.helpers импортирует scipy.stats напрямую.
                     # Без явного collect_all автоматический хук иногда не
                     # подтягивает ВСЕ скомпилированные .pyd-подмодули scipy
                     # (scipy._continuous_distns и т.п.), из-за чего некоторые
                     # классы распределений не регистрируются, и код scipy,
                     # рассчитанный на "хотя бы одну итерацию" по списку
                     # распределений, падает с NameError на необъявленной
                     # переменной ("obj") - это симптом неполной сборки scipy,
                     # а не баг именно в вашем коде
    "trainer",      # зависимость Coqui TTS - trainer/VERSION
    "gruut",        # используется TTS для фонемизации текста - gruut/VERSION
    "gruut_lang_en",
    "gruut_lang_de",
    "gruut_lang_es",
    "gruut_lang_fr",
    "bangla",
    "bnnumerizer",
    "bnunicodenormalizer",
    "jamo",
    "hangul_romanize",
    "pypinyin",
    "SudachiPy",
    "g2pkk",
    "jieba",
    "aiohttp_cors",
):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden

hiddenimports += ["aiohttp_cors"]

# =======================
# ROCm (AMD GPU): torch здесь - сборка "+rocmsdk", безусловно дёргающая
# rocm_sdk.initialize_process() прямо на "import torch". Как и в Whisper.spec,
# динамически находим ВСЕ pip-дистрибутивы с именем на "rocm" и подтягиваем
# их РЕАЛЬНЫЕ модули через top_level.txt (PyPI-имя не всегда совпадает с
# именем модуля - классический случай "rocm" -> "rocm_sdk").
# =======================
rocm_dist_names = []
rocm_module_names = set()
for _dist in _im.distributions():
    _name = (_dist.metadata.get("Name") or "").strip()
    if _name.lower().startswith("rocm"):
        rocm_dist_names.append(_name)
        try:
            _top_level = _dist.read_text("top_level.txt")
        except Exception:
            _top_level = None
        if _top_level:
            for _line in _top_level.strip().splitlines():
                _line = _line.strip()
                if _line:
                    rocm_module_names.add(_line)
        else:
            rocm_module_names.add(_name.replace("-", "_"))

print(f"[spec] Найдены rocm-дистрибутивы: {rocm_dist_names}")
print(f"[spec] Их модули для импорта: {sorted(rocm_module_names)}")

for pkg in rocm_module_names:
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
        datas += pkg_datas
        binaries += pkg_binaries
        hiddenimports += pkg_hidden
    except Exception as e:
        print(f"[spec] ⚠️ collect_all('{pkg}') не удался: {e}")

for _name in rocm_dist_names:
    try:
        datas += copy_metadata(_name)
    except Exception:
        pass

# =======================
# COPY_METADATA - на случай importlib.metadata.version(...) внутри
# torch/torchaudio (та же природа проблемы, что была с cryptography)
# =======================
for pkg in ("torch", "torchaudio"):
    try:
        datas += copy_metadata(pkg)
    except Exception:
        pass

a = Analysis(
    ["amd_tts_server.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    # rthook_disable_typeguard.py - см. подробный комментарий в самом файле:
    # без него падает "OSError: could not get source code" при импорте
    # inflect (зависимость TTS), т.к. в frozen-сборке нет исходников для
    # inspect.getsource, которым пользуется typeguard 4.x
    runtime_hooks=["rthook_disable_typeguard.py", "rthook_torch_rocm_fix.py"],
    # nltk установлен в venv, но НЕ используется этим скриптом - без
    # исключения PyInstaller случайно подхватывает его вместе с runtime-хуком
    # pyi_rth_nltk, который на старте тянет scipy.stats и падает на известном
    # баге scipy (NameError: name 'obj' is not defined)
    excludes=["nltk"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AmdTtsServer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,       # UPX часто ломает бинарники torch/ROCm - не включайте
    console=True,    # видно все print()-логи и трейсбеки при падении
    icon="icon.ico",
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AmdTtsServer",
)
