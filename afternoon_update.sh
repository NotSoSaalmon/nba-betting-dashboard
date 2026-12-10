#!/bin/bash
cd /Users/rasheedwhiters/nba_project
/Users/rasheedwhiters/nba_project/venv/bin/python -c 'import pandas as pd; p="slip_history.csv"; df=pd.read_csv(p); df[df["Status"] != "PENDING"].to_csv(p, index=False)'
/Users/rasheedwhiters/nba_project/venv/bin/python fetch_injuries.py
/Users/rasheedwhiters/nba_project/venv/bin/python fetch_odds.py
/Users/rasheedwhiters/nba_project/venv/bin/python slip_tracker.py
/Users/rasheedwhiters/nba_project/venv/bin/python /Users/rasheedwhiters/nba_project/fetch_cs2_chrome.py || true
git add *.csv
git commit -m "Automated 5:30 PM pre-tip injury and PrizePicks refresh"
git push origin main
