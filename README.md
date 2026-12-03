# Market Morning Brief: setup (free)
1. Create a free account at github.com and a new PUBLIC repository.
2. Upload build.py, tickers.txt, requirements.txt and README.md (Add file > Upload files).
3. Add file > Create new file, name it `.github/workflows/daily.yml`, paste in daily.yml's contents, commit.
4. Settings > Pages > Source: **GitHub Actions**.
5. Optional, for longer margin history on US stocks: Settings > Secrets and variables > Actions >
   New repository secret `SEC_CONTACT`, value: your name and email (the SEC asks for this).
6. Actions tab > Daily brief > Run workflow. Your site is at https://YOURNAME.github.io/REPONAME/

Change stocks by editing tickers.txt. If a run fails, open it in the Actions tab and copy the error.
The watchlist is fixed: it does not search for new cheap stocks.
GitHub can start scheduled runs late, and pauses schedules in public repos after 60 days without activity.
