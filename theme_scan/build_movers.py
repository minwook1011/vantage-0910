"""테마 스캔 페이지 만들기: screens.json(스크리닝) + res_{US,KR,JP}.json(리서치) → 3탭 HTML.

python build_movers.py <screens.json> <res_dir> <out.html> [--title 제목]
- 탭 순서: 미국 → 한국 → 일본. res 파일이 없는 시장은 「리서치 없음」으로 종목만 보인다.
- 리서치에 빠진 종목은 「원인 미확인」 묶음에 자동으로 넣고 경고한다.
"""
import html, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TPL = Path(__file__).resolve().parent / "movers_template.html"
MK = [("US", "미국", "전 거래일"), ("KR", "한국", "장중 스팟"), ("JP", "일본", "장중 스팟")]
UNIT = {"US": ("달러", 1e6, "백만$"), "KR": ("원", 1e8, "억원"), "JP": ("엔", 1e8, "억엔")}
e = lambda s: html.escape(str(s if s is not None else ""), quote=True)


def badges(r):
    b = []
    if r["pct"] >= 20:
        b.append('<span class="bd p20">+20%↑</span>')
    elif r["pct"] >= 10:
        b.append('<span class="bd p10">+10%↑</span>')
    j = r.get("rank_jump")
    if r.get("prev_rank") is None:
        b.append('<span class="bd new">신규 진입</span>')
    elif j is not None and j >= 30:
        b.append(f'<span class="bd jmp">순위 ▲{j}</span>')
    return "".join(b)


def links(ls):
    ls = [l for l in (ls or []) if l.get("name")]
    if not ls:
        return ""
    return '<div class="lk">' + "".join(
        f'<a href="{e(l["url"])}" target="_blank" rel="noopener">{e(l["name"])}</a>' if l.get("url") else f"<span>{e(l['name'])}</span>"
        for l in ls) + "</div>"


SRC_KO = {"x": "X", "substack": "섭스택", "blog": "블로그", "telegram": "텔레그램", "news": "뉴스"}


def voices(vs):
    vs = [v for v in (vs or []) if v.get("text")]
    if not vs:
        return ""
    out = []
    for v in vs:
        who = e(v.get("who", ""))
        if v.get("url"):
            who = f'<a href="{e(v["url"])}" target="_blank" rel="noopener">{who}</a>'
        out.append(f'<li><span class="vs">{e(SRC_KO.get(v.get("src"), v.get("src", "")))}</span><b>{who}</b> {e(v["text"])}</li>')
    return '<div class="voices"><h4>시장 반응</h4><ul>' + "".join(out) + "</ul></div>"


