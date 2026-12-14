import ast, io, math, os, operator as op, zlib
import numpy as np, pandas as pd

def ns(s): return [x + ".NS" for x in s.split()]
UNIVERSES = {
 "NIFTY 50 large caps": ns("RELIANCE HDFCBANK ICICIBANK INFY TCS BHARTIARTL ITC LT SBIN AXISBANK KOTAKBANK HINDUNILVR BAJFINANCE M&M MARUTI SUNPHARMA HCLTECH NTPC TITAN ULTRACEMCO ONGC TMPV POWERGRID ADANIENT ADANIPORTS ASIANPAINT BAJAJFINSV BAJAJ-AUTO COALINDIA JSWSTEEL TATASTEEL NESTLEIND WIPRO TECHM GRASIM HINDALCO DRREDDY CIPLA APOLLOHOSP EICHERMOT HEROMOTOCO INDUSINDBK SBILIFE HDFCLIFE BRITANNIA TATACONSUM TRENT BEL SHRIRAMFIN ETERNAL"),
 "Bank stocks": ns("HDFCBANK ICICIBANK SBIN KOTAKBANK AXISBANK INDUSINDBK BANKBARODA PNB FEDERALBNK IDFCFIRSTB AUBANK CANBK"),
 "IT stocks": ns("TCS INFY HCLTECH WIPRO TECHM MPHASIS COFORGE PERSISTENT OFSS"),
 "Auto stocks": ns("MARUTI M&M TMPV BAJAJ-AUTO EICHERMOT HEROMOTOCO TVSMOTOR ASHOKLEY BOSCHLTD MOTHERSON"),
 "Pharma stocks": ns("SUNPHARMA DRREDDY CIPLA DIVISLAB LUPIN AUROPHARMA TORNTPHARM ALKEM ZYDUSLIFE"),
 "Indices basket": "^NSEI ^NSEBANK ^BSESN ^CNXIT ^CNXAUTO ^CNXPHARMA ^CNXFMCG ^CNXMETAL ^CNXENERGY ^CNXREALTY ^NSEMDCP50".split(),
}
FIELDS = ["open", "high", "low", "close", "volume"]
CACHE = {}

def load(q):
    start, end = pd.Timestamp(q["start"]), pd.Timestamp(q["end"])
    custom = [s.strip().upper() for s in q.get("custom", "").split(",") if s.strip()]
    syms = [s if s.startswith("^") or s.endswith((".NS", ".BO")) else s + ".NS" for s in custom] or UNIVERSES[q["universe"]]
    bench = None
    if q["source"] == "snapshot":
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "nse.csv.gz")
        if "nse" not in CACHE: CACHE["nse"] = pd.read_csv(path, parse_dates=["Date"])
        a = CACHE["nse"][CACHE["nse"].Date.between(start, end)]
        data = {f: a[a.Symbol.isin(syms)].pivot_table(index="Date", columns="Symbol", values=f.title()) for f in FIELDS}
        bench = a[a.Symbol == "^NSEI"].set_index("Date").Close
    elif q["source"] == "csv":
        df = pd.read_csv(io.StringIO(q.get("csv", "")))
        df.columns = [c.strip().lower() for c in df.columns]
        df["date"] = pd.to_datetime(df["date"], format="mixed", dayfirst=not str(df["date"].iloc[0])[:4].isdigit())
        data = {f: df.pivot_table(index="date", columns="symbol", values=f).sort_index().loc[start:end] for f in FIELDS}
    elif q["source"] == "demo":
        days = pd.bdate_range(start, end); frames = {f: {} for f in FIELDS}
        for s in syms:
            r = np.random.default_rng(zlib.crc32(s.encode()))
            e = r.normal(0, .016, len(days))
            c = 1000 * np.exp(np.cumsum(.0003 + e))
            o = c * (1 + r.normal(0, .005, len(days)))
            for f, v in zip(FIELDS, (o, np.maximum(o, c)*1.006, np.minimum(o, c)*.994, c, r.integers(1e5, 1e6, len(days)))):
                frames[f][s] = v
        data = {f: pd.DataFrame(v, index=days) for f, v in frames.items()}
    else:
        key = (tuple(syms), str(start), str(end))
        if key not in CACHE:
            import yfinance as yf
            raw = yf.download(sorted(set(syms + ["^NSEI"])), start=start, end=end + pd.Timedelta(days=1), auto_adjust=True, progress=False)
            if raw.empty: raise ValueError("No data downloaded. Check your connection and dates.")
            CACHE[key] = raw
        raw = CACHE[key]
        data = {f: raw[f.title()].reindex(columns=syms).dropna(axis=1, how="all") for f in FIELDS}
        bench = raw["Close"]["^NSEI"]
    keep = data["close"].notna().any(axis=1)
    data = {f: v[keep] for f, v in data.items()}
    if len(data["close"]) < 60 or not data["close"].shape[1]: raise ValueError("Need at least 60 days of data for one symbol or more.")
    return data, bench

