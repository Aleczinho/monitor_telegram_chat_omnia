import pytest

from app.handlers.notification import build_notification, classify_severity
from app.models import GitHubPayload

REPO = "healthdevio/projeto-itia-dois"


def _pr_payload(action: str, **pr_overrides):
    pr = {
        "number": 7,
        "title": "Mudança",
        "html_url": f"https://github.com/{REPO}/pull/7",
        "user": {"login": "dev"},
        "head": {"ref": "feat/x"},
        "base": {"ref": "develop"},
        "merged": False,
    }
    pr.update(pr_overrides)
    return GitHubPayload.model_validate(
        {"repository": {"full_name": REPO}, "action": action, "pull_request": pr}
    )


def test_pull_request_opened_is_info_with_default_buttons():
    notification = build_notification("pull_request", _pr_payload("opened"))

    assert notification is not None
    assert notification.severity == "info"
    labels = [b.text for b in notification.buttons]
    assert "Abrir PR" in labels
    assert "Ver repositório" in labels
    assert all(str(b.url).startswith("https://github.com/") for b in notification.buttons)


def test_closed_without_merge_is_high_severity():
    notification = build_notification("pull_request", _pr_payload("closed", merged=False))
    assert notification is not None
    assert notification.severity == "high"


def test_failed_workflow_is_critical():
    payload = GitHubPayload.model_validate(
        {
            "repository": {"full_name": REPO},
            "action": "completed",
            "workflow_run": {
                "name": "CI",
                "html_url": f"https://github.com/{REPO}/actions/runs/1",
                "status": "completed",
                "conclusion": "failure",
            },
        }
    )

    notification = build_notification("workflow_run", payload)

    assert notification is not None
    assert notification.severity == "critical"
    assert any(b.text == "Ver execução" for b in notification.buttons)


def test_changes_requested_review_is_high():
    payload = GitHubPayload.model_validate(
        {
            "repository": {"full_name": REPO},
            "action": "submitted",
            "review": {"state": "changes_requested", "user": {"login": "rev"}},
        }
    )
    assert classify_severity("pull_request_review", payload) == "high"


def test_unsupported_event_returns_no_notification():
    payload = GitHubPayload.model_validate({"repository": {"full_name": REPO}})
    assert build_notification("push", payload) is None


@pytest.mark.parametrize("bad_url", ["https://evil.example/x", "http://github.com/x"])
def test_non_github_urls_are_not_turned_into_buttons(bad_url, monkeypatch):
    payload = _pr_payload("opened", html_url=bad_url)

    notification = build_notification("pull_request", payload)
    # Formatting may still fail to build a link, but no button may point off GitHub.
    if notification is not None:
        assert all(str(b.url).startswith("https://github.com/") for b in notification.buttons)
