"""Slack and Discord payload builders for cohort alerts and deadline reminders."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class CohortAlert:
    title: str
    message: str
    due_label: str
    url: str = ""
    severity: str = "info"


def build_slack_payload(alert: CohortAlert) -> Dict[str, object]:
    link = f"\n<{alert.url}|Open in Placement Prep>" if alert.url else ""
    return {
        "text": f"[{alert.severity.upper()}] {alert.title} — due {alert.due_label}",
        "blocks": [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": f"*{alert.title}* (`{alert.due_label}`)\n{alert.message}{link}",
                },
            }
        ],
    }


def build_discord_payload(alert: CohortAlert) -> Dict[str, object]:
    color_map = {"info": 3447003, "warning": 15844367, "urgent": 15158332}
    embed: Dict[str, object] = {
        "title": alert.title,
        "description": alert.message,
        "color": color_map.get(alert.severity.lower(), 3447003),
        "fields": [{"name": "Deadline", "value": alert.due_label, "inline": True}],
    }
    if alert.url:
        embed["url"] = alert.url
    return {"embeds": [embed]}
