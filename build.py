"""Builds site/index.html. Missing data is shown as n/a, never estimated."""
import calendar, datetime as dt, html, math, os, statistics, time
from zoneinfo import ZoneInfo

INDEXES = {"S&P 500": "^GSPC", "Dow": "^DJI", "Nasdaq": "^IXIC", "S&P/TSX": "^GSPTSE",
           "Oil (WTI)": "CL=F", "Bitcoin": "BTC-USD"}
FEEDS = {
    "Politics that could move markets":
        "https://news.google.com/rss/search?q=(tariffs+OR+%22Federal+Reserve%22+OR+%22Bank+of+Canada%22+OR+Congress)+markets+when:1d&hl=en-CA&gl=CA&ceid=CA:en",
    "Market headlines":
        "https://news.google.com/rss/search?q=stock+market+today+when:1d&hl=en-CA&gl=CA&ceid=CA:en",
}

def get(df, col, *names):
    """Value from a statement (columns newest first); None if absent."""
    for n in names:
        if df is not None and n in df.index and col < df.shape[1]:
            v = df.loc[n].iloc[col]
            if v == v and v is not None:
                return float(v)
    return None

def year(inc, bal, cf, i):
    f = lambda df, *n: get(df, i, *n)
    d = dict(sales=f(inc, "Total Revenue"), gp=f(inc, "Gross Profit"),
             ni=f(inc, "Net Income"), sga=f(inc, "Selling General And Administration"),
             assets=f(bal, "Total Assets"), ca=f(bal, "Current Assets"),
             cl=f(bal, "Current Liabilities"), ar=f(bal, "Accounts Receivable", "Receivables"),
             ppe=f(bal, "Net PPE"), debt=f(bal, "Long Term Debt And Capital Lease Obligation", "Long Term Debt"),
             equity=f(bal, "Stockholders Equity"), shares=f(bal, "Ordinary Shares Number", "Share Issued"),
             cfo=f(cf, "Operating Cash Flow"), dep=f(cf, "Depreciation And Amortization", "Depreciation Amortization Depletion"))
    return d

def fscore(t, p, pp):
    """Piotroski F-score (0-9). pp supplies opening assets for the prior year."""
    try:
        roa, roa0 = t["ni"]/p["assets"], p["ni"]/pp["assets"]
        tests = [roa > 0, t["cfo"] > 0, roa > roa0, t["cfo"] > t["ni"],
                 t["debt"]/((t["assets"]+p["assets"])/2) <= p["debt"]/((p["assets"]+pp["assets"])/2),
                 t["ca"]/t["cl"] > p["ca"]/p["cl"], t["shares"] <= p["shares"],
                 t["gp"]/t["sales"] > p["gp"]/p["sales"],
                 t["sales"]/p["assets"] > p["sales"]/pp["assets"]]
        return sum(tests)
    except (TypeError, ZeroDivisionError, KeyError):
        return None

def beneish(t, p):
    """Beneish 8-variable M-score and the probit probability of manipulation."""
    try:
        dsri = (t["ar"]/t["sales"]) / (p["ar"]/p["sales"])
        gmi = (p["gp"]/p["sales"]) / (t["gp"]/t["sales"])
        soft = lambda y: 1 - (y["ca"] + y["ppe"]) / y["assets"]
        aqi = soft(t)/soft(p)
        sgi = t["sales"]/p["sales"]
        rate = lambda y: y["dep"]/(y["dep"]+y["ppe"])
        depi = rate(p)/rate(t)
        sgai = (t["sga"]/t["sales"]) / (p["sga"]/p["sales"])
        lev = lambda y: (y["cl"]+y["debt"])/y["assets"]
        lvgi = lev(t)/lev(p)
        tata = (t["ni"]-t["cfo"])/t["assets"]
        m = (-4.84 + .920*dsri + .528*gmi + .404*aqi + .892*sgi + .115*depi
             - .172*sgai + 4.679*tata - .327*lvgi)
        return m, 0.5*(1+math.erf(m/math.sqrt(2)))
    except (TypeError, ZeroDivisionError, KeyError):
        return None, None

