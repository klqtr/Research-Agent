"""Offline packaging checks. Live nginx and SMTP still require cloud acceptance."""
import re
import runpy
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deployment"


def test_cloud_views_keep_mail_controls_private(tmp_path, monkeypatch):
    web = tmp_path / "src" / "web"
    shutil.copytree(ROOT / "src" / "web", web)
    monkeypatch.chdir(tmp_path)
    runpy.run_path(str(DEPLOY / "judge_web.py"))
    judge = (web / "index.html").read_text(encoding="utf-8")
    owner = (web / "owner.html").read_text(encoding="utf-8")
    assert 'class="watch-config hidden"' in judge
    assert 'class="watch-config"' in owner
    for view in (judge, owner):
        assert 'id="score-open"' in view
        assert 'id="sub-form"' in view
        assert 'id="model-health" hidden' in view
    js = (web / "app.js").read_text(encoding="utf-8")
    assert "daily_at" in js and "classList.contains('hidden')) return;" in js


def test_owner_routes_excluded_from_judge_allowlist():
    policy = (DEPLOY / "nginx/policy.conf").read_text(encoding="utf-8")
    conf = (DEPLOY / "nginx/judge.conf").read_text(encoding="utf-8")

    def matches(role, request):
        block = policy.split(f"$researchtrace_{role}_route {{", 1)[1].split("\n}", 1)[0]
        return any(re.fullmatch(pattern, request) for pattern in re.findall(r'"~([^"]+)" 1;', block))

    for request in ("GET:/owner.html", "GET:/api/watchlist", "POST:/api/watchlist",
                    "PATCH:/api/watchlist/1/mail", "GET:/api/watchlist/22/mail"):
        assert matches("owner", request) and not matches("judge", request)
    for request in ("POST:/api/watchlist/1/mail", "GET:/api/watchlist/1/mail/extra", "GET:/.env"):
        assert not matches("owner", request) and not matches("judge", request)
    for action in ("request", "confirm"):
        assert matches("judge", f"POST:/api/subscriptions/{action}")
        assert not matches("judge", f"GET:/api/subscriptions/{action}")
    assert not matches("judge", "GET:/api/subscriptions")
    owner_block = conf.split("location ~", 1)[1].split("location / {", 1)[0]
    assert "auth_basic_user_file /etc/nginx/researchtrace-owner.htpasswd;" in owner_block
    assert "$researchtrace_owner_route = 0" in owner_block and "$researchtrace_bad_origin" in owner_block


def test_cloud_mail_inherits_private_runtime_and_persists_jobs():
    compose = (DEPLOY / "docker-compose.yml").read_text(encoding="utf-8")
    assert "/opt/researchtrace/shared/runtime.env" in compose and "RESEARCHTRACE_MAIL_" not in compose
    assert "restart: unless-stopped" in compose and "/opt/researchtrace/shared/library" in compose
    assert "RESEARCHTRACE_MAIL_ENABLED=false" in (DEPLOY / ".env.example").read_text(encoding="utf-8")
