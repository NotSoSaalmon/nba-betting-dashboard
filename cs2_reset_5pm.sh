#!/bin/bash
cd /Users/rasheedwhiters/nba_project || exit 1
/Users/rasheedwhiters/nba_project/venv/bin/python fetch_cs2_chrome.py
git add cs2_odds.csv
git commit -m "5:00 PM CST daily CS2 overnight board reset" || true
git push origin main || true
