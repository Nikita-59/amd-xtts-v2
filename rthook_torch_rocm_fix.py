# rthook_torch_rocm_fix.py
#
# PyInstaller runtime hook - выполняется ДО основного скрипта.
#
# ДВЕ ЗАДАЧИ:
#
# 1) Переносим сюда установку TTS_HOME/TORCH_HOME/MIOPEN_FIND_MODE (то же
#    самое, что делает amd_tts_server.py в самом начале), потому что этот
#    хук импортирует torch РАНЬШЕ основного скрипта (см. пункт 2) - если не
#    выставить эти переменные окружения здесь, torch на момент ПЕРВОГО
#    импорта (внутри этого хука) уже определит свои дефолтные пути кэша, и
#    более поздняя установка переменных окружения в самом скрипте ни на что
#    не повлияет (torch уже будет закэширован в sys.modules).
#
# 2) ГЛАВНОЕ: torch использует "ленивую" подгрузку подмодулей
#    (torch/__init__.py: def __getattr__(name): ... importlib.import_module).
#    Библиотека transformers (используется внутри XTTS через GPT2) делает
#    безобидную проверку `hasattr(torch, "_dynamo")` - но САМА эта проверка
#    запускает попытку импортировать всю подсистему torch.compile/dynamo,
#    которая утягивает torch._numpy._ufuncs - а там генерация функций через
#    `for name, ... in ...: vars()[name] = ...` на уровне модуля падает с
#    NameError в frozen-сборке (тот же класс бага, что был у scipy).
#    torch._dynamo и без того плохо совместим с PyInstaller - он сам активно
#    использует inspect.getsource() для анализа байткода (та же природа
#    проблемы, что была с typeguard/inflect), поэтому чинить его "по-настоящему"
#    бессмысленно - для обычного инференса (без torch.compile) он не нужен.
#
#    hasattr() ловит только AttributeError, а NameError пробивает насквозь -
#    поэтому подменяем torch.__getattr__ так, чтобы запрос "_dynamo" (и
#    смежных JIT-подсистем) сразу и чисто отдавал AttributeError, не пытаясь
#    реально импортировать сломанную цепочку.
import os
import sys

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(sys.executable)
    MODELS_DIR = os.path.join(BASE_DIR, "models")
    os.makedirs(os.path.join(MODELS_DIR, "tts"), exist_ok=True)
    os.makedirs(os.path.join(MODELS_DIR, "torch_cache"), exist_ok=True)
    os.environ.setdefault("TTS_HOME", os.path.join(MODELS_DIR, "tts"))
    os.environ.setdefault("TORCH_HOME", os.path.join(MODELS_DIR, "torch_cache"))
    os.environ.setdefault("MIOPEN_FIND_MODE", "FAST")

    try:
        import torch

        _original_torch_getattr = torch.__getattr__

        # Подсистемы torch, завязанные на JIT-компиляцию (torch.compile) и
        # активно использующие inspect.getsource() - не нужны для обычного
        # инференса и плохо совместимы с frozen-сборкой
        _BLOCKED_LAZY_SUBMODULES = {"_dynamo", "_inductor", "_export"}

        def _patched_torch_getattr(name):
            if name in _BLOCKED_LAZY_SUBMODULES:
                raise AttributeError(
                    f"torch.{name} отключён в этой сборке рантайм-хуком "
                    f"(не поддерживается в frozen-приложении)"
                )
            return _original_torch_getattr(name)

        torch.__getattr__ = _patched_torch_getattr
    except Exception:
        # Если что-то пошло не так при попытке патча - не мешаем основному
        # скрипту хотя бы попытаться стартовать самому
        pass
