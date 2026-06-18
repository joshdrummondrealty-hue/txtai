# Lauren Conference Intelligence OS

A repeatable framework for turning conferences into content authority, referrals, speaking leverage, and business development.

## What's here

```
conference-intelligence/
├── capture/
│   └── index.html          # Standalone mobile capture app (no install needed)
└── backend/
    ├── main.py             # FastAPI + txtai — stores, searches, synthesizes notes
    ├── notion_setup.py     # Creates Notion databases (run once)
    ├── notion_sync.py      # Pushes sessions into Notion
    └── requirements.txt
```

## Phase 1 — Capture App (no server needed)

Open `capture/index.html` on any device. Works fully offline. Data persists in the browser.

**Six capture categories:**
1. **Trends** — What's changing? (seller concerns, financing shifts, AI adoption)
2. **Friction** — What are people struggling with? (opportunity lives here)
3. **Language** — What phrases do people repeat? (becomes content hooks)
4. **People** — Who is worth following up with?
5. **AI / System Opportunity** — What could templates or automation improve?
6. **Follow-Up Action** — Who needs a message? What to post?

**Per session:** name your event and session moment, type quick notes, tap **Copy This Session** at the end of each session. Paste into Notes, OneNote, or email yourself.

**Export tab:** copies all sessions, or downloads a `.txt` file. Also provides an AI synthesis prompt you can paste into Claude or ChatGPT.

## Phase 2 — AI Synthesis (txtai backend)

### Setup

```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

Open [http://localhost:8000](http://localhost:8000)

### Endpoints

| Method | Path | Description |
|--------|------|-------------|
| POST | `/session` | Store/update a session and index it |
| GET | `/sessions` | List all sessions |
| DELETE | `/sessions/{id}` | Remove a session |
| POST | `/search` | Semantic search across notes |
| POST | `/synthesize` | AI pattern synthesis via LLM |
| GET | `/patterns` | Quick frequency counts (no LLM) |
| GET | `/export` | Plain text export of all sessions |

### Synthesize example

```bash
curl -X POST http://localhost:8000/synthesize \
  -H "Content-Type: application/json" \
  -d '{"query": "what friction do brokers repeat most?", "top_k": 10}'
```

## Phase 3 — Notion Integration

### Step 1: Create Notion databases (run once)

```bash
export NOTION_TOKEN=secret_xxx
export NOTION_PARENT_PAGE_ID=<your-page-id>
python notion_setup.py
```

This creates five databases inside your Notion page:
- **Friction Log** — tracked pain points with frequency and solution fields
- **Trends** — market and industry shifts
- **Relationships** — contacts with follow-up tracking
- **AI Opportunities** — workflow improvements with difficulty/potential ratings
- **Content Pipeline** — language hooks → post/video/speaking drafts

### Step 2: Sync sessions to Notion

```bash
export NOTION_TOKEN=secret_xxx
python notion_sync.py --sessions-file ../data/sessions.json
```

Sync a single session:
```bash
python notion_sync.py --session-id 1717000000000
```

## The Mission

> Do not try to solve every problem at the conference.  
> Capture repeated patterns.  
> Repeated complaints become monetizable opportunities.
