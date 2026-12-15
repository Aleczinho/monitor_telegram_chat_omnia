from app.handlers.notification import build_notification
from app.models import GitHubPayload

REPO = "healthdevio/projeto-itia-doia"


def test_dashboard_button_is_included_when_url_is_provided():
    payload = GitHubPayload.model_validate(
        {
            "repository": {"full_name": REPO},
            "action": "opened",
            "pull_request": {
                "number": 1,
                "title": "X",
                "html_url": f"https://github.com/{REPO}/pull/1",
                "user": {"login": "u"},
                "head": {"ref": "f"},
                "base": {"ref": "develop"},
                "merged": False,
            },
        }
    )

    # URL provided
    notif = build_notification("pull_request", payload, "https://dashboard.example.com")
    assert notif is not None
    assert any(b.text == "Dashboard" for b in notif.buttons)
    assert (
        str(notif.buttons[0].url)
        == "https://dashboard.example.com/dashboard/events?q=X&event_type=pull_request"
    )

    # No URL provided
    notif_none = build_notification("pull_request", payload, None)
    assert notif_none is not None
    assert not any(b.text == "Dashboard" for b in notif_none.buttons)
