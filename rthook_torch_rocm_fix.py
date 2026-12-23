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
        pass