def margin_stats(margins):
    """margins oldest first. Returns (growth, stability) over up to 9 years."""
    m = margins[-9:]
    if len(m) < 4 or min(m) <= 0:
        return None, None
    growth = (m[-1]/m[0]) ** (1/(len(m)-1)) - 1
    sd = statistics.stdev(m[-8:])
    return growth, (statistics.mean(m[-8:])/sd if sd else None)

def percentiles(values):
    known = [v for v in values if v is not None]
    return [None if v is None or len(known) < 2 else
            100*sum(k < v for k in known)/(len(known)-1) for v in values]

def sec_margins(symbol):
    """Up to ~10 years of annual gross margin from SEC filings (US filers only)."""
    import requests
    ua = os.environ.get("SEC_CONTACT")
    if not ua or "." in symbol:
        return []
    h = {"User-Agent": ua}
    try:
        ids = requests.get("https://www.sec.gov/files/company_tickers.json", headers=h, timeout=30).json()
        cik = next(v["cik_str"] for v in ids.values() if v["ticker"] == symbol)
        time.sleep(.2)
        facts = requests.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json",
                             headers=h, timeout=30).json()["facts"]["us-gaap"]
    except Exception as e:
        print(symbol, "SEC:", e)
        return []
    def annual(*tags):
        out = {}
        for tag in tags:
            found = {}
            for x in sorted(facts.get(tag, {}).get("units", {}).get("USD", []), key=lambda x: x["filed"]):
                if x.get("form") == "10-K" and "start" in x:
                    days = (dt.date.fromisoformat(x["end"]) - dt.date.fromisoformat(x["start"])).days
                    if 340 < days < 390:
                        found[x["end"]] = x["val"]
            for k, v in found.items():
                out.setdefault(k, v)
        return out
    rev = annual("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet")
    gp = annual("GrossProfit")
    cost = annual("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold")
    out = []
    for end in sorted(rev):
        g = gp.get(end, rev[end]-cost[end] if end in cost else None)
        if g is not None and rev[end]:
            out.append(g/rev[end])
        else:
            out = []  # only keep an unbroken recent run
    return out

def stock(symbol):
    import yfinance as yf
    r = dict(symbol=symbol)
    try:
        t = yf.Ticker(symbol)
        inc, bal, cf = t.income_stmt, t.balance_sheet, t.cashflow
        y = [year(inc, bal, cf, i) for i in range(3)]
        info = t.info
        r["price"] = info.get("currentPrice") or info.get("regularMarketPrice")
        r["pe"], r["fpe"] = info.get("trailingPE"), info.get("forwardPE")
        r["f"] = fscore(*y)
        r["m"], r["prob"] = beneish(y[0], y[1])
        r["gpa"] = y[0]["gp"]/y[0]["assets"] if y[0]["gp"] and y[0]["assets"] else None
        cap = info.get("marketCap")
        same = info.get("currency") == info.get("financialCurrency")
        r["bm"] = y[0]["equity"]/cap if y[0]["equity"] and cap and same else None
        margins = sec_margins(symbol)
        if len(margins) < 4:
            margins = []
            for i in reversed(range(inc.shape[1])):
                g, s = get(inc, i, "Gross Profit"), get(inc, i, "Total Revenue")
                if g is not None and s:
                    margins.append(g/s)
        r["years"] = min(len(margins), 9)
        r["mg"], r["ms"] = margin_stats(margins)
        r["asof"] = str(inc.columns[0].date()) if inc.shape[1] else None
    except Exception as e:
        print(symbol, "failed:", e)
    return r

def quotes():
    import yfinance as yf
    out = []
    for name, s in INDEXES.items():
        try:
            c = yf.Ticker(s).history(period="7d")["Close"].dropna()
            out.append((name, c.iloc[-1], c.iloc[-1]/c.iloc[-2]-1, str(c.index[-1].date())))
        except Exception as e:
            print(name, "failed:", e)
            out.append((name, None, None, ""))
    return out

