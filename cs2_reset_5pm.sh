#!/bin/bash
cd /Users/rasheedwhiters/nba_project || exit 1
/Users/rasheedwhiters/nba_project/venv/bin/python fetch_pandascore_vetoes.py && ~/nba_project/venv/bin/python fetch_cs2_chrome.py && ~/nba_project/venv/bin/python fetch_esports_chrome.py
git add -f cs2_odds.csv cs2_team_maps.csv cs2_player_maps.csv lol_odds.csv valorant_odds.csv
git commit -m "5:00 PM CST daily CS2 overnight board reset" || true
git push origin main || true
