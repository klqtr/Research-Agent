from datetime import datetime, timedelta, timezone
from dataclasses import replace
from unittest.mock import Mock
import re

import pytest
from fastapi.testclient import TestClient

from src.app import create_app
from src.config import Settings
from src.subscriptions import Confirmation, SubscriptionRequest, Subscriptions


@pytest.fixture
def setup(tmp_path, monkeypatch):
    settings = replace(Settings(data_dir=tmp_path), mail_enabled=True, mail_host="smtp.example.invalid",
                       mail_from="test@example.invalid", mail_to="", mail_user="", mail_password="")
    app = create_app(settings)
    service = app.state.subscriptions
    now = [datetime(2026, 12, 1, 23, 59, tzinfo=timezone.utc)]
    service.clock = lambda: now[0]
    service.search = Mock(return_value=[])
    verify, sent = Mock(), Mock()
    monkeypatch.setattr("src.subscriptions.send_message", verify)
    monkeypatch.setattr("src.subscriptions.send_smtp", sent)
    with TestClient(app) as client:
        yield client, service, now, verify, sent


def request(setup, email="a@example.invalid", topic="attention", action="save"):
    client, _, _, verify, _ = setup
    params = dict(email=email, action=action, topic=topic, daily_at="08:00")
    response = client.post("/api/subscriptions/request", json=params)
    assert response.status_code == 200 and set(response.json()) == {"challenge"}
    assert verify.call_args.args[1] == email
    code = re.search(r"[0-9]{8}", verify.call_args.args[-1])[0]
    return params | response.json() | {"code": code}


def test_confirmation_is_single_use_and_bound_to_every_setting(setup):
    client, service, now, _, sent = setup
    payload = request(setup)
    endpoint = "/api/subscriptions/confirm"
    for change in (dict(email="b@example.invalid"), dict(action="remove"), dict(topic="other"), dict(daily_at="09:00")):
        assert client.post(endpoint, json=payload | change).status_code == 400
    assert client.post(endpoint, json=payload).json()["status"] == "scheduled"
    assert client.post(endpoint, json=payload).status_code == 400
    assert client.get("/api/subscriptions").status_code == 404
    assert "a@example.invalid" not in client.get("/api/watchlist").text
    service.tick()
    sent.assert_not_called()


def test_rate_limit_expiry_and_attempt_limit(setup):
    client, service, now, _, _ = setup
    p = request(setup)
    assert client.post("/api/subscriptions/request", json=p).status_code == 400
    for _ in range(5):
        assert client.post("/api/subscriptions/confirm", json=p | {"topic": "other"}).status_code == 400
    assert client.post("/api/subscriptions/confirm", json=p).status_code == 400
    now[0] += timedelta(minutes=2)
    q = request(setup)
    now[0] += timedelta(minutes=10)
    assert client.post("/api/subscriptions/confirm", json=q).status_code == 400


def test_two_mailboxes_restart_dedup_and_remove(setup):
    client, service, now, _, sent = setup
    endpoint = "/api/subscriptions/confirm"
    for email in ("a@example.invalid", "b@example.invalid"):
        assert client.post(endpoint, json=request(setup, email)).status_code == 200
    service = Subscriptions(client.app.state.watch_service.repo, service.settings)
    service.clock = lambda: now[0]
    service.search = lambda _: [dict(title="attention", abstract="attention", code_available=False,
                                    url="https://arxiv.org/abs/1706.03762v1", updated=now[0].isoformat())]
    now[0] += timedelta(minutes=1)
    for _ in range(3):
        service.tick()
    assert [c.args[0].mail_to for c in sent.call_args_list] == ["a@example.invalid", "b@example.invalid"]
    assert all(len(c.args[2]) == 1 for c in sent.call_args_list)
    assert client.post(endpoint, json=request(setup, action="remove")).status_code == 200
    now[0] += timedelta(days=1)
    service.tick()
    assert sent.call_count == 3 and sent.call_args.args[0].mail_to == "b@example.invalid"
    assert sent.call_args.args[2] == []


def test_retry_and_cancel_during_search(setup):
    client, service, now, _, sent = setup
    service.confirm(Confirmation(**request(setup)))
    now[0] += timedelta(minutes=1)
    service.search = Mock(side_effect=TimeoutError)
    service.tick()
    service.tick()
    assert service.search.call_count == 1
    now[0] += timedelta(minutes=10)
    def cancel(_):
        service.confirm(Confirmation(**request(setup, action="remove")))
        return []
    service.search = cancel
    service.tick()
    sent.assert_not_called()


@pytest.mark.parametrize("field,value", [("email","a@b.com\nBcc:x@y.com"),("email","bad"),
                                        ("topic",""),("daily_at","24:00")])
def test_invalid_input_never_sends(setup, field, value):
    client, _, _, verify, _ = setup
    data = dict(email="a@example.invalid", action="save", topic="attention", daily_at="12:30")
    assert client.post("/api/subscriptions/request", json=data | {field:value}).status_code == 400
    verify.assert_not_called()
