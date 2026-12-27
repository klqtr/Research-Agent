"""Opt-in paper digests with durable per-topic schedules and delivery history."""
import json
import re
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage

import httpx

from .tools import recommend_results, search_arxiv
from .tracking import stamp, utcnow

DAYS = {"daily": 1, "weekly": 7}
ARXIV_ID = re.compile(r"https?://(?:export\.)?arxiv\.org/abs/(\d{4}\.\d{4,5})(?:v([1-9]\d{0,5}))?/?")
SEND_WINDOW = timedelta(minutes=10)
BEIJING = timezone(timedelta(hours=8))


def next_due(now, cadence, daily_at):
    if daily_at is None:
        return stamp(now + timedelta(days=DAYS[cadence]))
    local = now.astimezone(BEIJING)
    hour, minute = map(int, daily_at.split(":"))
    target = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return stamp(target if target > local else target + timedelta(days=1))


class DeliveryRejected(Exception):
    """The SMTP server did not accept the message."""


def smtp_ready(settings, *, sender_only=False):
    if not (settings.mail_enabled and settings.mail_host and settings.mail_security in {"ssl", "starttls"}
            and bool(settings.mail_user) == bool(settings.mail_password)):
        return False
    try:
        values = (settings.mail_from,) if sender_only else (settings.mail_from, settings.mail_to)
        addresses = [Address(addr_spec=value) for value in values]
        return 1 <= int(settings.mail_port) <= 65535 and all(address.domain for address in addresses)
    except (ValueError, TypeError, HeaderParseError):
        return False


def select_digest_papers(results, seen, cutoff, now):
    """Use the latest eligible revision per family and keep upstream relevance ranking."""
    by_family = {}
    for result in results:
        match = ARXIV_ID.fullmatch(result.get("url", ""))
        if not match or not result.get("title") or result.get("recommendation_components", {}).get("query_overlap", 0) <= 0:
            continue
        try:
            updated = datetime.fromisoformat(result.get("updated") or result.get("published") or "")
        except ValueError:
            continue
        if updated.tzinfo is None or not cutoff <= updated <= now:
            continue
        family, raw_version = match.groups()
        version = int(raw_version or 0)
        previous = seen.get(family)
        if previous is not None and version <= previous:
            continue
        item = {
            "family": family, "version": version, "updated": stamp(updated),
            "title": " ".join(result["title"].split())[:300],
            "url": f"https://arxiv.org/abs/{family}" + (f"v{version}" if version else ""),
            "kind": "revision" if previous is not None else "new_to_digest",
            "score": result["recommendation_score"],
            "reason": "主题关键词与标题或摘要匹配" + ("，摘要含代码链接" if result.get("code_available") else ""),
        }
        current = by_family.get(family)
        if current is None or version > current["version"]:
            by_family[family] = item
    return sorted(by_family.values(), key=lambda paper: (paper["score"], paper["updated"]), reverse=True)[:5]


def send_smtp(settings, topic, papers, *, personal=False):
    lines = ["来自 arXiv 的主题更新。推荐依据为主题相关性与公开资料线索。", ""]
    if not papers:
        lines.append("本次检索未发现符合条件的新论文或版本更新。明天将继续为你追踪。")
    for index, paper in enumerate(papers, 1):
        label = "版本更新" if paper["kind"] == "revision" else "首次推荐"
        lines.extend([f"{index}. [{label}] {paper['title']}", paper["reason"], paper["url"], ""])
    section = "科研订阅" if personal else "检索与追踪"
    lines.extend(["", f"可在研证「{section}」中修改或关闭此主题的邮件推送。"])
    send_message(settings, settings.mail_to, "ResearchTrace 论文简报 · " + " ".join(topic.split()), "\n".join(lines))


