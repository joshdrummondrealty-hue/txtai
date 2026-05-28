"""
Notion Setup — creates the Conference Intelligence OS workspace.

Usage:
    NOTION_TOKEN=secret_xxx NOTION_PARENT_PAGE_ID=<page-id> python notion_setup.py

NOTION_PARENT_PAGE_ID: the ID of the Notion page where you want the databases created.
Get it from the URL: notion.so/<workspace>/<PAGE_ID>
"""

import os
import sys
import json
import urllib.request
import urllib.error

TOKEN    = os.getenv("NOTION_TOKEN", "")
PARENT   = os.getenv("NOTION_PARENT_PAGE_ID", "")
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


def create_database(title: str, properties: dict) -> dict:
    return notion_post("/databases", {
        "parent": {"type": "page_id", "page_id": PARENT},
        "title": [{"type": "text", "text": {"content": title}}],
        "properties": properties,
    })


def make_select(options: list[str]) -> dict:
    return {
        "select": {
            "options": [{"name": o, "color": "default"} for o in options]
        }
    }


def make_multi_select(options: list[str]) -> dict:
    return {
        "multi_select": {
            "options": [{"name": o, "color": "default"} for o in options]
        }
    }


DATABASES = {
    "Friction Log": {
        "Name": {"title": {}},
        "Problem": {"rich_text": {}},
        "Who Mentioned It": {"rich_text": {}},
        "Industry Segment": make_select(["Land", "Residential", "Commercial", "Finance", "Tech"]),
        "Frequency": make_select(["Once", "2-3x", "4+ times"]),
        "Potential Solution": {"rich_text": {}},
        "AI Solvable?": make_select(["Yes", "Partial", "No"]),
        "Conference": {"rich_text": {}},
        "Date": {"date": {}},
        "Notes": {"rich_text": {}},
    },
    "Trends": {
        "Trend": {"title": {}},
        "Description": {"rich_text": {}},
        "Source": {"rich_text": {}},
        "Importance": make_select(["High", "Medium", "Low"]),
        "Repeated?": {"checkbox": {}},
        "Conference": {"rich_text": {}},
        "Date": {"date": {}},
        "Notes": {"rich_text": {}},
    },
    "Relationships": {
        "Name": {"title": {}},
        "Company / Role": {"rich_text": {}},
        "Why Important": {"rich_text": {}},
        "Follow-Up Needed": {"checkbox": {}},
        "Follow-Up By": {"date": {}},
        "Status": make_select(["New", "Messaged", "Call Scheduled", "Ongoing", "Closed"]),
        "Conference": {"rich_text": {}},
        "LinkedIn / Contact": {"url": {}},
        "Notes": {"rich_text": {}},
    },
    "AI Opportunities": {
        "Workflow Problem": {"title": {}},
        "Current Pain": {"rich_text": {}},
        "Possible Automation": {"rich_text": {}},
        "Tools That Could Help": make_multi_select(["Claude", "ChatGPT", "Zapier", "Notion", "Power Automate", "Custom"]),
        "Difficulty": make_select(["Easy", "Medium", "Hard"]),
        "Business Potential": make_select(["High", "Medium", "Low"]),
        "Status": make_select(["Idea", "Prototyping", "Live", "Shelved"]),
        "Notes": {"rich_text": {}},
    },
    "Content Pipeline": {
        "Hook / Phrase": {"title": {}},
        "Context": {"rich_text": {}},
        "Content Type": make_select(["Post", "Video", "Newsletter", "Speaking Topic", "Blog"]),
        "Platform": make_multi_select(["LinkedIn", "Instagram", "Email", "Podcast", "Conference"]),
        "Status": make_select(["Raw", "Draft", "Scheduled", "Published"]),
        "Source Conference": {"rich_text": {}},
        "Notes": {"rich_text": {}},
    },
}


def main():
    if not TOKEN or not PARENT:
        print("ERROR: Set NOTION_TOKEN and NOTION_PARENT_PAGE_ID env vars.")
        sys.exit(1)

    print(f"Creating Conference Intelligence OS databases under page {PARENT}...\n")

    results = {}
    for name, props in DATABASES.items():
        print(f"  Creating: {name}...")
        try:
            db = create_database(name, props)
            results[name] = db["id"]
            print(f"    ✓ {db['id']}")
        except RuntimeError as e:
            print(f"    ✗ {e}")

    print("\nDone. Database IDs:")
    for name, db_id in results.items():
        print(f"  {name}: {db_id}")

    ids_path = "notion_database_ids.json"
    with open(ids_path, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nSaved to {ids_path} — use these in notion_sync.py")


if __name__ == "__main__":
    main()
