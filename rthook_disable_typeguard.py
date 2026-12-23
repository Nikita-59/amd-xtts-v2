import sys

if getattr(sys, "frozen", False):
    try:
        import typeguard

        def _typeguard_noop_typechecked(*args, **kwargs):
            if len(args) == 1 and callable(args[0]) and not kwargs:
                return args[0]

            def _decorator(func_or_class):
                return func_or_class

            return _decorator

        typeguard.typechecked = _typeguard_noop_typechecked
        if hasattr(typeguard, "_decorators"):
            typeguard._decorators.typechecked = _typeguard_noop_typechecked
    except Exception:
        pass
