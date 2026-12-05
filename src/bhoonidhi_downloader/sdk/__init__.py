"""The Bhoonidhi Python SDK — a scripting entry point, separate from the CLI.

Everything a script needs comes from this one namespace:

    from bhoonidhi_downloader.sdk import BhoonidhiClient, BhoonidhiError, Selection
"""

from bhoonidhi_downloader.exceptions import (
    BhoonidhiAPIError,
    BhoonidhiAuthError,
    BhoonidhiError,
    BhoonidhiNotFoundError,
    BhoonidhiValidationError,
)
from bhoonidhi_downloader.logger import configure_logging
from bhoonidhi_downloader.schemas import Selection
from bhoonidhi_downloader.sdk.availability import Availability, scene_availability
from bhoonidhi_downloader.sdk.client import BhoonidhiClient
from bhoonidhi_downloader.sdk.preview import DownloadPreview, preview_download

__all__ = [
    "configure_logging",
    "BhoonidhiClient",
    "BhoonidhiError",
    "BhoonidhiAuthError",
    "BhoonidhiAPIError",
    "BhoonidhiValidationError",
    "BhoonidhiNotFoundError",
    "Selection",
    "Availability",
    "scene_availability",
    "DownloadPreview",
    "preview_download",
]
