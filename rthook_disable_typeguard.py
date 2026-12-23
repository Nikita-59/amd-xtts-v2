# rthook_disable_typeguard.py
#
# PyInstaller runtime hook - выполняется ДО импорта основного скрипта, пока ещё
# ничего из TTS/inflect не загружено.
#
# ПРОБЛЕМА: inflect (зависимость TTS -> tts.utils.text.english.number_norm)
# при импорте применяет декоратор @typechecked из библиотеки typeguard.
# Начиная с typeguard 3.x/4.x проверка типов реализована через инструментацию
# байткода на основе ИСХОДНОГО КОДА функции (inspect.getsource). В собранном
# PyInstaller-приложении рядом нет .py файлов с исходниками - только
# скомпилированные модули - поэтому inspect.getsource кидает
# "OSError: could not get source code", и весь импорт TTS падает ещё до
# старта сервера.
#
# РЕШЕНИЕ: подменяем typeguard.typechecked на no-op decorator ТОЛЬКО когда
# приложение запущено как frozen exe (sys.frozen). При обычном запуске
# `python script.py` из исходников (sys.frozen отсутствует) typeguard
# работает как обычно - это чисто dev-time safety net от inflect, на
# функциональность программы (озвучку, нормализацию чисел) отключение
# проверки типов никак не влияет.
import sys

if getattr(sys, "frozen", False):
    try:
        import typeguard

        def _typeguard_noop_typechecked(*args, **kwargs):
            # Поддерживаем оба варианта вызова:
            #   @typechecked
            #   def f(...): ...
            # и
            #   @typechecked(...)
            #   def f(...): ...
            if len(args) == 1 and callable(args[0]) and not kwargs:
                return args[0]

            def _decorator(func_or_class):
                return func_or_class

            return _decorator

        # Патчим во всех местах, откуда inflect и другие пакеты могут
        # импортировать typechecked (сам модуль + внутренний _decorators)
        typeguard.typechecked = _typeguard_noop_typechecked
        if hasattr(typeguard, "_decorators"):
            typeguard._decorators.typechecked = _typeguard_noop_typechecked
    except Exception:
        # Если typeguard вообще не установлен или структура модуля другая -
        # просто продолжаем, ничего не ломаем
        pass