def news():
    import feedparser
    out = {}
    for title, url in FEEDS.items():
        entries = feedparser.parse(url).entries
        entries.sort(key=lambda e: calendar.timegm(e.get("published_parsed") or time.gmtime(0)), reverse=True)
        out[title] = [(e.title, e.link, e.get("published", "")) for e in entries[:8]]
    return out

def fmt(v, spec):
    return "n/a" if v is None or (isinstance(v, float) and not math.isfinite(v)) else format(v, spec)

def render(q, n, rows, now):
    e = html.escape
    for r, a, b in zip(rows, percentiles([r.get("mg") for r in rows]), percentiles([r.get("ms") for r in rows])):
        got = [x for x in (a, b) if x is not None]
        r["mm"] = max(got) if got else None
    cards = "".join(f'<div class="c"><small>{e(a)}</small><b>{fmt(b, ",.2f")}</b><span class="{"u" if (c or 0) >= 0 else "d"}">{fmt(c, "+.2%")}</span><small>{d}</small></div>' for a, b, c, d in q)
    body = ""
    for r in rows:
        cells = [e(r["symbol"]), fmt(r.get("price"), ",.2f"), fmt(r.get("pe"), ".1f"), fmt(r.get("fpe"), ".1f"),
                 fmt(r.get("f"), "d"), fmt(r.get("m"), ".2f"), fmt(r.get("prob"), ".1%"),
                 fmt(r.get("gpa"), ".2f"), fmt(r.get("bm"), ".2f"),
                 fmt(r.get("mm"), ".0f") + (f' <small>({r["years"]}y)</small>' if r.get("mm") is not None else ""),
                 r.get("asof") or "n/a"]
        body += "<tr>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
    heads = ["Stock", "Price", "P/E", "Fwd P/E", "F-score", "M-score", "Manip. prob.", "GP/A", "Book/Mkt", "Margin max", "Fiscal year end"]
    sections = ""
    for title, items in n.items():
        li = "".join(f'<li><a href="{e(l)}">{e(t)}</a><br><small>{e(d)}</small></li>' for t, l, d in items if l.startswith("https://"))
        sections += f"<h2>{e(title)}</h2><ul>{li or '<li>No headlines loaded.</li>'}</ul>"
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Market Morning Brief</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:1000px;margin:auto;padding:20px 16px;color:#14222e;background:#f3f6f8}}h2{{border-bottom:2px solid #0b6477}}
.g{{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px}}.c{{background:#fff;padding:12px;border:1px solid #d5dee5;display:grid}}.c b{{font-size:1.3rem}}
.u{{color:#12734a}}.d{{color:#b3303a}}.w{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;background:#fff}}td,th{{padding:8px;border-bottom:1px solid #d5dee5;text-align:left;white-space:nowrap}}small{{color:#556674}}a{{color:#0b6477}}li{{margin-bottom:8px}}</style>
<h1>Market Morning Brief</h1><p><small>Built {now}. Free data from Yahoo Finance, SEC filings and Google News; it can be delayed or wrong.</small></p>
<h2>Markets (latest available)</h2><div class="g">{cards}</div>
<h2>Value watchlist</h2><div class="w"><table><tr>{"".join(f"<th>{h}</th>" for h in heads)}</tr>{body}</table></div>
<p><small>F-score: 0 to 9, higher is stronger. M-score above -1.78 is a common warning flag for earnings manipulation; the probability is a model output, not proof. GP/A: gross profit divided by total assets. Book/Mkt: higher means cheaper against book value. Margin max: the better percentile of gross-margin growth or stability, ranked only against this watchlist; (y) is years of data. These models suit banks and insurers poorly. Not financial advice.</small></p>
{sections}"""

if __name__ == "__main__":
    syms = [l.strip() for l in open("tickers.txt") if l.strip() and not l.startswith("#")]
    q, rows = quotes(), [stock(s) for s in syms]
    if all(r.get("price") is None for r in rows):
        raise SystemExit("No stock data came back; keeping the previous site.")
    now = dt.datetime.now(ZoneInfo("America/Halifax")).strftime("%A %B %d, %Y %H:%M Halifax time")
    os.makedirs("site", exist_ok=True)
    open("site/index.html", "w").write(render(q, news(), rows, now))
