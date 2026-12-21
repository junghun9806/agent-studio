"""Language is request-scoped. CLI calls and workers use STUDIO_LANG."""
from contextvars import ContextVar
import os

language = ContextVar("language", default=None)


def korean():
    return (language.get() or os.environ.get("STUDIO_LANG", "en")) == "ko"


def tr(en, ko):
    return ko if korean() else en