def decay(x, n): return sum(x.shift(i) * (n - i) for i in range(n)) / (n * (n + 1) / 2)
def rank(x): return x.rank(axis=1, pct=True)
CROSS = {"league": rank, "stretch": lambda x: x.sub(x.mean(axis=1), axis=0).div(x.std(axis=1), axis=0),
         "size": lambda x: x.abs(), "compress": lambda x: np.log(x.where(x > 0)), "direction": np.sign}
SERIES = {"average": lambda x, n: x.rolling(n).mean(), "choppiness": lambda x, n: x.rolling(n).std(),
          "total": lambda x, n: x.rolling(n).sum(), "peak": lambda x, n: x.rolling(n).max(),
          "trough": lambda x, n: x.rolling(n).min(), "standing": lambda x, n: x.rolling(n).rank(pct=True),
          "change": lambda x, n: x - x.shift(n), "ago": lambda x, n: x.shift(n), "fade": decay}
BIN = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.Gt: op.gt, ast.Lt: op.lt}

def fields(data):
    c = data["close"]
    return {"price": c, "opening": data["open"], "dayhigh": data["high"], "daylow": data["low"], "shares": data["volume"],
            "daymove": c.pct_change(fill_method=None), "typical": (data["high"] + data["low"] + c) / 3,
            "usualshares": data["volume"].rolling(20).mean()}

def evaluate(expr, data):
    """Whitelisted syntax only; never calls eval."""
    if not expr.strip() or len(expr) > 1500: raise ValueError("Write an expression of up to 1500 characters.")
    c = data["close"]
    env = fields(data)
    def frame(v): return v if isinstance(v, pd.DataFrame) else pd.DataFrame(v, index=c.index, columns=c.columns)
    def window(t):
        if isinstance(t, ast.Constant) and type(t.value) is int and 1 <= t.value <= 252: return t.value
        raise ValueError("Windows must be whole numbers from 1 to 252.")
    def ev(t):
        if isinstance(t, ast.Constant) and type(t.value) in (int, float): return frame(float(t.value))
        if isinstance(t, ast.Name) and t.id in env: return env[t.id]
        if isinstance(t, ast.UnaryOp) and isinstance(t.op, ast.USub): return -ev(t.operand)
        if isinstance(t, ast.BinOp) and type(t.op) in BIN: return BIN[type(t.op)](ev(t.left), ev(t.right)).astype(float)
        if isinstance(t, ast.Compare) and len(t.ops) == 1 and type(t.ops[0]) in BIN:
            return BIN[type(t.ops[0])](ev(t.left), ev(t.comparators[0])).astype(float)
        if isinstance(t, ast.Call) and isinstance(t.func, ast.Name):
            f, a = t.func.id, t.args
            if f in CROSS and len(a) == 1: return CROSS[f](ev(a[0]))
            if f in SERIES and len(a) == 2: return SERIES[f](ev(a[0]), window(a[1]))
            if f == "together" and len(a) == 3: return ev(a[0]).rolling(window(a[2])).corr(ev(a[1]))
            if f == "choose" and len(a) == 3: return ev(a[1]).where(ev(a[0]) > 0, ev(a[2]))
        raise ValueError("Not supported: " + ast.unparse(t))
    try: return ev(ast.parse(expr.strip(), mode="eval").body).replace([np.inf, -np.inf], np.nan)
    except SyntaxError: raise ValueError("Syntax error. Check brackets and commas.")

