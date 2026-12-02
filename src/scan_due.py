#!/usr/bin/env python3
"""Idempotent daily GitHub schedule gate for Opera+ Funding.

GitHub may delay or drop scheduled workflow events. A morning trigger and
one fallback are configured on weekdays; a successful scan is needed only
once per Europe/Rome calendar day. Push/dispatch still run immediately.
"""
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
ROME=ZoneInfo("Europe/Rome")


def should_run(event_name, report, now=None):
    """Unknown or corrupt timestamps fail open, never hide a missed daily run."""
    if event_name!="schedule":
        return True
    now=now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now=now.replace(tzinfo=timezone.utc)
    try:
        checked=report.get("checked_at") if isinstance(report,dict) else None
        last=datetime.fromisoformat(str(checked).replace("Z","+00:00"))
        if last.tzinfo is None or last>now:
            return True
        return last.astimezone(ROME).date()!=now.astimezone(ROME).date()
    except (TypeError,ValueError,OverflowError):
        return True


def can_reuse_published(report, rows, pending_rows, now=None):
    """A same-day timestamp alone does not establish a successful acquisition."""
    from scan_integrity import validate_scan
    if should_run("schedule",report,now):
        return False
    sources=report.get("sources")
    if (not isinstance(sources,list) or not sources or
            any(not isinstance(s,dict) or s.get("ok") is not True for s in sources)):
        return False
    # Same Europe/Rome day is already required above. Allow a 25-hour DST day.
    return not validate_scan(rows,report,now=now,max_age_minutes=26*60,
                             pending_rows=pending_rows)


def main():
    event=os.environ.get("GITHUB_EVENT_NAME","")
    due=True
    if event=="schedule":
        try:
            report=json.loads((ROOT/"data/scan-status.json").read_text(encoding="utf-8"))
            rows=json.loads((ROOT/"data/opportunities.json").read_text(encoding="utf-8"))
            pending=ROOT/"data/pending-opportunities.json"
            pending_rows=json.loads(pending.read_text(encoding="utf-8")) if pending.exists() else []
            due=not can_reuse_published(report,rows,pending_rows)
        except (OSError,ValueError,TypeError,AttributeError,KeyError):
            # An unreadable or malformed checkpoint must never suppress recovery.
            due=True
    print("run_scan="+("true" if due else "false"))
    print("Opera+ Funding: "+("daily scan due" if due else "successful scan already recorded today"),
          file=sys.stderr)


if __name__=="__main__":
    main()
