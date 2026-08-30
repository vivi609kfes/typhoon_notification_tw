#!/usr/bin/env python3
"""TW typhoon / school-work suspension (停班停課) alert notifier.

Polls NCDR's JSONAtomFeed (AlertType=33), and if any entry describes a
currently-active suspension, sends a notification via Slack and/or email.
"""
import os
import re
import smtplib
import sys
from datetime import datetime, timedelta, timezone
from email.mime.text import MIMEText

import requests
from dotenv import load_dotenv

load_dotenv()

NCDR_URL = "https://alerts.ncdr.nat.gov.tw/JSONAtomFeed.ashx?AlertType=33"
SUSPENSION_KEYWORDS = ("放假", "停班", "停課")
TAIPEI_TZ = timezone(timedelta(hours=8))
REQUEST_TIMEOUT = 15


def fetch_feed():
    resp = requests.get(NCDR_URL, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    return resp.json()


def parse_ncdr_datetime(value):
    """Parse NCDR's '2026/8/23 下午 02:10:00' style timestamps (Taipei local)."""
    if not value:
        return None
    match = re.match(
        r"(\d{4})/(\d{1,2})/(\d{1,2})\s+(上午|下午)\s+(\d{1,2}):(\d{2}):(\d{2})",
        value.strip(),
    )
    if not match:
        return None
    year, month, day, meridiem, hour, minute, second = match.groups()
    hour = int(hour)
    if meridiem == "下午" and hour != 12:
        hour += 12
    if meridiem == "上午" and hour == 12:
        hour = 0
    return datetime(
        int(year), int(month), int(day), hour, int(minute), int(second),
        tzinfo=TAIPEI_TZ,
    )


def entry_text(entry):
    summary = entry.get("summary")
    if isinstance(summary, dict):
        summary = summary.get("#text", "")
    return " ".join(str(v) for v in (entry.get("title", ""), summary or ""))


def find_active_suspensions(feed):
    """Return entries that are (a) suspension-related and (b) not yet expired.

    The feed accumulates several days of history under this endpoint, so a
    plain keyword match would fire every single run. Only entries whose
    `expires` is still in the future represent a suspension in effect right
    now.
    """
    entries = feed.get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]

    now = datetime.now(TAIPEI_TZ)
    active = []
    for entry in entries:
        text = entry_text(entry)
        if not any(keyword in text for keyword in SUSPENSION_KEYWORDS):
            continue
        expires = parse_ncdr_datetime(entry.get("expires"))
        if expires is not None and expires < now:
            continue
        active.append(entry)
    return active


def format_message(active_entries):
    lines = ["台灣停班停課通知"]
    for entry in active_entries:
        summary = entry.get("summary")
        if isinstance(summary, dict):
            summary = summary.get("#text", "")
        lines.append(f"- {summary or entry.get('title', '')}")
    return "\n".join(lines)


def notify_slack(message):
    auth_method = os.environ.get("SLACK_AUTH_METHOD", "").strip().lower()
    channel = os.environ.get("SLACK_CHANNEL", "").strip()
    if not channel:
        print("SLACK_CHANNEL not set; skipping Slack notification.", file=sys.stderr)
        return

    if auth_method == "token":
        token = os.environ.get("SLACK_TOKEN", "").strip()
        if not token:
            print("SLACK_TOKEN not set; skipping Slack notification.", file=sys.stderr)
            return
        resp = requests.post(
            "https://slack.com/api/chat.postMessage",
            headers={"Authorization": f"Bearer {token}"},
            json={"channel": channel, "text": message},
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            print(f"Slack (token) API error: {data}", file=sys.stderr)

    elif auth_method == "cookie":
        # Browser-session auth: SLACK_COOKIE packs "<xoxc client token>:<d cookie value>",
        # since posting via a session cookie still requires the workspace's
        # client-side xoxc- token alongside the 'd' session cookie.
        raw = os.environ.get("SLACK_COOKIE", "").strip()
        if not raw or ":" not in raw:
            print(
                "SLACK_COOKIE not set or malformed (expected 'xoxc-token:d-cookie-value'); "
                "skipping Slack notification.",
                file=sys.stderr,
            )
            return
        xoxc_token, d_cookie = raw.split(":", 1)
        resp = requests.post(
            "https://slack.com/api/chat.postMessage",
            headers={
                "Cookie": f"d={d_cookie}",
                "User-Agent": "Mozilla/5.0 (compatible; typhoon-notifier/1.0)",
            },
            data={"token": xoxc_token, "channel": channel, "text": message},
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            print(f"Slack (cookie) API error: {data}", file=sys.stderr)

    else:
        print(
            f"Unknown or unset SLACK_AUTH_METHOD={auth_method!r}; skipping Slack notification.",
            file=sys.stderr,
        )


def notify_email(message):
    if os.environ.get("ENABLE_EMAIL", "").strip().lower() != "true":
        return

    host = os.environ.get("EMAIL_SMTP_HOST", "").strip()
    port = os.environ.get("EMAIL_SMTP_PORT", "").strip()
    user = os.environ.get("EMAIL_USER", "").strip()
    password = os.environ.get("EMAIL_PASSWORD", "").strip()
    to_addr = os.environ.get("EMAIL_TO", "").strip()

    if not all([host, port, user, password, to_addr]):
        print("Email enabled but missing SMTP settings; skipping email.", file=sys.stderr)
        return

    msg = MIMEText(message, _charset="utf-8")
    msg["Subject"] = "台灣停班停課通知"
    msg["From"] = user
    msg["To"] = to_addr

    with smtplib.SMTP(host, int(port), timeout=REQUEST_TIMEOUT) as smtp:
        smtp.starttls()
        smtp.login(user, password)
        smtp.sendmail(user, [to_addr], msg.as_string())


def main():
    feed = fetch_feed()
    active_entries = find_active_suspensions(feed)
    if not active_entries:
        return  # exit quietly, no notification

    message = format_message(active_entries)
    notify_slack(message)
    notify_email(message)


if __name__ == "__main__":
    main()
