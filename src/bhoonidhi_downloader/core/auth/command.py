"""Auth command handlers.

These functions carry the auth logic only: they return plain data or raise
a typed :class:`~bhoonidhi_downloader.exceptions.BhoonidhiError`. All terminal
rendering lives in the CLI layer (``cli/auth.py``), so the same functions can
be called directly from a Python script without a console.
"""

from collections.abc import Callable

import requests

from bhoonidhi_downloader.core.auth.client import AuthManager
from bhoonidhi_downloader.core.auth.portal import open_signed_in_portal
from bhoonidhi_downloader.core.auth.utils import (
    SESSION_FILE,
    clear_session_info,
    load_session_info,
    save_session_info,
)
from bhoonidhi_downloader.exceptions import (
    BhoonidhiAuthError,
    BhoonidhiValidationError,
)
from bhoonidhi_downloader.schemas import SessionSchema


def run_login(
    username: str,
    password: str,
    save: bool = True,
    *,
    otp: str | None = None,
    otp_prompt: Callable[[str], str] | None = None,
) -> SessionSchema:
    """Authenticate against Bhoonidhi and optionally save the session.

    Returns the validated session. When the portal mails an email OTP
    instead of a JWT, ``otp`` or ``otp_prompt`` completes VERIFY_OTP — see
    :meth:`AuthManager.login` for the retry contract.

    Raises:
        BhoonidhiValidationError: if username or password is empty, or
            the OTP is not 6 digits.
        BhoonidhiAuthError: if the credentials are rejected, the new
            session fails validation, or every OTP attempt fails.
    """
    if not username or not password:
        raise BhoonidhiValidationError("Username and password cannot be empty.")

    am = AuthManager(cfg=SessionSchema(username=username, password=password))
    session = am.login(otp=otp, otp_prompt=otp_prompt)
    is_valid = am.validate_session(session.jwt) if session.jwt else False
    if not is_valid:
        raise BhoonidhiAuthError("Session validation failed.")

    if save:
        am.save()

    return session


def run_logout() -> bool:
    """Clear the session file. Returns True if a session was removed."""
    return clear_session_info()


def run_status() -> tuple[SessionSchema, bool] | None:
    """Return the stored session and whether its token still validates.

    Returns None if there is no stored session (or it carries no token).
    A network failure while probing the token is treated as invalid rather
    than an error.
    """
    if not SESSION_FILE.exists():
        return None

    session = SessionSchema(**load_session_info())
    if not session.jwt:
        return None

    try:
        am = AuthManager(cfg=SessionSchema(username=session.username))
        is_valid = am.validate_session(session.jwt)
    except (BhoonidhiAuthError, requests.RequestException):
        is_valid = False

    return session, is_valid


def run_whoami() -> str | None:
    """Return the stored username, or None if not logged in."""
    if not SESSION_FILE.exists():
        return None
    return load_session_info().get("username")


def run_refresh() -> SessionSchema | None:
    """Renew the current session's JWT without re-entering credentials.

    Succeeds only while the token is still inside Bhoonidhi's refresh
    window; once it ages out, a full 'auth logout' + 'auth login' is the
    only way back.

    Returns the session with its refreshed token, or None if there is no
    session to refresh.

    Raises:
        BhoonidhiAuthError: if the refresh request is rejected.
    """
    if not SESSION_FILE.exists():
        return None

    session = SessionSchema(**load_session_info())
    if not session.jwt:
        return None

    am = AuthManager(cfg=session)
    session.jwt = am.refresh_session(session.jwt)
    save_session_info(dict(session))
    return session


def run_portal() -> SessionSchema:
    """Open Browse & Order in a browser, already signed in.

    Uses the session written by :func:`run_login`. The window is a separate
    browser profile, so it does not replace a login in the user's everyday
    browser, and it does not show the portal's login form or survey.

    Returns the session that was handed to the browser.

    Raises:
        BhoonidhiAuthError: if there is no saved session, or it has no token.
        BhoonidhiError: if no supported browser is installed, or it fails
            to open the home page.
    """
    if not SESSION_FILE.exists():
        raise BhoonidhiAuthError("No saved session. Run 'bhd auth login' first.")
    session = SessionSchema(**load_session_info())
    open_signed_in_portal(session)
    return session
