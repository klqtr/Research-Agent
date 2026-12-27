"""Mailbox-verified subscriptions, separate from the shared research workspace."""
from dataclasses import replace
from datetime import timedelta
from email.headerregistry import Address
import hashlib
import hmac
import re
import secrets
import smtplib
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from .mail_digest import BEIJING, DeliveryRejected, next_due, select_digest_papers, send_message, send_smtp, smtp_ready
from .tools import recommend_results, search_arxiv
from .tracking import stamp, utcnow


class SubscriptionRequest(BaseModel):
    email: str = Field(max_length=254)
    action: Literal["save", "remove"]
    topic: str = Field(default="", max_length=120)
    daily_at: str = Field(default="", max_length=5)

    def normalized(self):
        email = self.email.strip().lower()
        if not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", email):
            raise ValueError("请填写单个有效邮箱")
        try:
            Address(addr_spec=email)
        except ValueError:
            raise ValueError("邮箱格式错误") from None
        if self.action == "remove":
            return email, "", ""
        topic = " ".join(self.topic.split())
        if not topic or not any(c.isalnum() for c in topic) or "@" in topic or "://" in topic:
            raise ValueError("请填写研究关键词，不要包含网址或邮箱")
        if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", self.daily_at):
            raise ValueError("请输入北京时间 HH:MM")
        return email, topic, self.daily_at


class Confirmation(SubscriptionRequest):
    challenge: str = Field(pattern=r"^[a-f0-9]{32}$")
    code: str = Field(pattern=r"^[0-9]{8}$")


def proof(challenge, values, code):
    return hashlib.sha256("\0".join((challenge, *values, code)).encode()).hexdigest()