def send_message(settings, recipient, subject, body):
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)

    context = ssl.create_default_context()
    server = None
    submitting = False
    try:
        host, port = settings.mail_host, int(settings.mail_port)
        if settings.mail_security == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=15, context=context)
        else:
            server = smtplib.SMTP(host, port, timeout=15)
            server.starttls(context=context)
        if settings.mail_user:
            server.login(settings.mail_user, settings.mail_password)
        submitting = True
        server.send_message(message)
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused, smtplib.SMTPDataError):
        raise DeliveryRejected from None
    except (OSError, smtplib.SMTPException):
        if submitting:
            raise
        raise DeliveryRejected from None
    finally:
        if server is not None:
            server.close()


class PaperDigestService:
    def __init__(self, watches, settings, search=None, sender=None, clock=None):
        self.watches = watches
        self.settings = settings
        self.search = search or (lambda query: search_arxiv(query, 10, newest_revision=True))
        self.sender = sender or (lambda topic, papers: send_smtp(settings, topic, papers))
        self.clock = clock or utcnow
        with watches.connect() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS paper_digests (
                    watch_id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL,
                    cadence TEXT NOT NULL, next_due_at TEXT, generation INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS paper_digest_runs (
                    id INTEGER PRIMARY KEY, watch_id INTEGER NOT NULL,
                    started_at TEXT NOT NULL, status TEXT NOT NULL, paper_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS paper_digest_items (
                    watch_id INTEGER NOT NULL, family TEXT NOT NULL,
                    version INTEGER NOT NULL, run_id INTEGER NOT NULL,
                    PRIMARY KEY(watch_id, family, version)
                );
            """)
            con.execute("BEGIN IMMEDIATE")
            if "daily_at" not in {row["name"] for row in con.execute("PRAGMA table_info(paper_digests)")}:
                con.execute("ALTER TABLE paper_digests ADD COLUMN daily_at TEXT")

    def subscriptions(self):
        with self.watches.connect() as con:
            rows = con.execute("SELECT watch_id,enabled,cadence,next_due_at,daily_at FROM paper_digests")
            return {row["watch_id"]: dict(row) for row in rows}

    def update(self, watch_id, enabled, cadence, daily_at=None):
        self.watches.get(watch_id)
        if cadence not in DAYS:
            raise ValueError("邮件周期须为每天或每周")
        if daily_at is not None and (cadence != "daily" or not isinstance(daily_at, str)
                                     or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", daily_at)):
            raise ValueError("每日提醒须选择每天，并使用北京时间 HH:MM")
        if enabled and not smtp_ready(self.settings):
            raise ValueError("邮件服务未配置，仍可从站内快照预览")
        due = next_due(self.clock(), cadence, daily_at) if enabled else None
        with self.watches.connect() as con:
            con.execute("""INSERT INTO paper_digests(watch_id,enabled,cadence,next_due_at,generation,daily_at)
                VALUES (?,?,?,?,1,?)
                ON CONFLICT(watch_id) DO UPDATE SET enabled=excluded.enabled,
                cadence=excluded.cadence,next_due_at=excluded.next_due_at,generation=generation+1,
                daily_at=excluded.daily_at WHERE paper_digests.enabled!=excluded.enabled
                OR paper_digests.cadence!=excluded.cadence OR paper_digests.daily_at IS NOT excluded.daily_at""",
                        (watch_id, int(enabled), cadence, due, daily_at))
        return self.subscriptions()[watch_id]

    def history(self, watch_id):
        self.watches.get(watch_id)
        with self.watches.connect() as con:
            return [dict(row) for row in con.execute("""SELECT id,started_at,status,paper_count
                FROM paper_digest_runs WHERE watch_id=? ORDER BY id DESC LIMIT 10""", (watch_id,))]

    def _seen(self, con, watch_id):
        return dict(con.execute("""SELECT family, max(version) FROM paper_digest_items
            WHERE watch_id=? GROUP BY family""", (watch_id,)))

    def preview(self, watch_id):
        snapshot = next((run for run in self.watches.runs(watch_id) if run["status"] == "completed"), None)
        cadence = self.subscriptions().get(watch_id, {}).get("cadence", "weekly")
        now = self.clock()
        with self.watches.connect() as con:
            seen = self._seen(con, watch_id)
        papers = select_digest_papers(snapshot["results"], seen, now - timedelta(days=DAYS[cadence]), now) if snapshot else []
        return {"papers": papers, "snapshot_at": snapshot["finished_at"] if snapshot else None}

    def _claim(self, now):
        with self.watches.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            con.execute("""UPDATE paper_digest_runs SET status=CASE status
                    WHEN 'preparing' THEN 'interrupted' ELSE 'uncertain' END
                WHERE status IN ('preparing','sending') AND started_at<=?""", (stamp(now - SEND_WINDOW),))
            row = con.execute("""SELECT d.*, w.query FROM paper_digests d
                JOIN watches w ON w.id=d.watch_id
                WHERE d.enabled=1 AND d.next_due_at<=? AND NOT EXISTS (
                    SELECT 1 FROM paper_digest_runs r WHERE r.watch_id=d.watch_id
                    AND r.status IN ('preparing','sending'))
                ORDER BY d.next_due_at,d.watch_id LIMIT 1""", (stamp(now),)).fetchone()
            if row is None:
                return None
            due = next_due(now, row["cadence"], row["daily_at"])
            con.execute("UPDATE paper_digests SET next_due_at=? WHERE watch_id=?", (due, row["watch_id"]))
            # Before today's slot, skip missed days instead of sending twice today.
            if row["daily_at"] and datetime.fromisoformat(due).astimezone(BEIJING).date() == now.astimezone(BEIJING).date():
                return None
            cursor = con.execute("INSERT INTO paper_digest_runs(watch_id,started_at,status) VALUES (?,?,'preparing')",
                                 (row["watch_id"], stamp(now)))
            return dict(row) | {"run_id": cursor.lastrowid}

    def _reserve(self, job, results, now):
        with self.watches.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            run = con.execute("SELECT status FROM paper_digest_runs WHERE id=?", (job["run_id"],)).fetchone()
            if run["status"] != "preparing":
                return None
            watch_id = job["watch_id"]
            current = con.execute("SELECT enabled,generation FROM paper_digests WHERE watch_id=?", (watch_id,)).fetchone()
            if not current["enabled"] or current["generation"] != job["generation"]:
                con.execute("UPDATE paper_digest_runs SET status='cancelled' WHERE id=?", (job["run_id"],))
                return None
            papers = select_digest_papers(results, self._seen(con, watch_id),
                                         now - timedelta(days=DAYS[job["cadence"]]), now)
            deliver = bool(papers) or job["daily_at"] is not None
            con.execute("UPDATE paper_digest_runs SET status=?,paper_count=? WHERE id=?",
                        ("sending" if deliver else "empty", len(papers), job["run_id"]))
            con.executemany("INSERT INTO paper_digest_items VALUES (?,?,?,?)",
                            ((watch_id, paper["family"], paper["version"], job["run_id"]) for paper in papers))
            return papers if deliver else None

    def _finish(self, job, before, status):
        with self.watches.connect() as con:
            change = con.execute("UPDATE paper_digest_runs SET status=? WHERE id=? AND status=?",
                                 (status, job["run_id"], before))
            if change.rowcount and status == "rejected":
                con.execute("DELETE FROM paper_digest_items WHERE run_id=?", (job["run_id"],))

    def tick(self):
        if not smtp_ready(self.settings):
            return
        now = self.clock()
        job = self._claim(now)
        if job is None:
            return
        try:
            results = recommend_results(job["query"], self.search(job["query"]), self.watches.store.papers(),
                                        self.watches.store.preference_profile())
        except (OSError, ValueError, httpx.HTTPError):
            self._finish(job, "preparing", "search_failed")
            return
        papers = self._reserve(job, results, self.clock())
        if papers is None:
            return
        try:
            self.sender(job["query"], papers)
        except DeliveryRejected:
            self._finish(job, "sending", "rejected")
        except (OSError, smtplib.SMTPException):
            self._finish(job, "sending", "uncertain")
        else:
            self._finish(job, "sending", "accepted")
