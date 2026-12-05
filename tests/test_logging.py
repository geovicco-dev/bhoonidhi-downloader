"""Library logging stays quiet until configure_logging, and the CLI spinner
does not share a row with a log line.
"""

import io
import json
import logging
import re
from datetime import datetime

import pytest
from rich.console import Console
from rich.live import Live
from rich.spinner import Spinner

from bhoonidhi_downloader.core.search.utils import resolve_selections
from bhoonidhi_downloader.exceptions import BhoonidhiValidationError
from bhoonidhi_downloader.logger import bind_live, configure_logging, get_logger
from bhoonidhi_downloader.schemas import Selection


@pytest.fixture
def package_logger():
    pkg = logging.getLogger("bhoonidhi")
    handlers = list(pkg.handlers)
    level = pkg.level
    propagate = pkg.propagate
    yield pkg
    pkg.handlers.clear()
    for handler in handlers:
        pkg.addHandler(handler)
    pkg.setLevel(level)
    pkg.propagate = propagate


def _console(buf: io.StringIO, *, terminal: bool = False) -> Console:
    return Console(
        file=buf,
        width=200,
        height=40,
        force_terminal=terminal,
        color_system=None,
        highlight=False,
    )


def test_get_logger_does_not_touch_the_root_logger(package_logger):
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level
    get_logger()
    get_logger("search").warning("should stay inside the package")
    assert list(root.handlers) == handlers
    assert root.level == level
    assert get_logger().name == "bhoonidhi"
    assert get_logger("search").name == "bhoonidhi.search"


def test_unconfigured_logger_does_not_write_stderr(package_logger, capsys):
    package_logger.handlers.clear()
    package_logger.addHandler(logging.NullHandler())
    package_logger.propagate = False
    get_logger("search").warning("! skipped IRS-1A/LISS1 — data ends 1991-05-28")
    captured = capsys.readouterr()
    assert "data ends" not in captured.out
    assert "data ends" not in captured.err


def test_default_level_shows_a_skip_warning(package_logger):
    buf = io.StringIO()
    configure_logging(console=_console(buf))
    get_logger("search").warning(
        "! skipped %s — %s", "IRS-1A/LISS1", "data ends 1991-05-28, before search end"
    )
    assert "data ends 1991-05-28" in buf.getvalue()


def test_retired_selection_names_itself_in_the_error(package_logger):
    buf = io.StringIO()
    configure_logging(console=_console(buf))
    manifest = {
        "IRS-1A": {
            "LISS1": [
                {
                    "dispName": "IRS-1A_LISS1",
                    "startDate": "01/01/1988",
                    "endDate": "05/28/1991",
                }
            ]
        }
    }
    with pytest.raises(BhoonidhiValidationError) as exc:
        resolve_selections(
            [Selection(satellite="IRS-1A", sensor="LISS1")],
            manifest,
            datetime(2026, 1, 1),
            datetime(2026, 1, 31),
        )
    text = buf.getvalue()
    message = str(exc.value)
    assert "data ends 1991-05-28" in text
    assert "IRS-1A/LISS1" in message
    assert "data ends 1991-05-28" in message


def test_json_mode_is_one_object_per_line(package_logger):
    buf = io.StringIO()
    configure_logging(mode="json", level="DEBUG", console=_console(buf))
    get_logger("search").debug("fetching page 1: offset=0 srt=None")
    payload = json.loads(buf.getvalue().strip())
    assert payload["level"] == "DEBUG"
    assert payload["message"] == "fetching page 1: offset=0 srt=None"
    assert "timestamp" in payload


def test_plain_mode_names_the_level(package_logger):
    buf = io.StringIO()
    configure_logging(mode="plain", console=_console(buf))
    get_logger().warning("hello")
    text = buf.getvalue()
    assert "WARNING" in text
    assert "hello" in text


def test_configure_leaves_the_root_logger_alone(package_logger):
    root = logging.getLogger()
    before = list(root.handlers)
    configure_logging(mode="plain", console=_console(io.StringIO()))
    assert list(root.handlers) == before


def test_configuring_again_replaces_the_handler(package_logger):
    buf = io.StringIO()
    console = _console(buf)
    configure_logging(mode="plain", console=console)
    configure_logging(mode="json", level="INFO", console=console)
    get_logger().info("only-json")
    lines = [line for line in buf.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1
    assert json.loads(lines[0])["message"] == "only-json"


def test_unknown_format_is_rejected(package_logger):
    with pytest.raises(ValueError, match="BHOONIDHI_LOG_FORMAT"):
        configure_logging(mode="xml")


def test_json_log_does_not_land_on_the_spinner_row(package_logger):
    buf = io.StringIO()
    console = _console(buf, terminal=True)
    configure_logging(mode="json", level="DEBUG", console=console)
    with (
        Live(
            Spinner("dots", "Fetching scenes…"), console=console, refresh_per_second=4
        ) as live,
        bind_live(live),
    ):
        get_logger("search").debug("fetching page 1: offset=0 srt=None")
    plain = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", buf.getvalue())
    assert "fetching page 1: offset=0 srt=None" in plain
    assert "Fetching scenes…{" not in plain
    assert re.search(r"Fetching scenes…[^\n]*\{", plain) is None
