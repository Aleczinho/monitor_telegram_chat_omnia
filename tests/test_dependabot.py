import pytest

from app.handlers.dependabot import (
    classify_update,
    format_dependabot,
    is_dependabot,
)
from app.handlers.notification import build_notification
from app.models import GitHubPayload

REPO = "healthdevio/projeto-itia-doia"


def _dependabot_payload(body: str, title: str | None = None):
    if title is None:
        first_line = body.splitlines()[0]
        title = f"chore(deps): {first_line}"
    return GitHubPayload.model_validate(
        {
            "repository": {"full_name": REPO},
            "action": "opened",
            "pull_request": {
                "number": 15,
                "title": title,
                "body": body,
                "html_url": "https://github.com/healthdevio/projeto-itia-doia/pull/15",
                "user": {"login": "dependabot[bot]"},
                "head": {"ref": "dependabot/npm_and_yarn/lodash-4.17.21"},
                "base": {"ref": "develop"},
                "merged": False,
            },
        }
    )


def test_dependabot_user_is_recognised():
    payload = _dependabot_payload("Bumps lodash from 4.17.20 to 4.17.21.")
    assert is_dependabot(payload) is True


def test_regular_user_is_not_recognised():
    payload = GitHubPayload.model_validate(
        {
            "repository": {"full_name": REPO},
            "action": "opened",
            "pull_request": {
                "number": 1,
                "title": "feature",
                "html_url": "https://github.com/healthdevio/projeto-itia-doia/pull/1",
                "user": {"login": "dev"},
                "head": {"ref": "f"},
                "base": {"ref": "develop"},
                "merged": False,
            },
        }
    )
    assert is_dependabot(payload) is False


@pytest.mark.parametrize(
    ("description", "package", "from_v", "to_v", "update_type", "is_security"),
    [
        (
            "Bumps lodash from 4.17.20 to 4.17.21.",
            "lodash",
            "4.17.20",
            "4.17.21",
            "patch",
            False,
        ),
        (
            "Bumps [@babel/core](https://github.com/babel/babel) from 7.18.0 to 7.24.0.",
            "@babel/core",
            "7.18.0",
            "7.24.0",
            "minor",
            False,
        ),
        (
            "Bumps debug from 4.3.4 to 4.3.6.\n"
            "This release contains a security fix for CVE-2024-1234.",
            "debug",
            "4.3.4",
            "4.3.6",
            "patch",
            True,
        ),
    ],
)
def test_extract_content(description, package, from_v, to_v, update_type, is_security):
    payload = _dependabot_payload(description)
    message = format_dependabot(payload)
    assert message is not None
    assert package in message
    assert from_v in message
    assert to_v in message
    assert update_type in message
    assert is_security == ("🚨" in message)


def test_semver_from_body_major():
    payload = _dependabot_payload("Bumps express from 4.0.0 to 5.0.0 (major).")
    message = format_dependabot(payload)
    assert message is not None
    assert "major" in message


def test_severity_mapping():
    assert classify_update("1.0.0", "2.0.0", None) == "major"
    assert classify_update("1.0.0", "1.2.0", None) == "minor"
    assert classify_update("1.2.3", "1.2.4", None) == "patch"


def test_dependabot_security_severity():
    payload = _dependabot_payload("Security update for CVE-2025-1111.")
    notification = build_notification("pull_request", payload)
    assert notification is not None
    assert notification.severity == "critical"


def test_format_dependabot_ignores_unsupported_actions():
    payload = _dependabot_payload("Bumps thing from 1.0.0 to 1.0.1.")
    payload.action = "labeled"
    assert format_dependabot(payload) is None
