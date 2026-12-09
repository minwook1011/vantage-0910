"""구글 선정 순위 — 지금 뜨는 검색어 + 급상승 관련 검색어 → docs/data/trends/rank.json (trends.html 「구글 순위」)

2026-12-09 사용자: 구글 트렌드가 따로 주는 순위(급상승 관련 검색어·지금 뜨는 검색어)를 보드 형식으로 한눈에.

1) 지금 뜨는 검색어(Trending now) — trends.google.com/trending/rss?geo=US|JP|KR
   RSS 는 한 번에 10개뿐이라 실행마다 받아 최근 7일치를 쌓는다(같은 검색어는 최대 검색량·처음 본 시각 유지).
2) 급상승 관련 검색어 — 보드 키워드(data_sources/trend_board.json + 보드에 실린 일본 리포트 키워드)마다
   구글 트렌드 related_queries(최근 3개월, 그 나라). rising 의 값은 상승률(%), 5000 이상은 구글이 「급증(Breakout)」으로 표시.
   키워드별로 docs/data/trends/rel/ 에 받아 두고 7일 지나면 다시 받는다. 구글이 3번 연속 막으면(429) 남은 건 다음 실행에서.
3) 일본어·영어 검색어는 한국어 번역(구글 번역 무료 엔드포인트)을 붙인다 — 2026-11-02 사용자: 일본어를 못 읽는다.
   번역은 docs/data/trends/ko_cache.json 에 쌓아 다시 묻지 않는다.

GitHub Actions(trend-rank.yml)에서 하루 여러 번 돈다. 회사 PC 가 쓰는 board.json·raw/ 는 건드리지 않는다.
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

BASE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(BASE, "data_sources", "trend_board.json")
BOARD = os.path.join(BASE, "docs", "data", "trends", "board.json")
D = os.path.join(BASE, "docs", "data", "trends")
REL = os.path.join(D, "rel")
OUT = os.path.join(D, "rank.json")
KOC = os.path.join(D, "ko_cache.json")
KST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
HT = "{https://trends.google.com/trending/rss}"
GAP = float(os.environ.get("TR_GAP", "8"))
MAX_REL = int(os.environ.get("TR_MAX", "400"))      # 한 번 실행에서 받을 관련 검색어 최대 키워드 수
BUDGET = float(os.environ.get("TR_BUDGET", "2400"))  # 관련 검색어에 쓸 최대 초


def fname(k):
    return urllib.parse.quote(k, safe="") + ".json"


def load(p, dflt):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return dflt


def get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


# ---------- 번역 ----------
KO = {}


def need_ko(s):
    return not re.search(r"[가-힣]", s) and bool(re.search(r"[A-Za-z぀-ヿ一-鿿]", s))


def ko(s):
    if not s or not need_ko(s):
        return None
    if s in KO:
        return KO[s] or None
    try:
        raw = get("https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=ko&dt=t&q=" + urllib.parse.quote(s), 15)
        j = json.loads(raw.decode("utf-8"))
        t = "".join(seg[0] for seg in j[0] if seg and seg[0]).strip()
        KO[s] = t if t and t != s else ""
        time.sleep(0.3)
    except Exception:
        return None
    return KO[s] or None


# ---------- 1) 지금 뜨는 검색어 ----------
def traffic(s):
    m = re.match(r"([\d,]+)\s*([KkMm만천]?)", s or "")
    if not m:
        return 0
    v = int(m.group(1).replace(",", ""))
    u = m.group(2).lower()
    return v * (1000 if u in ("k", "천") else 1000000 if u == "m" else 10000 if u == "만" else 1)


def trending(geo, old):
    now = datetime.now(timezone.utc)
    pool = {x["q"]: x for x in old if (now - datetime.fromisoformat(x["t"])).days < 7}
    try:
        root = ET.fromstring(get(f"https://trends.google.com/trending/rss?geo={geo}"))
    except Exception as e:
        print(f"  [지금 뜨는 검색어] {geo} 실패: {e}")
        return sorted(pool.values(), key=lambda x: x["t"], reverse=True)
    for it in root.iter("item"):
        q = (it.findtext("title") or "").strip()
        if not q:
            continue
        tr = traffic(it.findtext(HT + "approx_traffic"))
        try:
            t = datetime.strptime(it.findtext("pubDate").strip(), "%a, %d %b %Y %H:%M:%S %z").astimezone(timezone.utc)
        except Exception:
            t = now
        news = []
        for n in it.findall(HT + "news_item")[:3]:
            news.append({"ti": (n.findtext(HT + "news_item_title") or "").strip(),
                         "u": (n.findtext(HT + "news_item_url") or "").strip(),
                         "s": (n.findtext(HT + "news_item_source") or "").strip()})
        x = pool.get(q)
        if x:
            x["tr"] = max(x["tr"], tr)
            x["last"] = now.isoformat(timespec="minutes")
            if news:
                x["news"] = news
        else:
            pool[q] = {"q": q, "tr": tr, "t": t.isoformat(timespec="minutes"), "last": now.isoformat(timespec="minutes"),
                       "pic": it.findtext(HT + "picture") or "", "news": news}
    L = sorted(pool.values(), key=lambda x: x["t"], reverse=True)
    for x in L:
        if geo != "KR":
            x["ko"] = ko(x["q"])
            for n in x.get("news") or []:
                if n.get("ti") and "ko" not in n:
                    n["ko"] = ko(n["ti"])
    return L


# ---------- 2) 급상승 관련 검색어 ----------
def keywords():
    """보드에 실린 키워드(geo, kw, 화면 정보)."""
    b = load(BOARD, {"items": []})
    cfg = load(CFG, {"items": [], "labels": {}, "cos": {}})
    labels, cos = cfg.get("labels") or {}, cfg.get("cos") or {}
    seen, L = set(), []
    for it in list(cfg["items"]) + list(b.get("items") or []):
        k = (it["geo"] or "WW") + ":" + it["kw"]
        if k in seen:
            continue
        seen.add(k)
        L.append({"k": k, "kw": it["kw"], "geo": it["geo"], "tk": it["tk"], "mk": it["mk"], "cat": it["cat"],
                  "label": it.get("label") or labels.get(it["kw"]) or it["kw"], "co": it.get("co") or cos.get(it["tk"]) or ""})
    return L


def fetch_rel(T, kw, geo):
    r = T.related_queries(kw, timeframe="today 3-m", geo=geo)
    out = {}
    for key in ("top", "rising"):
        df = r.get(key)
        rows = []
        if df is not None and len(df):
            for _, row in df.head(15).iterrows():
                q = str(row.get("query") or "").strip()
                if q:
                    rows.append([q, int(row.get("value") or 0)])
        out[key] = rows
    return out


def related(KWS):
    from trendspy import Trends
    T = Trends(request_delay=3.0)
    os.makedirs(REL, exist_ok=True)
    today = datetime.now(KST).date()
    # 오래된 것부터(한 번도 안 받은 것 먼저)
    todo = []
    for x in KWS:
        d = load(os.path.join(REL, fname(x["k"])), None)
        age = (today - datetime.strptime(d["asof"], "%Y-%m-%d").date()).days if d else 999
        if age >= 7:
            todo.append((age, x))
    todo.sort(key=lambda a: -a[0])
    ok = fail = streak = 0
    t0 = time.time()
    for _, x in todo[:MAX_REL]:
        if time.time() - t0 > BUDGET:
            break
        try:
            r = fetch_rel(T, x["kw"], x["geo"])
            json.dump({"asof": today.isoformat(), **r}, open(os.path.join(REL, fname(x["k"])), "w", encoding="utf-8"),
                      ensure_ascii=False, separators=(",", ":"))
            ok += 1
            streak = 0
        except Exception as e:
            fail += 1
            streak += 1
            print(f"  [관련 검색어] {x['k']} 실패: {str(e)[:70]}")
            if "429" in str(e) or "quota" in str(e).lower():
                if streak >= 3:
                    print("  구글 요청 제한 — 남은 키워드는 다음 실행에서")
                    break
                time.sleep(60)
        time.sleep(GAP)
    print(f"관련 검색어: 받을 차례 {len(todo)} · 받음 {ok} · 실패 {fail}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    KO.update(load(KOC, {}))
    old = load(OUT, {})
    tn = {g: trending(g, (old.get("trending") or {}).get(g) or []) for g in ("US", "JP", "KR")}
    KWS = keywords()
    if os.environ.get("TR_NO_REL") != "1":
        related(KWS)
    rising, cards = [], []
    for x in KWS:
        d = load(os.path.join(REL, fname(x["k"])), None)
        if not d:
            continue
        tr = lambda q: ko(q) if x["geo"] != "KR" else None
        ri = [[q, v, tr(q)] for q, v in d.get("rising") or []]
        tp = [[q, v, tr(q)] for q, v in d.get("top") or []]
        base = {kk: x[kk] for kk in ("k", "kw", "geo", "tk", "mk", "cat", "label", "co")}
        if ri or tp:
            cards.append({**base, "asof": d["asof"], "rising": ri[:8], "top": tp[:8]})
        for q, v, k2 in ri:
            rising.append({**base, "q": q, "v": v, "ko": k2})
    rising.sort(key=lambda r: -r["v"])
    doc = {"updated": datetime.now(KST).strftime("%Y-%m-%d %H:%M KST"),
           "src": "구글 트렌드 · 지금 뜨는 검색어(RSS, 최근 7일 누적) · 관련 검색어(최근 3개월, 키워드마다 7일마다 갱신)",
           "trending": tn, "rising": rising[:600], "cards": cards,
           "rel_n": len(cards), "kw_n": len(KWS)}
    json.dump(doc, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    json.dump(KO, open(KOC, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"구글 순위: 지금 뜨는 검색어 {', '.join(f'{g} {len(v)}' for g, v in tn.items())} · 관련 검색어 카드 {len(cards)}/{len(KWS)} · 급상승 {len(rising)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
