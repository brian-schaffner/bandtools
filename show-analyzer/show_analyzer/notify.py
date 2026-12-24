"""Email the finished set list over SMTP (same SMTP_* secrets as the day-schedule emails)."""

from __future__ import annotations

import html
import os
import smtplib
from collections import Counter
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from .store import ShowRecord
from .timecode import format_timecode

STATUS_WORD = {"complete": "ready", "partial": "partly ready", "error": "failed"}


def subject_for(record: ShowRecord) -> str:
    return f"Show analysis {STATUS_WORD.get(record['status'], record['status'])}: {record['name']} ({record['show_date']})"


def _singer_line(record: ShowRecord) -> str:
    counts = Counter(song["lead_singer"] for s in record["sets"] for song in s["songs"])
    return ", ".join(f"{name} {n}" for name, n in counts.most_common())


def render_text(record: ShowRecord, dashboard_url: str) -> str:
    lines = [f"{record['name']} — {record['show_date']}", ""]
    if record.get("error"):
        lines += [f"Problem: {record['error']}", ""]
    for s in record["sets"]:
        header = f"{s['label']} ({s['file_name']})"
        if s.get("duration_sec"):
            header += f", {format_timecode(s['duration_sec'])}"
        lines.append(header)
        if s["status"] == "error":
            lines.append(f"  Could not analyze: {s['error']}")
        for song in s["songs"]:
            lines.append(
                f"  {song['set_position']:>2}. {song['title']} — {song['artist']}"
                f"  [{song['key']}]  {song['lead_singer']}"
            )
        lines.append("")
    if singers := _singer_line(record):
        lines += [f"Lead vocals: {singers}", ""]
    lines.append(f"Full analysis: {dashboard_url}")
    return "\n".join(lines)


def render_html(record: ShowRecord, dashboard_url: str) -> str:
    e = html.escape
    parts = [f"<h2 style='margin:0 0 4px'>{e(record['name'])}</h2><div style='color:#666'>{e(record['show_date'])}</div>"]
    if record.get("error"):
        parts.append(f"<p style='color:#b42318'><strong>Problem:</strong> {e(record['error'])}</p>")
    for s in record["sets"]:
        length = f" · {format_timecode(s['duration_sec'])}" if s.get("duration_sec") else ""
        parts.append(f"<h3 style='margin:20px 0 6px'>{e(s['label'])}<span style='color:#666;font-weight:normal'>{length}</span></h3>")
        if s["status"] == "error":
            parts.append(f"<p style='color:#b42318'>Could not analyze: {e(s['error'] or '')}</p>")
            continue
        rows = "".join(
            "<tr>"
            f"<td style='padding:3px 8px;color:#666'>{song['set_position']}</td>"
            f"<td style='padding:3px 8px'><strong>{e(song['title'])}</strong><br><span style='color:#666'>{e(song['artist'])}</span></td>"
            f"<td style='padding:3px 8px'>{e(song['key'])}</td>"
            f"<td style='padding:3px 8px'>{e(song['lead_singer'])}</td>"
            "</tr>"
            for song in s["songs"]
        )
        parts.append(
            "<table style='border-collapse:collapse;font-size:14px'>"
            "<tr style='text-align:left;color:#666'><th style='padding:3px 8px'>#</th><th style='padding:3px 8px'>Song</th>"
            "<th style='padding:3px 8px'>Key</th><th style='padding:3px 8px'>Singer</th></tr>"
            f"{rows}</table>"
        )
    if singers := _singer_line(record):
        parts.append(f"<p><strong>Lead vocals:</strong> {e(singers)}</p>")
    parts.append(f"<p><a href='{e(dashboard_url)}'>Open the full analysis</a></p>")
    return f"<div style='font-family:-apple-system,Segoe UI,sans-serif;line-height:1.4'>{''.join(parts)}</div>"


def send_show_email(record: ShowRecord, to: str, dashboard_url: str) -> None:
    host = os.getenv("SMTP_HOST", "").strip()
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "").strip()
    if not host or not to:
        raise RuntimeError("Email is not configured (set SMTP_HOST and SHOW_ANALYZER_NOTIFY_EMAIL).")

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject_for(record)
    msg["From"] = os.getenv("EMAIL_FROM", user or "band-tools@localhost").strip()
    msg["To"] = to
    msg.attach(MIMEText(render_text(record, dashboard_url), "plain", "utf-8"))
    msg.attach(MIMEText(render_html(record, dashboard_url), "html", "utf-8"))

    smtp_cls = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
    with smtp_cls(host, port, timeout=30) as server:
        if smtp_cls is smtplib.SMTP:
            server.starttls()
        if user and password:
            server.login(user, password)
        server.sendmail(msg["From"], [a.strip() for a in to.split(",") if a.strip()], msg.as_string())