def sharpe(p): return float(p.mean() / p.std() * math.sqrt(252)) if p.std() > 0 else 0.0

def simulate(q):
    data, bench = load(q)
    close = data["close"]
    a = evaluate(q["expr"].replace("\n", " "), data).where(close.notna())
    if int(q["decay"]) > 1: a = decay(a, min(int(q["decay"]), 60))
    if q["mode"] == "neutral":
        if close.shape[1] < 2: raise ValueError("Market neutral needs two or more symbols. Choose long only.")
        a = a.sub(a.mean(axis=1), axis=0)
    else: a = a.clip(lower=0)
    w = a.div(a.abs().sum(axis=1).replace(0, np.nan), axis=0).fillna(0)
    cap = float(q["truncation"])
    if cap > 0: w = w.clip(-cap, cap)  # capped weight stays in cash
    held = w.shift(1 + int(bool(int(q["delay"])))).fillna(0)
    ret = close.pct_change(fill_method=None).fillna(0)
    traded = held.diff().abs().sum(axis=1)
    pnl = (held * ret).sum(axis=1) - traded * float(q["cost"]) / 1e4
    live = held.abs().sum(axis=1) > 0
    if not live.any(): raise ValueError("This alpha never takes a position.")
    first = live.idxmax(); pnl, traded = pnl[first:], traded[first:]
    eq = (1 + pnl).cumprod()
    dd = (eq / eq.cummax().clip(lower=1) - 1) * 100
    mkt = bench.reindex(close.index).pct_change(fill_method=None) if bench is not None else ret.mean(axis=1)
    mkt = mkt[first:].fillna(0)
    ann = float(eq.iloc[-1] ** (252 / len(eq)) - 1) if eq.iloc[-1] > 0 else -1.0
    turn, s = float(traded.mean()), sharpe(pnl)
    fit = s * math.sqrt(abs(ann) / max(turn, .125))
    test = sharpe(pnl.iloc[int(len(pnl) * .7):])
    m = {"sharpe": s, "fitness": fit, "returns": ann * 100, "turnover": turn * 100, "drawdown": float(dd.min()),
         "margin": float(pnl.sum() / traded.sum() * 1e4) if traded.sum() else 0, "test": test,
         "corr": float(np.nan_to_num(pnl.corr(mkt)))}
    checks = [["Sharpe above 1.25", s > 1.25], ["Fitness above 1", fit > 1], ["Turnover between 1% and 70%", .01 < turn < .7],
              ["Drawdown within 20%", m["drawdown"] > -20], ["Last 30% Sharpe above 0.5", test > .5]]
    years = [[int(y), sharpe(p), float(((1 + p).prod() - 1) * 100), float(traded[p.index].mean() * 100)] for y, p in pnl.groupby(pnl.index.year)]
    pos = sorted([[k.replace(".NS", ""), float(v) * 100] for k, v in w.iloc[-1].items()], key=lambda x: -x[1])
    return {"m": m, "checks": checks, "years": years, "positions": pos, "dates": [d.strftime("%Y-%m-%d") for d in eq.index],
            "equity": ((eq - 1) * 100).tolist(), "bench": (((1 + mkt).cumprod() - 1) * 100).tolist(),
            "dd": dd.tolist(), "symbols": close.shape[1]}
