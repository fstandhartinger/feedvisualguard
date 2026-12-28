# FeedVisualGuard

Checks product images and titles against Google Merchant Center image rules before a feed is uploaded.
Live: https://feedvisualguard.decisionmodels.io

- `app/checks.py`: measured facts (size, border, frame share) plus the visual check with `reax-1.5` from Decision Models
- `app/feeds.py`: Google Shopping XML, CSV, TSV and Shopify product lists
- `app/monitor.py`: checks new and changed images of paid accounts and mails a report
- `app/net.py`: outbound requests, public addresses only

Thresholds: 0.75 for "fix", 0.35 for "review", validated on 237 held-out images on 28 December 2026.

Run: `pip install -r requirements-dev.txt && pytest`. Server: `uvicorn app.main:app`. Needs `DM_API_KEY`; Postgres through `DATABASE_URL`, SQLite otherwise.

Copyright productivity-boost.com Betriebs UG (haftungsbeschränkt) & Co. KG. All rights reserved.
