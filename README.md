# The Efficient Firm · Sales pipeline

A Streamlit app for running The Efficient Firm's outreach from first touch to paid work. It replaces the "Outreach Tracker" Google Sheet and keeps its rules: the 6-step sequence, the Today list, the weekly scorecard and opportunity sizing.

| Page | What it does |
|---|---|
| **Today** | Everyone due today or overdue, with a one-click touch logger. Logging step 1 moves a Prospect to Contacted; outcomes like "Booked free hour" suggest the next stage. |
| **Pipeline** | Board by stage, an editable table (save edits in bulk) and an Add-a-firm form. Filters by segment, town and stage. |
| **Firm** | Everything about one firm: details, deal value, touch history, stage changes and the email drafter. |
| **Touch log** | Every touch, with filters and undo. |
| **Conversion dashboard** | Funnel, stage-to-stage conversion, weekly touches, free hours, wins and revenue, and results by segment and source. |
| **Weekly scorecard** | This week against the targets, and the last few weeks colored green or red. |
| **Google Ads** | Spend, clicks, CTR, CPC and conversions, budget pacing, and cost per lead and per client for firms whose source is "Google Ads". |
| **Lead finder** | Re-runs the saved searches to add new firms, or a one-off Google Maps search by category and town. Duplicates and national chains are skipped. |
| **Drop-in map** | Firms due a visit, colored by stage and sized by opportunity, with a one-click Google Maps route from home. |
| **Settings** | Sequence, targets, sizing assumptions, dropdown lists, your business details and ad budget. |

The email drafter reads the firm's website and drafts a short personal email with Claude. **It never sends anything.** You send it yourself, then log the touch.

## Setup (about 30 minutes)

### 1. Database (Supabase, free tier)
1. Create a project at [supabase.com](https://supabase.com). Save the database password.
2. Project Settings → Database → Connection string → **Session pooler**. Copy the URI and put your password in it.
3. Nothing else to run: on first launch the app shows a **Set up now** screen that creates the tables and builds your prospect list fresh from Google Maps (the saved searches on Settings → Lead sources, run in each nearby town, national chains filtered out), then schedules the firms a set number per week. The **Lead finder** page re-runs the same searches any time to add new firms. A CSV import is still available on Settings → Import firms. To do it from your computer instead:
   ```bash
   pip install -r requirements.txt
   DATABASE_URL="postgresql://postgres.xxxx:PASSWORD@aws-0-us-east-1.pooler.supabase.com:5432/postgres" \
     python scripts/import_seed.py --firms path/to/firms.csv
   ```
   Re-running it is safe: firms that already exist are skipped. `--reset` wipes everything and reloads. More firms can be imported later on Settings → Import firms.

The schema turns on row level security for every table, so Supabase's public REST API can't read your data. The app connects with the database login, which isn't affected.

### 2. Deploy (Streamlit Community Cloud, free)
1. Go to [share.streamlit.io](https://share.streamlit.io), sign in with GitHub, click **Create app**, choose this repo, branch `main`, file `app.py`.
2. Advanced settings → **Secrets**: paste the contents of `.streamlit/secrets.toml.example` with your real values. The `[defaults]` section holds your home address and name, so they stay out of this public repo and can still be changed on the Settings page.
3. The repository is public, so the app is too: the `[app] password` in secrets is what keeps it closed. Use a long one. All business data lives in Supabase, never in the repo.

### 3. Optional keys
- **Email drafter:** an Anthropic API key from console.anthropic.com → `[anthropic] api_key`.
- **Outlook drafts (optional):** *Open in Outlook* needs nothing. For one-click *Save to Outlook drafts*: an Entra app registration (Web redirect URI = the app URL; delegated Graph `Mail.ReadWrite`, `offline_access`, `User.Read`) → `[microsoft]` tenant_id, client_id, client_secret, redirect_uri, then **Connect Outlook** on a Firm page. It only reaches your own mailbox and has no send call.
- **Lead finder:** in Google Cloud console, create a project, enable **Places API (New)**, create an API key restricted to that API → `[google] places_api_key`. Google gives a monthly free usage credit; a search costs a few cents beyond it.

### 4. Google Ads sync
No developer token needed: a script that runs inside your Google Ads account sends the numbers to Supabase each day.
1. Supabase → Project Settings → API: copy the **Project URL** and the **publishable** key (or the legacy **anon public** key).
2. Google Ads → Tools → Bulk actions → **Scripts** → **+** → paste `scripts/google_ads_sync.js`.
3. Fill in `SUPABASE_URL` and `SUPABASE_KEY`, click **Authorize**, then **Preview**. The log should say "Synced N campaign-days".
4. Save, and set **Frequency: Daily**.
5. In the app, Settings → "You and your business": enter your monthly ad budget for pacing.

The anon key can only call the `sync_ads` function, which upserts ad stats. It can't read or change anything else.

When a lead comes from an ad, set the firm's **Source** to "Google Ads" so the Ads page can show cost per lead and per client.

## Run locally
```bash
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml   # fill in
streamlit run app.py
python -m pytest -q   # tests for the sequence, sizing and scorecard rules
```

## How the rules work
- **Sequence:** day 1 email, day 3 LinkedIn, day 5 call, day 8 drop-in, day 12 email, day 20 closing email, counted from the first email. Steps that land on a weekend move to Monday (Settings → skip weekends).
- **Due date:** a typed next action and date always win. Before the sequence starts, a typed date sets the start day. Otherwise the due date is the next sequence step.
- **Opportunity:** weighted value = estimated first-year value for the staff size × segment fit (1–3) ÷ 3. Both tables are on the Settings page.

## Project layout
```
app.py                  navigation and password gate
views/                  one file per page
lib/db.py               Postgres reads and writes
lib/pipeline.py         sequence, due dates, sizing, scorecard, funnel (pure pandas, tested)
lib/drafter.py          website reader and Claude email drafter (prompt, AI-tell checks)
lib/outlook.py          saves drafts to Outlook through Microsoft Graph
lib/places.py           Google Places search
db/schema.sql           tables, RLS, sync_ads function
db/seed/                firms exported from the Sheet, default settings
scripts/import_seed.py  create schema and load seed
scripts/google_ads_sync.js  paste into Google Ads Scripts
tests/                  unit tests
```
