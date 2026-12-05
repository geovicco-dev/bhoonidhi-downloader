"""Library-safe logging.

``get_logger`` only returns a namespaced logger. Importing this package
does not attach a stream handler and does not touch the root logger, so a
notebook or a job stays quiet until it asks for output.

``configure_logging`` is that request. The CLI calls it once at startup.
A script calls it when it wants ``rich``, ``plain``, or ``json`` records.
It only ever configures the ``bhoonidhi`` logger.
"""

from __future__ import annotations

import json
import logging
import os
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

from rich.console import Console
from rich.highlighter import ReprHighlighter
from rich.logging import RichHandler
from rich.theme import Theme

CUSTOM_THEME = Theme(
    {
        "info": "cyan",
        "warning": "yellow",
        "error": "bold red",
        "success": "bold green",
        "progress": "blue",
        "highlight": "bold yellow",
        "dim": "dim white",
        "operation": "bold cyan",
        "filename": "yellow",
        "path": "dim blue",
    }
)

_PACKAGE = "bhoonidhi"
_MODES = ("rich", "plain", "json")
_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

# The Rich Live spinner and a log handler must not write the same row.
# While a Live display is bound, emitters suspend it for the duration of
# one record.
_live: ContextVar[Any] = ContextVar("bhoonidhi_live", default=None)
_console: Console | None = None

_package_logger = logging.getLogger(_PACKAGE)
if not any(isinstance(h, logging.NullHandler) for h in _package_logger.handlers):
    _package_logger.addHandler(logging.NullHandler())
_package_logger.propagate = False


def get_console() -> Console:
    """The shared console the CLI spinner and the rich log handler both use."""
    global _console
    if _console is None:
        _console = Console(
            theme=CUSTOM_THEME,
            highlighter=ReprHighlighter(),
            force_terminal=True,
            legacy_windows=False,
            log_time=True,
            log_path=True,
            log_time_format="[%H:%M:%S]",
            color_system="truecolor",
        )
    return _console


class CustomRichHandler(RichHandler):
    """RichHandler that colours warnings and errors. Kept for callers that
    already subclass or name this handler.
    """

    def __init__(self, *args, console: Console | None = None, **kwargs):
        super().__init__(
            *args,
            console=console or get_console(),
            markup=True,
            rich_tracebacks=True,
            show_time=True,
            show_level=False,
            show_path=True,
            enable_link_path=False,
            **kwargs,
        )

    def emit(self, record: logging.LogRecord) -> None:
        live = _live.get()
        if live is not None and getattr(live, "is_started", False):
            live.stop()
            try:
                super().emit(record)
            finally:
                live.start()
        else:
            super().emit(record)

    def format(self, record: logging.LogRecord) -> str:
        if record.levelname == "WARNING":
            record.msg = f"[warning]⚠️ {record.msg}[/warning]"
        elif record.levelname == "ERROR":
            record.msg = f"[error]❌ {record.msg}[/error]"
        elif "✓" in str(record.msg):
            record.msg = f"[success]{record.msg}[/success]"
        return super().format(record)


class _LineHandler(logging.Handler):
    """One log record, one line, on the shared console.

    Plain and JSON both go through the console so a Rich spinner bound
    with :func:`bind_live` can step aside instead of sharing the row.
    """

    def __init__(self, console: Console) -> None:
        super().__init__()
        self.console = console

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = self.format(record)
        except Exception:
            self.handleError(record)
            return
        live = _live.get()

        def write() -> None:
            self.console.print(
                message, markup=False, highlight=False, soft_wrap=True, crop=False
            )

        try:
            if live is not None and getattr(live, "is_started", False):
                live.stop()
                try:
                    write()
                finally:
                    live.start()
            else:
                write()
        except Exception:
            self.handleError(record)


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def get_logger(name: str = "bhoonidhi") -> logging.Logger:
    """Return a logger under the ``bhoonidhi`` namespace.

    Attaches nothing and does not call ``basicConfig``. ``get_logger()``
    and ``get_logger("bhoonidhi")`` are the package logger; any other name
    is a child (``get_logger("search")`` is ``bhoonidhi.search``).
    """
    if name == _PACKAGE or name.startswith(f"{_PACKAGE}."):
        return logging.getLogger(name)
    return logging.getLogger(f"{_PACKAGE}.{name}")


def configure_logging(
    mode: str | None = None,
    level: str | int | None = None,
    *,
    console: Console | None = None,
) -> None:
    """Attach the one handler for this package.

    ``mode`` is ``rich`` (default, the CLI look), ``plain``, or ``json``.
    ``level`` defaults to ``INFO``, which is enough for warnings. When
    either argument is omitted, ``BHOONIDHI_LOG_FORMAT`` and
    ``BHOONIDHI_LOG_LEVEL`` fill it in.

    Only the ``bhoonidhi`` logger is changed. The root logger is left
    alone, and calling this again replaces the previous handler.
    """
    chosen = (mode or os.environ.get("BHOONIDHI_LOG_FORMAT") or "rich").lower()
    if chosen not in _MODES:
        raise ValueError(
            f"BHOONIDHI_LOG_FORMAT must be rich, plain, or json, not {chosen!r}."
        )
    resolved = _parse_level(
        level if level is not None else os.environ.get("BHOONIDHI_LOG_LEVEL")
    )
    out = console or get_console()

    if chosen == "json":
        handler: logging.Handler = _LineHandler(out)
        handler.setFormatter(_JsonFormatter())
    elif chosen == "plain":
        handler = _LineHandler(out)
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
    else:
        handler = CustomRichHandler(console=out)

    pkg = logging.getLogger(_PACKAGE)
    pkg.handlers.clear()
    pkg.addHandler(handler)
    pkg.setLevel(resolved)
    pkg.propagate = False


@contextmanager
def bind_live(live: Any):
    """Suspend ``live`` while a log record is written.

    The CLI search spinner and the log handler share a terminal. Binding
    the spinner here makes each record print on its own line, then redraws
    the spinner underneath.
    """
    token = _live.set(live)
    try:
        yield live
    finally:
        _live.reset(token)


def _parse_level(level: str | int | None) -> int:
    if level is None:
        return logging.INFO
    if isinstance(level, int):
        return level
    name = str(level).upper()
    if name not in _LEVELS:
        raise ValueError(
            "BHOONIDHI_LOG_LEVEL must be DEBUG, INFO, WARNING, ERROR, or "
            f"CRITICAL, not {level!r}."
        )
    return int(getattr(logging, name))