class Subscriptions:
    def __init__(self, repo, settings):
        self.connect = repo.connect
        self.settings = settings
        self.clock = utcnow
        self.search = lambda topic: search_arxiv(topic, 10, newest_revision=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS subscriber_codes(
                    challenge TEXT PRIMARY KEY, mailbox TEXT, proof TEXT, created TEXT, attempts INTEGER);
                CREATE TABLE IF NOT EXISTS subscribers(
                    id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE, topic TEXT, daily_at TEXT,
                    due TEXT, generation INTEGER, status TEXT, retries INTEGER DEFAULT 0);
                CREATE INDEX IF NOT EXISTS subscribers_due ON subscribers(due);
                CREATE TABLE IF NOT EXISTS subscriber_seen(
                    subscriber INTEGER, family TEXT, version INTEGER, PRIMARY KEY(subscriber,family));
            """)

    def request(self, req):
        values = req.normalized()
        email, topic, daily_at = values
        if not smtp_ready(self.settings, sender_only=True):
            raise ValueError("发信服务尚未配置，请稍后再试")
        now = self.clock()
        mailbox = hashlib.sha256(email.encode()).hexdigest()
        challenge = secrets.token_hex(16)
        code = f"{secrets.randbelow(100000000):08d}"
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM subscriber_codes WHERE created<=?", (stamp(now - timedelta(hours=1)),))
            count, latest = db.execute("SELECT count(*), max(created) FROM subscriber_codes WHERE mailbox=?",
                                       (mailbox,)).fetchone()
            if (count >= 3 or (latest and latest > stamp(now - timedelta(minutes=1)))
                    or db.execute("SELECT count(*) FROM subscriber_codes").fetchone()[0] >= 30):
                raise ValueError("验证码请求过于频繁，请稍后再试")
            db.execute("UPDATE subscriber_codes SET attempts=0 WHERE mailbox=?", (mailbox,))
            db.execute("INSERT INTO subscriber_codes VALUES(?,?,?,?,5)",
                       (challenge, mailbox, proof(challenge, values, code), stamp(now)))
        intent = f"订阅或更新每日简报（北京时间 {daily_at}）" if topic else "退订每日简报"
        try:
            send_message(self.settings, email, "ResearchTrace 科研订阅验证",
                         f"你正在申请{intent}。\n验证码 {code}，10 分钟内有效。\n请仅在发起申请的页面输入。如非本人操作，请忽略。")
        except (DeliveryRejected, OSError, smtplib.SMTPException):
            raise ValueError("验证码提交失败，请稍后重试") from None
        return {"challenge": challenge}

    def confirm(self, req):
        values = req.normalized()
        email, topic, daily_at = values
        now = self.clock()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT proof FROM subscriber_codes WHERE challenge=? AND attempts>0 AND created>?",
                             (req.challenge, stamp(now - timedelta(minutes=10)))).fetchone()
            if row and hmac.compare_digest(row["proof"], proof(req.challenge, values, req.code)):
                db.execute("UPDATE subscriber_codes SET attempts=0,proof='' WHERE challenge=?", (req.challenge,))
                if not topic:
                    db.execute("DELETE FROM subscriber_seen WHERE subscriber IN (SELECT id FROM subscribers WHERE email=?)",
                               (email,))
                    db.execute("DELETE FROM subscribers WHERE email=?", (email,))
                    return {"status": "removed"}
                due = next_due(now, "daily", daily_at)
                db.execute("""INSERT INTO subscribers(email,topic,daily_at,due,generation,status)
                    VALUES (?,?,?,?,1,'scheduled') ON CONFLICT(email) DO UPDATE SET
                    topic=excluded.topic,daily_at=excluded.daily_at,due=excluded.due,
                    generation=generation+1,status='scheduled',retries=0""", (email, topic, daily_at, due))
                return {"status": "scheduled", "next_due_at": due}
            # Commit the failed attempt before raising the validation error.
            if row:
                db.execute("UPDATE subscriber_codes SET attempts=attempts-1 WHERE challenge=?", (req.challenge,))
        raise ValueError("验证码错误或已失效，请检查邮箱和订阅设置")

    def tick(self):
        if not smtp_ready(self.settings, sender_only=True):
            return
        now = self.clock()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            job = db.execute("SELECT * FROM subscribers WHERE due<=? ORDER BY due,id LIMIT 1", (stamp(now),)).fetchone()
            if not job:
                return
            key = (job["id"], job["generation"])
            due = next_due(now, "daily", job["daily_at"])
            # Skip yesterday's missed slot if today's is still ahead.
            if now.astimezone(BEIJING).strftime("%H:%M") < job["daily_at"]:
                db.execute("UPDATE subscribers SET due=?,status='scheduled',retries=0 WHERE id=?", (due, job["id"]))
                return
            db.execute("UPDATE subscribers SET due=?, status='preparing' WHERE id=?", (due, job["id"]))
        try:
            results = recommend_results(job["topic"], self.search(job["topic"]), [], [])
        except (OSError, ValueError, httpx.HTTPError):
            retry = stamp(now + timedelta(minutes=10))
            again = job["retries"] < 2 and retry < due
            with self.connect() as db:
                db.execute("""UPDATE subscribers SET due=?,retries=?,status='search_failed'
                              WHERE id=? AND generation=?""",
                           (retry if again else due, job["retries"] + 1 if again else 0, *key))
            return
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("""UPDATE subscribers SET status='sending',retries=0
                                 WHERE id=? AND generation=? AND status='preparing'""", key).rowcount:
                return
            seen = dict(db.execute("SELECT family,version FROM subscriber_seen WHERE subscriber=?", (job["id"],)))
            papers = select_digest_papers(results, seen, now - timedelta(days=1), now)
            db.executemany("INSERT OR REPLACE INTO subscriber_seen VALUES(?,?,?)",
                           ((job["id"], p["family"], p["version"]) for p in papers))
        try:
            send_smtp(replace(self.settings, mail_to=job["email"]), job["topic"], papers, personal=True)
            status = "accepted"
        except DeliveryRejected:
            status = "rejected"
        except (OSError, smtplib.SMTPException):
            status = "uncertain"
        with self.connect() as db:
            db.execute("UPDATE subscribers SET status=? WHERE id=? AND generation=?", (status, *key))
            if status == "rejected":
                for paper in papers:
                    family = paper["family"]
                    db.execute("DELETE FROM subscriber_seen WHERE subscriber=? AND family=? AND version=?",
                               (job["id"], family, paper["version"]))
                    if family in seen and db.execute("SELECT 1 FROM subscribers WHERE id=?", (job["id"],)).fetchone():
                        db.execute("INSERT OR IGNORE INTO subscriber_seen VALUES(?,?,?)",
                                   (job["id"], family, seen[family]))
