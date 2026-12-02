# CeraVe daily price and rating scraper

MKTG 539, Assignment 2, Task 1. Scrapes 5 CeraVe products at Dermstore, Pasteur Pharmacy and Poshmark once a day at 9:35 PM Eastern (02:35 UTC) using GitHub Actions.

| File | What it is |
|---|---|
| `scrape_daily.py` | The scraper (same products and rules as Assignment 1) |
| `.github/workflows/daily_scrape.yml` | The schedule |
| `data/prices_daily.csv` | 15 rows appended per run |
| `data/poshmark_listings_daily.csv` | Every Poshmark listing behind each median, per run |
| `logs/run_log.csv` | One line per run: time, prices found, errors |
| `data/day0_baseline_2026-11-20.csv` | Assignment 1 run (Day 0 baseline) |
