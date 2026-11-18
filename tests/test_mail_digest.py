from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import httpx
from fastapi.testclient import TestClient

from src.app import create_app
from src.config import Settings
from src.mail_digest import DeliveryRejected, PaperDigestService, send_smtp
from src.store import Store
from src.tracking import WatchRepository


def settings_for(tmp_path):
    return replace(Settings(data_dir=tmp_path), mail_enabled=True, mail_host="smtp.example.invalid",
                   mail_port="465", mail_security="ssl", mail_from="sender@example.invalid",
                   mail_to="reader@example.invalid", mail_user="", mail_password="")


def paper(version, now, identifier="1706.03762"):
    return {"title": "Attention research", "abstract": "attention and neural networks",
            "url": f"http://arxiv.org/abs/{identifier}v{version}", "published": now.isoformat(),
            "updated": now.isoformat(), "code_available": True}


def test_daily_mail_groups_versions_and_retains_state_after_restart(tmp_path):
    now = [datetime(2026, 11, 16, tzinfo=timezone.utc)]
    version = [2]
    settings = settings_for(tmp_path)
    watches = WatchRepository(Store(tmp_path))
    watch = watches.create("attention", enabled=False, refresh_limit=1)
    sent = Mock()

    def search(query):
        return [paper(1, now[0]), paper(version[0], now[0]),
                paper(1, now[0] - timedelta(days=5), identifier="1809.00001")]

    service = PaperDigestService(watches, settings, search=search, sender=sent, clock=lambda: now[0])
    service.tick()
    sent.assert_not_called()
    subscription = service.update(watch["id"], True, "daily")
    service.tick()
    sent.assert_not_called()
    now[0] += timedelta(hours=12)
    assert service.update(watch["id"], True, "daily") == subscription
    now[0] += timedelta(hours=12)
    service.tick()
    assert sent.call_args.args[1][0]["version"] == 2 and len(sent.call_args.args[1]) == 1
    assert sent.call_args.args[1][0]["kind"] == "new_to_digest"
    assert service.history(watch["id"])[0]["status"] == "accepted"
    assert watches.get(watch["id"])["runs_count"] == 0

    service = PaperDigestService(watches, settings, search=search, sender=sent, clock=lambda: now[0])
    now[0] += timedelta(days=1)
    service.tick()
    assert sent.call_count == 1 and service.history(watch["id"])[0]["status"] == "empty"
    version[0] = 3
    now[0] += timedelta(days=1)
    service.tick()
    assert sent.call_count == 2 and sent.call_args.args[1][0]["kind"] == "revision"
    service.update(watch["id"], False, "daily")
    now[0] += timedelta(days=1)
    service.tick()
    assert sent.call_count == 2


def test_pause_during_search_prevents_delivery(tmp_path):
    now = [datetime(2026, 11, 16, tzinfo=timezone.utc)]
    settings = settings_for(tmp_path)
    watches = WatchRepository(Store(tmp_path))
    watch = watches.create("attention")
    sent = Mock()

    def search(topic):
        service.update(watch["id"], False, "weekly")
        return [paper(1, now[0])]

    service = PaperDigestService(watches, settings, search=search, sender=sent, clock=lambda: now[0])
    service.update(watch["id"], True, "weekly")
    now[0] += timedelta(days=7)
    service.tick()
    sent.assert_not_called()
    assert service.history(watch["id"])[0]["status"] == "cancelled"


def test_known_rejection_and_uncertain_outcomes_have_different_retry_rules(tmp_path):
    now = [datetime(2026, 11, 16, tzinfo=timezone.utc)]
    settings = settings_for(tmp_path)
    watches = WatchRepository(Store(tmp_path))
    watch = watches.create("attention")
    sent = Mock(side_effect=[DeliveryRejected(), TimeoutError()])
    search = Mock(side_effect=[httpx.ReadTimeout("fixture"), *([paper(1, now[0] + timedelta(days=i))] for i in (2, 3, 4))])
    service = PaperDigestService(watches, settings, search=search, sender=sent, clock=lambda: now[0])
    service.update(watch["id"], True, "daily")
    for _ in range(4):
        now[0] += timedelta(days=1)
        service.tick()
    assert sent.call_count == 2
    assert [run["status"] for run in service.history(watch["id"])] == ["empty", "uncertain", "rejected", "search_failed"]


def test_preview_api_works_with_smtp_disabled(tmp_path):
    app = create_app(replace(settings_for(tmp_path), mail_enabled=False))
    app.state.watch_service.search = lambda *_: [paper(1, datetime.now(timezone.utc) - timedelta(seconds=2))]
    with TestClient(app) as client:
        watch = client.post("/api/watchlist", json={"query": "attention"}).json()
        endpoint = f"/api/watchlist/{watch['id']}/mail"
        assert client.get(endpoint).json() == {"papers": [], "snapshot_at": None, "runs": []}
        assert client.patch(endpoint, json={"enabled": True}).status_code == 400
        assert client.post(f"/api/watchlist/{watch['id']}/refresh").status_code == 200
        preview = client.get(endpoint).json()
        assert len(preview["papers"]) == 1 and preview["snapshot_at"] and not preview["runs"]
        assert "reader@example.invalid" not in client.get("/api/watchlist").text


def test_smtp_starttls_is_used_before_login_and_message(monkeypatch, tmp_path):
    smtp = Mock()
    create = Mock(return_value=smtp)
    monkeypatch.setattr("src.mail_digest.smtplib.SMTP", create)
    settings = replace(settings_for(tmp_path), mail_security="starttls", mail_port="587",
                       mail_user="user", mail_password="fixture")
    sample = {"kind": "revision", "title": "Attention", "reason": "主题相关",
              "url": "https://arxiv.org/abs/1706.03762v3"}
    send_smtp(settings, "attention\r\nBcc: fixture", [sample])
    assert [call[0] for call in smtp.method_calls] == ["starttls", "login", "send_message", "close"]
    message = smtp.send_message.call_args.args[0]
    assert message["Bcc"] is None and sample["url"] in message.get_content()
