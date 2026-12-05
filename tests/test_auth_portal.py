"""bhd auth portal opens Browse & Order with the saved session already applied.

The portal stores its JWT in localStorage and only shows the login form and
the survey when that store is empty. These tests check the seed matches what
the login page writes, and that a headless browser actually lands on the home
page signed in.
"""

import json

import pytest
from typer.testing import CliRunner

from bhoonidhi_downloader.cli.main import app
from bhoonidhi_downloader.core.auth.portal import (
    find_browser,
    open_signed_in_portal,
    portal_seed_script,
    portal_storage,
)
from bhoonidhi_downloader.exceptions import BhoonidhiAuthError
from bhoonidhi_downloader.schemas import SessionSchema

runner = CliRunner()


def _session(**overrides: str) -> SessionSchema:
    fields = {
        "jwt": "header.payload.signature",
        "userId": "ONL_42",
        "user_email": "ada@example.com",
        "username": 'Ada "Lovelace"',
        "password": "not-stored",
    }
    fields.update(overrides)
    return SessionSchema(**fields)


def test_storage_matches_the_portal_login_script():
    stored = portal_storage(_session())
    assert stored["token"] == "header.payload.signature"
    assert stored["userId"] == "ONL_42"
    assert stored["globalUserId"] == "ONL_42"
    assert stored["userName"] == 'Ada "Lovelace"'
    assert stored["userEmail"] == "ada@example.com"
    assert stored["userLogin"] == "true"
    # Online accounts are not operators, so the home page shows the user menu.
    assert stored["oprId"] == ""
    assert "password" not in stored
    assert "not-stored" not in json.dumps(stored)


def test_operator_accounts_keep_an_operator_id():
    stored = portal_storage(_session(userId="OPR_7"))
    assert stored["oprId"] == "OPR_7"


def test_missing_token_is_an_auth_error():
    with pytest.raises(BhoonidhiAuthError, match="bhd auth login"):
        portal_storage(SessionSchema(userId="ONL_42"))


def test_seed_script_escapes_a_quote_in_the_username():
    script = portal_seed_script(portal_storage(_session()))
    assert 'Ada \\"Lovelace\\"' in script
    assert "localStorage.setItem" in script
    # The payload is a JSON object literal, so it has to parse on its own.
    payload = script.split("Object.entries(", 1)[1].split("))", 1)[0]
    assert json.loads(payload)["userName"] == 'Ada "Lovelace"'


def _point_session_at(monkeypatch, path) -> None:
    """Both the existence check and the loader have to see the same path.

    ``run_portal`` imported ``SESSION_FILE`` into the command module, while
    ``load_session_info`` reads the name on the utils module.
    """
    monkeypatch.setattr("bhoonidhi_downloader.core.auth.command.SESSION_FILE", path)
    monkeypatch.setattr("bhoonidhi_downloader.core.auth.utils.SESSION_FILE", path)


def test_cli_without_a_session_does_not_open_a_browser(monkeypatch, tmp_path):
    _point_session_at(monkeypatch, tmp_path / "missing")
    opened = []
    monkeypatch.setattr(
        "bhoonidhi_downloader.core.auth.command.open_signed_in_portal",
        lambda *args, **kwargs: opened.append(args),
    )
    result = runner.invoke(app, ["auth", "portal"])
    assert result.exit_code == 1
    assert "bhd auth login" in result.output
    assert opened == []


def test_cli_hands_the_saved_session_to_the_browser(monkeypatch, tmp_path):
    session_file = tmp_path / "session"
    session_file.write_text(
        json.dumps(
            {
                "jwt": "saved-token",
                "userId": "ONL_9",
                "user_email": "ada@example.com",
                "username": "ada",
                "sid": None,
                "scenes": [],
            }
        )
    )
    _point_session_at(monkeypatch, session_file)
    seen = {}

    def fake_open(session, **kwargs):
        seen["jwt"] = session.jwt
        seen["userId"] = session.userId

    monkeypatch.setattr(
        "bhoonidhi_downloader.core.auth.command.open_signed_in_portal", fake_open
    )
    result = runner.invoke(app, ["auth", "portal"])
    assert result.exit_code == 0
    assert seen == {"jwt": "saved-token", "userId": "ONL_9"}
    assert "ada" in result.output


@pytest.mark.skipif(
    find_browser() is None, reason="Chrome, Edge, or Chromium is not installed"
)
def test_home_page_opens_signed_in_without_the_survey():
    # A fake JWT is rejected and the page then clears localStorage. Put the
    # same keys back and call the portal's own checkLogin, which updates the
    # header synchronously, before that rejection can land.
    window = open_signed_in_portal(_session(username="Ada Lovelace"), headless=True)
    try:
        state = window.evaluate(
            """(() => {
                const seededToken = localStorage.getItem('token');
                const items = {
                    token: "header.payload.signature",
                    userId: "ONL_42",
                    globalUserId: "ONL_42",
                    userName: "Ada Lovelace",
                    userEmail: "ada@example.com",
                    userLogin: "true",
                    NUser: "N",
                    oprId: "",
                };
                for (const [key, value] of Object.entries(items)) {
                    localStorage.setItem(key, value);
                }
                checkLogin();
                const modal = document.getElementById('feedBackModal');
                const welcome = document.getElementById('userLoginId');
                const login = document.getElementById('loginId');
                const logout = document.getElementById('logOutId');
                const shown = (el) => !!el && getComputedStyle(el).display !== 'none';
                return {
                    href: location.href,
                    seededToken: seededToken,
                    token: localStorage.getItem('token'),
                    userId: localStorage.getItem('userId'),
                    welcome: welcome ? welcome.textContent : '',
                    loginShown: shown(login),
                    logoutShown: shown(logout),
                    surveyShown: shown(modal),
                };
            })()"""
        )
    finally:
        window.close()

    assert isinstance(state, dict)
    assert state["href"].endswith("/bhoonidhi/index.html")
    # "" means the portal saw our token and then rejected the fake JWT.
    # The real value means we read it before that rejection.
    assert state["seededToken"] in ("header.payload.signature", "")
    assert state["token"] == "header.payload.signature"
    assert state["userId"] == "ONL_42"
    assert "Ada Lovelace" in state["welcome"]
    assert state["loginShown"] is False
    assert state["logoutShown"] is True
    assert state["surveyShown"] is False
