"""더쿠(THECOO, 4255) 워크벤치 데이터 → docs/data/thecoo.json

자동(매일): 주가(야후 4255.T), +KIRARI·팬니콘 일본 앱스토어 매출 순위(애플 공개 피드, 100위까지), 구글 트렌드(그룹 4개, 주간).
수동: data_sources/thecoo_manual.json — 팬클럽 회원번호, 분기 실적, 스크래치 기록, 일정.
빈 값은 0으로 채우지 않는다(순위 100위 밖이면 그날 점을 찍지 않는다). 한 소스가 실패하면 직전 값을 그대로 둔다.

사용: python fetch_thecoo.py [--only price,rank,trends]
"""
import argparse
import datetime as dt
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "docs" / "data" / "thecoo.json"
MANUAL = ROOT / "data_sources" / "thecoo_manual.json"
SEED = ROOT / "data_sources" / "thecoo_rank_seed.json"
UA = {"User-Agent": "Mozilla/5.0 (vantage thecoo collector)"}
KST = dt.timezone(dt.timedelta(hours=9))
RANKS = [("rk_kirari_ent", "+KIRARI 매출 순위 · 엔터", "1570748418", "/genre=6016"), ("rk_kirari_all", "+KIRARI 매출 순위 · 전체", "1570748418", ""),
         ("rk_fanicon_ent", "팬니콘 매출 순위 · 엔터", "1194376496", "/genre=6016")]
TERMS = [("gt_milk", "M!LK"), ("gt_bt8", "超特急"), ("gt_gnjb", "原因は自分にある。"), ("gt_onen", "ONE N' ONLY")]
KO = {"gt_milk": "M!LK", "gt_bt8": "超特急(초특급)", "gt_gnjb": "原因は自分にある。(겐지부)", "gt_onen": "ONE N' ONLY(원엔)"}


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return r.read()
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(2 + i * 3)


def series(id, group, label, unit, points, source, url="", note="", **kw):
    return {"id": id, "group": group, "label": label, "unit": unit, "source": source, "source_url": url, "note": note,
            "points": sorted(points, key=lambda p: p["date"]), **kw}


def fetch_price():
    r = json.loads(get("https://query1.finance.yahoo.com/v8/finance/chart/4255.T?range=5y&interval=1d"))["chart"]["result"][0]
    pts = [{"date": dt.datetime.fromtimestamp(t, KST).strftime("%Y-%m-%d"), "value": round(c, 1)}
           for t, c in zip(r["timestamp"], r["indicators"]["quote"][0]["close"]) if c is not None]
    if len(pts) < 200:
        raise ValueError(f"주가 점이 너무 적음: {len(pts)}")
    return {"label": "더쿠 주가", "unit": "엔", "source": "Yahoo Finance (4255.T)", "points": pts}


def fetch_rank(prev):
    """오늘 순위를 지난 기록 뒤에 붙인다. 100위 밖이면 점을 만들지 않고 checked 날짜만 남긴다."""
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    today = dt.datetime.now(KST).strftime("%Y-%m-%d")
    feeds, out = {}, []
    for sid, label, app, genre in RANKS:
        if genre not in feeds:
            feeds[genre] = json.loads(get(f"https://itunes.apple.com/jp/rss/topgrossingapplications/limit=100{genre}/json"))["feed"]["entry"]
            if len(feeds[genre]) < 50:
                raise ValueError("앱스토어 피드가 비정상")
        rank = next((i for i, e in enumerate(feeds[genre], 1) if e["id"]["attributes"]["im:id"] == app), None)
        hist = {p["date"]: p["value"] for p in (prev.get(sid) or {}).get("points", seed[sid])}
        hist.pop(today, None)
        if rank:
            hist[today] = rank
        out.append(series(sid, "rank", label, "위", [{"date": d, "value": v} for d, v in hist.items()], "애플 앱스토어 일본",
                          f"https://apps.apple.com/jp/app/id{app}", "작을수록 좋음 · 100위 밖은 빈칸", checked=today, now=rank))
    return out


def fetch_trends():
    from trendspy import Trends  # pip install trendspy
    tr, out = Trends(), []
    for sid, term in TERMS:
        df = tr.interest_over_time([term], geo="JP", timeframe="today 5-y")
        pts = [{"date": i.strftime("%Y-%m-%d"), "value": float(r[df.columns[0]])} for i, r in df.iterrows() if not r.get("isPartial")]
        out.append(series(sid, "search", f"구글 트렌드 {KO[sid]}", "0–100", pts, "구글 트렌드(일본, 주간)", "https://trends.google.com/", "검색어마다 자기 최고점이 100"))
        time.sleep(4)
    return out


def manual_series(m):
    out = [series(g["id"], "member", g["label"], "만 번", g["points"], "팬이 공개한 가입 번호", "", g["op"] + " · 탈퇴자가 빠지지 않는 누적 번호, 하한값") for g in m["members"]]
    src = "더쿠 결산설명자료"
    for sid, key, label, unit in [("co_fans", "fans", "유료 팬 수", "만 명"), ("co_app_fans", "app_fans", "전용 앱 팬 수(계산)", "만 명"), ("co_own_fans", "own_fans", "팬니콘 본체 팬 수(계산)", "만 명"),
                                  ("co_gmv", "gmv", "유통총액", "억엔"), ("co_sales", "sales", "매출", "억엔"), ("co_op", "op", "영업이익", "억엔")]:
        out.append(series(sid, "company", label, unit, [{"date": q["date"], "value": q[key], "announced": q["announced"]} for q in m["quarters"]], src, "", quarterly=True))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    only = {x.strip() for x in ap.parse_args().only.split(",") if x.strip()}
    prev = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    auto = {s["id"]: s for s in prev.get("series", []) if s.get("auto")}
    manual = json.loads(MANUAL.read_text(encoding="utf-8"))
    price, errors = prev.get("price"), []
    for name, fn in {"price": fetch_price, "rank": lambda: fetch_rank(auto), "trends": fetch_trends}.items():
        if only and name not in only:
            continue
        try:
            res = fn()
            if name == "price":
                price = res
            else:
                for s in res:
                    if s["points"]:
                        auto[s["id"]] = {**s, "auto": True}
            print(f"[ok] {name}")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {type(e).__name__}")
            print(f"[fail] {name}: {e}", file=sys.stderr)
    out = {"schema_version": 1, "generated_at": dt.datetime.now(KST).isoformat(timespec="seconds"),
           "groups": [{"id": "member", "label": "팬클럽 회원번호"}, {"id": "rank", "label": "앱 매출 순위"}, {"id": "search", "label": "검색량"}, {"id": "company", "label": "회사 숫자"}],
           "price": price, "series": manual_series(manual) + list(auto.values()), "errors": errors}
    out.update({k: manual[k] for k in ("company", "next_event", "quarters", "guidance", "scratch", "events", "tracks", "sources")})
    OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"saved {OUT.name} · series {len(out['series'])} · price {len((price or {}).get('points', []))}")


if __name__ == "__main__":
    main()
