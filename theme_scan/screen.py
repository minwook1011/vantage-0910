"""테마 스캔 1단계 — 스크리닝. python theme_scan/screen.py <out/screens.json>
시황 스크리닝: 한국·일본(당일 장중 스팟)·미국(전 거래일) 거래대금 상위 200 중 +5% 이상.
출력: screens.json  {market: {asof, universe, top200_cut, rows:[...]}}
rank_jump = 전 거래일 거래대금 순위 - 오늘 순위 (같은 후보군 안에서 계산, 30 이상이면 표시)
"""
import json, os, re, sys, time, urllib.request, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # 저장소 루트
import fetch_earnings_calendar as fe  # 야후 크럼(사이트 수집기와 같은 방식)

OUT = sys.argv[1]
os.makedirs(os.path.dirname(os.path.abspath(OUT)), exist_ok=True)
KST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (compatible; VantageMarketScan/1.0)"


def get(url, headers=None, raw=False):
    h = {"User-Agent": UA}
    h.update(headers or {})
    for a in range(3):
        try:
            b = urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30).read()
            return b if raw else json.loads(b)
        except Exception:
            if a == 2:
                raise
            time.sleep(1 + a)


def finish(rows, prev_value):
    """rows: dict(code, name, pct, value) 오늘 후보군. prev_value: code->전일 거래대금."""
    rows.sort(key=lambda r: -r["value"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    prev = sorted([r for r in rows if prev_value.get(r["code"])], key=lambda r: -prev_value[r["code"]])
    prank = {r["code"]: i for i, r in enumerate(prev, 1)}
    out = []
    for r in rows[:200]:
        p = prank.get(r["code"])
        r["prev_rank"] = p
        r["rank_jump"] = (p - r["rank"]) if p else None
        if r["pct"] >= 5:
            out.append(r)
    return out


# ---------------- 한국: 네이버 거래대금 상위(장중) ----------------
def kr():
    H = {"Referer": "https://m.stock.naver.com/"}
    rows = {}
    for mk in ("KOSPI", "KOSDAQ"):
        for page in range(1, 6):
            d = get(f"https://m.stock.naver.com/api/stocks/priceTop/{mk}?page={page}&pageSize=100", H)
            for s in d.get("stocks", []):
                if s.get("stockEndType") != "stock":
                    continue  # ETF·ETN 제외
                rows[s["itemCode"]] = {"code": s["itemCode"], "name": s["stockName"], "market": mk,
                                       "pct": float(s["fluctuationsRatio"]), "price": s["closePrice"],
                                       "value": float(s["accumulatedTradingValueRaw"]) , "mcap": s.get("marketValueHangeul"),
                                       "asof": s.get("localTradedAt")}
    rows = list(rows.values())

    def prevv(r):
        try:
            x = get(f"https://fchart.stock.naver.com/sise.nhn?symbol={r['code']}&timeframe=day&count=3&requestType=0", H, raw=True).decode("euc-kr", "replace")
            items = re.findall(r'data="([^"]+)"', x)
            today = datetime.now(KST).strftime("%Y%m%d")
            items = [i.split("|") for i in items if not i.startswith(today)]
            d, o, hi, lo, c, v = items[-1][:6]
            return r["code"], float(c) * float(v)
        except Exception:
            return r["code"], None

    with ThreadPoolExecutor(12) as ex:
        pv = dict(ex.map(prevv, rows))
    res = finish(rows, pv)
    return {"asof": rows[0]["asof"] if rows else None, "universe": len(rows), "unit": "원", "rows": res,
            "top200_cut": sorted(rows, key=lambda r: -r["value"])[199]["value"] if len(rows) >= 200 else None}


# ---------------- 일본: 야후 재팬 売買代金 순위(장중) ----------------
def jp():
    rows = []
    upd = None
    for page in range(1, 11):
        t = get(f"https://finance.yahoo.co.jp/stocks/ranking/tradingValueHigh?market=all&term=daily&page={page}", raw=True).decode("utf-8", "replace")
        m = re.search(r"window.__PRELOADED_STATE__\s*=\s*(\{.*?\})\s*</script>", t, re.S)
        st = json.loads(m.group(1))
        res = []

        def walk(o):
            if isinstance(o, dict):
                if isinstance(o.get("results"), list) and o["results"] and "stockCode" in o["results"][0]:
                    res.extend(o["results"])
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(st)
        for r in res:
            tv = (r.get("rankingResult") or {}).get("tradingValue") or {}
            if not tv.get("tradingValue"):
                continue
            upd = tv.get("updateDateTime")
            rows.append({"code": r["stockCode"], "name": r["stockName"], "market": r.get("marketName"),
                         "pct": float(tv["changePriceRate"].replace("+", "")) if tv.get("changePriceRate") not in (None, "---") else 0.0,
                         "price": r.get("savePrice"), "value": float(tv["tradingValue"].replace(",", ""))})
    seen = {}
    for r in rows:
        seen.setdefault(r["code"], r)
    rows = list(seen.values())
    # ETF·ETN·REIT 제외: 코드가 1으로 시작하는 4자리 ETF(13xx~2xxx 일부)는 시장명으로 거른다
    rows = [r for r in rows if "ETF" not in (r["market"] or "") and "REIT" not in (r["market"] or "")]

    def prevv(r):
        try:
            d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{r['code']}.T?range=5d&interval=1d")
            q = d["chart"]["result"][0]
            ts, c, v = q["timestamp"], q["indicators"]["quote"][0]["close"], q["indicators"]["quote"][0]["volume"]
            today = datetime.now(KST).strftime("%Y-%m-%d")
            pts = [(datetime.fromtimestamp(t, KST).strftime("%Y-%m-%d"), cc, vv) for t, cc, vv in zip(ts, c, v) if cc and vv]
            pts = [p for p in pts if p[0] < today]
            return r["code"], pts[-1][1] * pts[-1][2]
        except Exception:
            return r["code"], None

    with ThreadPoolExecutor(10) as ex:
        pv = dict(ex.map(prevv, rows))
    res = finish(rows, pv)
    return {"asof": upd, "universe": len(rows), "unit": "엔", "rows": res}


# ---------------- 미국: 전 거래일, 야후 ----------------
def us():
    ck, cr = fe.get_crumb()
    H = {"Cookie": ck}
    q = {}
    for sid in ("most_actives", "day_gainers"):
        d = get(f"https://query2.finance.yahoo.com/v1/finance/screener/predefined/saved?scrIds={sid}&count=250&crumb={urllib.parse.quote(cr)}", H)
        for x in d["finance"]["result"][0]["quotes"]:
            q[x["symbol"]] = x
    for off in (0, 250):
        body = json.dumps({"size": 250, "offset": off, "sortField": "intradaymarketcap", "sortType": "DESC", "quoteType": "EQUITY",
                           "query": {"operator": "AND", "operands": [{"operator": "eq", "operands": ["region", "us"]}]}}).encode()
        req = urllib.request.Request(f"https://query2.finance.yahoo.com/v1/finance/screener?crumb={urllib.parse.quote(cr)}", data=body,
                                     headers={"User-Agent": fe.UA, "Cookie": ck, "Content-Type": "application/json"})
        try:
            d = json.loads(urllib.request.urlopen(req, timeout=30).read())
            for x in d["finance"]["result"][0]["quotes"]:
                q.setdefault(x["symbol"], x)
        except Exception as e:
            print("us mcap screener", e)
    rows = []
    for s, x in q.items():
        p, v = x.get("regularMarketPrice"), x.get("regularMarketVolume")
        if not p or not v or x.get("quoteType") != "EQUITY":
            continue
        rows.append({"code": s, "name": x.get("shortName") or x.get("longName") or s, "market": x.get("fullExchangeName"),
                     "pct": round(x.get("regularMarketChangePercent") or 0, 2), "price": p, "value": p * v,
                     "mcap": x.get("marketCap"), "time": x.get("regularMarketTime")})

    syms = [r["code"] for r in rows]
    pv = {}

    def spark(chunk):
        try:
            d = get(f"https://query1.finance.yahoo.com/v8/finance/spark?symbols={','.join(chunk)}&range=5d&interval=1d", {"Cookie": ck})
            out = {}
            for s, o in d.items():
                c, v = o.get("close") or [], None
                out[s] = o
            return out
        except Exception:
            return {}

    # 전일 거래대금: chart API(종목별)
    def prevv(s):
        try:
            d = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(s)}?range=5d&interval=1d")
            r = d["chart"]["result"][0]
            c, v = r["indicators"]["quote"][0]["close"], r["indicators"]["quote"][0]["volume"]
            pts = [(cc, vv) for cc, vv in zip(c, v) if cc and vv]
            return s, pts[-2][0] * pts[-2][1] if len(pts) >= 2 else None
        except Exception:
            return s, None

    with ThreadPoolExecutor(10) as ex:
        pv = dict(ex.map(prevv, syms))
    res = finish(rows, pv)
    t = max((r.get("time") or 0) for r in rows)
    return {"asof": datetime.fromtimestamp(t, timezone(timedelta(hours=-5))).strftime("%Y-%m-%d %H:%M ET"), "universe": len(rows), "unit": "달러", "rows": res}


out = {}
for k, f in (("KR", kr), ("JP", jp), ("US", us)):
    t0 = time.time()
    try:
        out[k] = f()
        print(k, out[k]["asof"], "universe", out[k]["universe"], "hits", len(out[k]["rows"]), f"{time.time()-t0:.0f}s")
    except Exception as e:
        print(k, "FAILED", e)
json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
# 리서치 에이전트용 종목 목록
d = os.path.dirname(os.path.abspath(OUT))
for k, v in out.items():
    lines = ["\t".join([r["code"], r["name"], f"{r['pct']:+.2f}%", f"거래대금순위 {r['rank']}", f"전일대비 순위상승 {r['rank_jump']}"]) for r in v["rows"]]
    open(os.path.join(d, f"hits_{k}.txt"), "w", encoding="utf-8").write(f"기준: {v['asof']}\n" + "\n".join(lines))
