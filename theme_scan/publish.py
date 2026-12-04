"""테마 스캔 3단계 — 사이트 게시 파일 만들기.

python theme_scan/publish.py <work_dir> <YYYY-MM-DD>
  work_dir 안의 screens.json + res_US.json·res_KR.json·res_JP.json 으로
  docs/theme-scan/<날짜>.html 을 만들고 docs/theme-scan/index.json 에 그날을 넣는다(최근 120일 유지).
  원본 JSON 도 docs/theme-scan/data/<날짜>.json 으로 남긴다(나중에 다시 그리거나 비교할 때).
"""
import json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "docs" / "theme-scan"


def main():
    work, day = Path(sys.argv[1]), sys.argv[2]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "data").mkdir(exist_ok=True)
    html = OUT / f"{day}.html"
    r = subprocess.run([sys.executable, str(HERE / "build_movers.py"), str(work / "screens.json"), str(work), str(html),
                        "--title", f"오늘의 테마 스캔 {day}"], capture_output=True, text=True, encoding="utf-8")
    print(r.stdout.strip(), r.stderr.strip())
    if r.returncode != 0:
        sys.exit(r.returncode)
    # robots: 검색엔진에 안 걸리게
    t = html.read_text(encoding="utf-8").replace('<meta charset="utf-8">', '<meta charset="utf-8">\n<meta name="robots" content="noindex, nofollow, noarchive">', 1)
    html.write_text(t, encoding="utf-8", newline="\n")

    screens = json.loads((work / "screens.json").read_text(encoding="utf-8"))
    bundle = {"date": day, "screens": screens}
    for m in ("US", "KR", "JP"):
        p = work / f"res_{m}.json"
        if p.exists():
            bundle[f"res_{m}"] = json.loads(p.read_text(encoding="utf-8"))
    (OUT / "data" / f"{day}.json").write_text(json.dumps(bundle, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")

    ix_p = OUT / "index.json"
    ix = json.loads(ix_p.read_text(encoding="utf-8")) if ix_p.exists() else {"days": []}
    days = [d for d in ix.get("days", []) if d["date"] != day]
    days.append({"date": day, "counts": {m: len(v.get("rows", [])) for m, v in screens.items()},
                 "asof": {m: v.get("asof") for m, v in screens.items()},
                 "themes": {m: [t["name"] for t in bundle.get(f"res_{m}", {}).get("themes", [])][:6] for m in screens}})
    days.sort(key=lambda d: d["date"], reverse=True)
    ix = {"updated": day, "days": days[:120]}
    ix_p.write_text(json.dumps(ix, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print("published", html.relative_to(ROOT), "· index", len(ix["days"]), "days")


if __name__ == "__main__":
    main()
