"""
Notion Sync — push captured sessions from the backend into Notion databases.

Usage:
    NOTION_TOKEN=secret_xxx python notion_sync.py --sessions-file ../data/sessions.json

Requires notion_database_ids.json (created by notion_setup.py).
"""

import argparse
import json
import os
import sys
import urllib.request
import urllib.error
from pathlib import Path

TOKEN    = os.getenv("NOTION_TOKEN", "")
BASE_URL = "https://api.notion.com/v1"

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Notion-Version": "2022-06-28",
    "Content-Type": "application/json",
}


def notion_post(endpoint: str, payload: dict) -> dict:
    data = json.dumps(payload).encode()
    req = urllib.request.Request(f"{BASE_URL}{endpoint}", data=data, headers=HEADERS, method="POST")
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        raise RuntimeError(f"Notion API error {e.code}: {body}") from e


def text_prop(value: str) -> dict:
    return {"rich_text": [{"type": "text", "text": {"content": (value or "")[:2000]}}]}


def title_prop(value: str) -> dict:
    return {"title": [{"type": "text", "text": {"content": (value or "Untitled")[:2000]}}]}


def select_prop(value: str) -> dict:
    return {"select": {"name": value}} if value else {"select": None}


def checkbox_prop(value: bool) -> dict:
    return {"checkbox": bool(value)}


def date_prop(iso: str) -> dict:
    return {"date": {"start": iso[:10]}} if iso else {"date": None}


def create_page(db_id: str, properties: dict) -> dict:
    return notion_post("/pages", {
        "parent": {"database_id": db_id},
        "properties": properties,
    })


def sync_session(session: dict, db_ids: dict) -> dict:
    report = {}

    event      = session.get("event", "")
    sess_name  = session.get("sessionName", "")
    timestamp  = session.get("timestamp", "")
    context    = f"{event} / {sess_name}"

    # ── Friction ──────────────────────────────────────────────────
    if friction := (session.get("friction") or "").strip():
        friction_db = db_ids.get("Friction Log")
        if friction_db:
            try:
                create_page(friction_db, {
                    "Name":         title_prop(f"[{context}] Friction"),
                    "Problem":      text_prop(friction),
                    "Conference":   text_prop(event),
                    "Date":         date_prop(timestamp),
                    "Frequency":    select_prop("Once"),
                })
                report["friction"] = "synced"
            except RuntimeError as e:
                report["friction"] = f"error: {e}"

    # ── Trends ────────────────────────────────────────────────────
    if trends := (session.get("trends") or "").strip():
        trends_db = db_ids.get("Trends")
        if trends_db:
            try:
                create_page(trends_db, {
                    "Trend":       title_prop(f"[{context}] Trend"),
                    "Description": text_prop(trends),
                    "Conference":  text_prop(event),
                    "Date":        date_prop(timestamp),
                    "Importance":  select_prop("Medium"),
                    "Repeated?":   checkbox_prop(False),
                })
                report["trends"] = "synced"
            except RuntimeError as e:
                report["trends"] = f"error: {e}"

    # ── Language → Content Pipeline ───────────────────────────────
    if language := (session.get("language") or "").strip():
        content_db = db_ids.get("Content Pipeline")
        if content_db:
            try:
                create_page(content_db, {
                    "Hook / Phrase":    title_prop(language[:100]),
                    "Context":          text_prop(language),
                    "Content Type":     select_prop("Post"),
                    "Status":           select_prop("Raw"),
                    "Source Conference": text_prop(event),
                })
                report["language"] = "synced"
            except RuntimeError as e:
                report["language"] = f"error: {e}"

    # ── People → Relationships ─────────────────────────────────────
    if people := (session.get("people") or "").strip():
        rel_db = db_ids.get("Relationships")
        if rel_db:
            try:
                create_page(rel_db, {
                    "Name":            title_prop(f"[{context}] Contact"),
                    "Why Important":   text_prop(people),
                    "Conference":      text_prop(event),
                    "Follow-Up Needed": checkbox_prop(True),
                    "Status":          select_prop("New"),
                })
                report["people"] = "synced"
            except RuntimeError as e:
                report["people"] = f"error: {e}"

    # ── AI Opportunity ────────────────────────────────────────────
    if ai_opp := (session.get("aiOpportunity") or "").strip():
        ai_db = db_ids.get("AI Opportunities")
        if ai_db:
            try:
                create_page(ai_db, {
                    "Workflow Problem":    title_prop(f"[{context}] Opportunity"),
                    "Possible Automation": text_prop(ai_opp),
                    "Difficulty":         select_prop("Medium"),
                    "Business Potential": select_prop("Medium"),
                    "Status":             select_prop("Idea"),
                })
                report["aiOpportunity"] = "synced"
            except RuntimeError as e:
                report["aiOpportunity"] = f"error: {e}"

    return report


def main():
    parser = argparse.ArgumentParser(description="Sync captured sessions to Notion")
    parser.add_argument("--sessions-file", default="../data/sessions.json")
    parser.add_argument("--db-ids-file",   default="notion_database_ids.json")
    parser.add_argument("--session-id",    type=int, default=None,
                        help="Sync a single session by ID (default: all)")
    args = parser.parse_args()

    if not TOKEN:
        print("ERROR: Set NOTION_TOKEN env var.")
        sys.exit(1)

    sessions_path = Path(args.sessions_file)
    if not sessions_path.exists():
        print(f"ERROR: {sessions_path} not found. Capture some sessions first.")
        sys.exit(1)

    db_ids_path = Path(args.db_ids_file)
    if not db_ids_path.exists():
        print(f"ERROR: {db_ids_path} not found. Run notion_setup.py first.")
        sys.exit(1)

    sessions = json.loads(sessions_path.read_text())
    db_ids   = json.loads(db_ids_path.read_text())

    if args.session_id:
        sessions = [s for s in sessions if s["id"] == args.session_id]
        if not sessions:
            print(f"No session with id={args.session_id}")
            sys.exit(1)

    print(f"Syncing {len(sessions)} session(s) to Notion...\n")
    for s in sessions:
        label = f"{s.get('event', '?')} / {s.get('sessionName', '?')} [{s['id']}]"
        print(f"  {label}")
        result = sync_session(s, db_ids)
        for field, status in result.items():
            print(f"    {field}: {status}")

    print("\nSync complete.")


if __name__ == "__main__":
    main()