def main():
    screens = json.load(open(sys.argv[1], encoding="utf-8"))
    res_dir = Path(sys.argv[2])
    out = sys.argv[3]
    title = sys.argv[sys.argv.index("--title") + 1] if "--title" in sys.argv else "테마 스캔"
    warns, tabs, panels, metas = [], [], [], []
    for code, ko, kind in MK:
        sc = screens.get(code)
        if not sc:
            continue
        rows = {r["code"]: r for r in sc["rows"]}
        rp = res_dir / f"res_{code}.json"
        res = json.load(open(rp, encoding="utf-8")) if rp.exists() else {"summary": [], "themes": [], "singles": []}
        names = res.get("names", {})
        unit, div, ulabel = UNIT[code]

        def nm(c):
            return names.get(c) or rows[c]["name"]

        def row_html(c, note=""):
            r = rows[c]
            j = r.get("rank_jump")
            jtxt = "신규" if r.get("prev_rank") is None else (f"▲{j}" if j and j > 0 else (f"▼{-j}" if j and j < 0 else "–"))
            return (f'<tr><td class="nm"><b>{e(nm(c))}</b><code>{e(c)}</code><span class="bds">{badges(r)}</span>'
                    + (f'<span class="note">{e(note)}</span>' if note else "") + "</td>"
                    f'<td class="n pct">+{r["pct"]:.2f}%</td><td class="n">{r["rank"]}</td><td class="n">{jtxt}</td>'
                    f'<td class="n">{r["value"]/div:,.0f}</td></tr>')

        used = []
        body = []
        chips = []
        themes = sorted(res.get("themes", []), key=lambda t: -len([c for c in t.get("stocks", []) if c in rows]))
        for i, t in enumerate(themes):
            st = [c for c in t.get("stocks", []) if c in rows]
            bad = [c for c in t.get("stocks", []) if c not in rows]
            if bad:
                warns.append(f"{code} 테마 '{t.get('name')}'에 스크리닝에 없는 코드: {bad}")
            if not st:
                continue
            used += st
            st.sort(key=lambda c: -rows[c]["pct"])
            tid = f"{code.lower()}-t{i}"
            chips.append(f'<a href="#{tid}">{e(t["name"])}<span>{len(st)}</span></a>')
            body.append(f'<section class="theme" id="{tid}"><div class="par">{e(t.get("parent", ""))}</div>'
                        f'<h3>{e(t["name"])}<span class="cnt">{len(st)}종목</span>{"<span class=uv>미확인</span>" if t.get("unverified") else ""}</h3>'
                        f'<p class="hl"><span>{e(t.get("headline", ""))}</span></p><p class="why">{e(t.get("why", ""))}</p>{links(t.get("links"))}{voices(t.get("voices"))}'
                        f'<div class="tbl"><table><thead><tr><th>종목</th><th class="n">등락</th><th class="n">거래대금 순위</th><th class="n">순위 변화</th><th class="n">거래대금({ulabel})</th></tr></thead><tbody>'
                        + "".join(row_html(c, (t.get("notes") or {}).get(c, "")) for c in st) + "</tbody></table></div></section><hr class=\"cut\">")
        sg = [s for s in res.get("singles", []) if s.get("code") in rows]
        used += [s["code"] for s in sg]
        miss = [c for c in rows if c not in used]
        dup = sorted({c for c in used if used.count(c) > 1})
        if dup:
            warns.append(f"{code} 두 번 나온 종목: {dup}")
        if miss and rp.exists():
            warns.append(f"{code} 리서치에 빠진 종목(원인 미확인으로 표시): {miss}")
        sg_html = "".join(
            f'<div><div class="t">{e(nm(s["code"]))} <code>{e(s["code"])}</code><span class="pct">+{rows[s["code"]]["pct"]:.2f}%</span> <span class="bds">{badges(rows[s["code"]])}</span>{"<span class=uv>미확인</span>" if s.get("unverified") else ""}</div>'
            f'<p><b>{e(s.get("headline", ""))}</b> {e(s.get("why", ""))}</p>{links(s.get("links"))}{voices(s.get("voices"))}</div>' for s in sorted(sg, key=lambda s: -rows[s["code"]]["pct"]))
        if miss:
            sg_html += "".join(f'<div><div class="t">{e(nm(c))} <code>{e(c)}</code><span class="pct">+{rows[c]["pct"]:.2f}%</span> <span class="bds">{badges(rows[c])}</span></div><p>원인 미확인</p></div>' for c in sorted(miss, key=lambda c: -rows[c]["pct"]))
        if sg_html:
            chips.append(f'<a href="#{code.lower()}-sg">개별 이슈<span>{len(sg) + len(miss)}</span></a>')
            body.append(f'<section class="theme singles" id="{code.lower()}-sg"><div class="par">테마로 묶이지 않는 종목</div><h3>개별 이슈</h3><div class="sg">{sg_html}</div></section>')

        ex = [x for x in res.get("extra_issues", []) if x.get("title")]
        if ex:
            chips.append(f'<a href="#{code.lower()}-ex">그 밖의 이슈<span>{len(ex)}</span></a>')
            body.append(f'<hr class="cut"><section class="theme singles" id="{code.lower()}-ex"><div class="par">테마 밖이지만 오늘·다음 장에 볼 만한 산업 이슈</div><h3>그 밖의 이슈</h3><div class="sg">'
                        + "".join(f'<div><div class="t">{e(x["title"])}{"<span class=uv>미확인</span>" if x.get("unverified") else ""}</div><p>{e(x.get("text", ""))}</p>{links(x.get("links"))}</div>' for x in ex)
                        + "</div></section>")
        n10 = sum(1 for r in rows.values() if r["pct"] >= 10)
        n20 = sum(1 for r in rows.values() if r["pct"] >= 20)
        nj = sum(1 for r in rows.values() if (r.get("rank_jump") or 0) >= 30 or r.get("prev_rank") is None)
        summ = "".join(f"<li>{e(s)}</li>" for s in res.get("summary", []))
        panels.append(
            f'<div id="p-{code}" role="tabpanel">'
            f'<div class="cond"><span>{kind} · 거래대금 상위 200 · +5% 이상</span><span>기준 <b>{e(sc["asof"])}</b></span><span><b>{len(rows)}</b>종목 (+10%↑ {n10} · +20%↑ {n20} · 순위 ▲30↑ {nj})</span>'
            f'<span class="legend"><span class="bd p20">+20%↑</span><span class="bd p10">+10%↑</span><span class="bd jmp">순위 ▲30↑</span><span class="bd new">신규 진입</span></span></div>'
            + (f'<div class="sum"><h2>오늘의 큰 흐름</h2><ul>{summ}</ul></div>' if summ else "")
            + f'<nav class="th">{"".join(chips)}</nav>'
            + ("".join(body) if body else '<p class="empty">조건에 맞는 종목이 없다.</p>') + "</div>")
        tabs.append(f'<button role="tab" data-t="{code}" aria-selected="false">{ko}<small>{len(rows)}</small></button>')
        metas.append(f"{ko} {sc['asof']}")

    foot = ("<p>조건: 거래대금 상위 200위 안 + 등락률 +5% 이상(ETF·ETN 제외). +10%·+20% 이상은 노랑 표시. "
            "「순위 ▲N」은 전 거래일 거래대금 순위보다 N계단 이상(30 이상) 오른 종목, 「신규 진입」은 전일 후보군 밖에서 들어온 종목이다.</p>"
            "<p>한국·일본은 장중 스팟(누적 거래대금) 기준이고 전일 순위는 전일 하루 거래대금으로 매긴다. 미국은 전 거래일 종가 기준이다.</p>"
            "<p>자료: 네이버 금융(한국), 야후 재팬(일본), 야후 파이낸스(미국) 시세 · 원인은 각 나라 현지 언론·공시. 「미확인」은 SNS에만 있는 내용이다.</p>")
    tpl = TPL.read_text(encoding="utf-8")
    page = (tpl.replace("{{TITLE}}", e(title)).replace("{{H1}}", e(title).replace("테마", "<b>테마</b>", 1))
            .replace("{{META}}", e(" · ".join(metas))).replace("{{TABS}}", "".join(tabs))
            .replace("{{PANELS}}", "".join(panels)).replace("{{FOOT}}", foot))
    Path(out).write_text(page, encoding="utf-8")
    for w in warns:
        print("경고:", w)
    print("ok", out)


if __name__ == "__main__":
    main()
