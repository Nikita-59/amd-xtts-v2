import os
import importlib.metadata as _im
from PyInstaller.utils.hooks import collect_all, copy_metadata

datas = []
binaries = []
hiddenimports = []


def add_package(pkg):
    global datas, binaries, hiddenimports
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
    except Exception as e:
        print(f"[spec] ⚠️ collect_all('{pkg}') не удался: {e}")
        return
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden


def add_metadata(dist):
    global datas
    try:
        datas += copy_metadata(dist)
    except Exception:
        print(f"[spec] метаданные '{dist}' не найдены, пропускаю")


for pkg in (
    "TTS",
    "torch",
    "torchaudio",
    "soundfile",
    "_soundfile_data",   # здесь лежит сама libsndfile.dll
    "scipy",
    "trainer",
    "gruut",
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
    "sudachipy",         # было "SudachiPy": имя модуля пишется строчными
    "g2pkk",
    "jieba",
    "aiohttp_cors",
):
    add_package(pkg)

# =======================
# ROCm: все дистрибутивы "rocm*" и их реальные модули
# =======================
rocm_dist_names = []
rocm_module_names = set()
for _dist in _im.distributions():
    _name = (_dist.metadata.get("Name") or "").strip()
    if not _name.lower().startswith("rocm"):
        continue
    rocm_dist_names.append(_name)
    _top_level = _dist.read_text("top_level.txt")
    if _top_level:
        rocm_module_names.update(
            line.strip() for line in _top_level.splitlines() if line.strip()
        )
    else:
        rocm_module_names.add(_name.replace("-", "_"))

print(f"[spec] rocm-дистрибутивы: {rocm_dist_names}")
print(f"[spec] rocm-модули: {sorted(rocm_module_names)}")

for pkg in sorted(rocm_module_names):
    add_package(pkg)

# =======================
# Метаданные для importlib.metadata.version(...)
# Отсутствующие пакеты просто пропускаются.
# =======================
for dist in rocm_dist_names + [
    "torch",
    "torchaudio",
    "TTS",               # оригинальный Coqui TTS
    "coqui-tts",         # форк idiap
    "coqui-tts-trainer",
    "trainer",
    "transformers",
    "tokenizers",
]:
    add_metadata(dist)


a = Analysis(
    ["amd_tts_ui.py"],
    pathex=[SPECPATH],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[
        os.path.join(SPECPATH, "rthook_disable_typeguard.py"),
        os.path.join(SPECPATH, "rthook_torch_rocm_fix.py"),
    ],
    excludes=["nltk"],   # не нужен скрипту, тянет проблемный scipy.stats на старте
    noarchive=False,
)

pyz = PYZ(a.pure)

_icon = os.path.join(SPECPATH, "icon.ico")

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AmdTtsServer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,           # UPX часто ломает бинарники torch/ROCm
    console=True,
    icon=_icon if os.path.isfile(_icon) else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="AmdTtsServer",
)
