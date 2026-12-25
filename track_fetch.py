#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
track_fetch.py — '트래킹' 단어(섹터·기업)별 새 뉴스 후보 모으기 (30분마다, 예약 작업 vantage-tracking)

1) 텔레그램 봇 명령 처리: /추가 네비우스 · /삭제 네비우스 · /목록  (처음 명령한 사람만 주인으로 인정)
2) docs/data/tracking/watchlist.json 의 단어마다 출처를 훑어 새 기사만 data_sources/_tracking_candidates.json 에 쓴다
   해외(market us): 구글 뉴스(로이터·블룸버그·CNBC·WSJ·배런스·마켓워치·FT·디인포메이션·AP·악시오스만) + 시킹알파·야후·나스닥 종목 피드
   한국(market kr): 구글 뉴스(한경·매경·이데일리·머니투데이·서울경제·연합·조선비즈·더벨·인포맥스·뉴스1·헤럴드경제만) + 한경 증권·연합 경제 피드
   섹터·주제(market theme): 해외·한국 둘 다
3) 잡글(추천주·"1,000달러 넣으면"·주가만 읊는 자동 기사 등)과 제목에 단어가 없는 기사는 여기서 1차로 뺀다.
   남은 후보를 Claude 가 읽고 걸러 요약한 뒤 track_apply.py 로 반영한다.

  python track_fetch.py            # 후보 수를 마지막 줄에 출력 ("후보 N건")
  python track_fetch.py --no-tg    # 텔레그램 명령 처리 건너뛰기
"""
import hashlib
import html
import json
import os
import re
import ssl
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

BASE = os.path.dirname(os.path.abspath(__file__))
WATCH = os.path.join(BASE, "docs", "data", "tracking", "watchlist.json")
STATE = os.path.join(BASE, "data_sources", "tracking_state.json")
CAND = os.path.join(BASE, "data_sources", "_tracking_candidates.json")
KST = timezone(timedelta(hours=9))
NOW = datetime.now(KST)

EN_SITES = ["reuters.com", "bloomberg.com", "cnbc.com", "wsj.com", "barrons.com", "marketwatch.com", "ft.com",
            "theinformation.com", "apnews.com", "axios.com", "finance.yahoo.com", "gartner.com", "businesswire.com"]
KO_SITES = ["hankyung.com", "mk.co.kr", "edaily.co.kr", "mt.co.kr", "sedaily.com", "yna.co.kr", "biz.chosun.com",
            "thebell.co.kr", "news.einfomax.co.kr", "news1.kr", "heraldcorp.com",
            # 2026-10-12 추가: 산업·IT 전문지와 주요 경제지(전자부품·반도체 기사가 여기서 먼저 나옴)
            "newsis.com", "asiae.co.kr", "fnnews.com", "etnews.com", "thelec.kr", "zdnet.co.kr", "businesspost.co.kr",
            "wowtv.co.kr", "etoday.co.kr", "dt.co.kr", "ddaily.co.kr", "hankooki.com", "ajunews.com", "chosun.com"]
KO_FEEDS = ["https://www.hankyung.com/feed/finance", "https://www.yna.co.kr/rss/economy.xml"]
# 대만 경제지(2026-10-10 사용자 요청: 공상시보) — TSMC·엔비디아 공급망·AI 서버·메모리·기판 보도가 빠르고 깊다. 검색은 중국어 이름+영문 이름
TW_SITES = ["ctee.com.tw", "money.udn.com"]
# 일본 매체 직접 피드(2026-12-02 사용자: 자민당 정책·경감세율을 일본 사이트 원문 링크로) — 구글 뉴스 우회 주소가 아니라 기사 주소가 그대로 온다.
# 단어에 "ja": [일본어 키워드…] 가 있을 때만 이 피드들에서 제목·요약에 키워드가 든 기사를 후보로 올린다.
JP_FEEDS = [("NHK 정치", "https://news.web.nhk/n-data/conf/na/rss/cat4.xml"), ("NHK 경제", "https://news.web.nhk/n-data/conf/na/rss/cat5.xml"),
            ("NHK 주요", "https://news.web.nhk/n-data/conf/na/rss/cat0.xml"),
            ("닛케이", "https://assets.wor.jp/rss/rdf/nikkei/news.rdf"), ("닛케이 경제", "https://assets.wor.jp/rss/rdf/nikkei/economy.rdf"),
            ("요미우리 정치", "https://assets.wor.jp/rss/rdf/yomiuri/politics.rdf"), ("요미우리 경제", "https://assets.wor.jp/rss/rdf/yomiuri/economy.rdf"),
            ("아사히 정치", "https://www.asahi.com/rss/asahi/politics.rdf"), ("아사히 경제", "https://www.asahi.com/rss/asahi/business.rdf"),
            ("산케이 정치", "https://assets.wor.jp/rss/rdf/sankei/politics.rdf"),
            ("야후재팬 국내", "https://news.yahoo.co.jp/rss/categories/domestic.xml"), ("야후재팬 경제", "https://news.yahoo.co.jp/rss/categories/business.xml"),
            # 2026-12-09 사용자: 일본 전용 뉴스 사이트 추가 — 기업·산업·IT(AX)·정책 원문
            ("닛케이 비즈니스", "https://assets.wor.jp/rss/rdf/nikkei/business.rdf"), ("닛케이 마켓", "https://assets.wor.jp/rss/rdf/nikkei/markets.rdf"),
            ("닛칸공업신문", "https://www.nikkan.co.jp/rss/nksrdf.rdf"), ("닛케이 크로스테크", "https://xtech.nikkei.com/rss/index.rdf"),
            ("ITmedia 비즈니스", "https://rss.itmedia.co.jp/rss/2.0/business.xml"), ("ITmedia AI+", "https://rss.itmedia.co.jp/rss/2.0/aiplus.xml"),
            ("도요게이자이", "https://toyokeizai.net/list/feed/rss"), ("다이아몬드", "https://diamond.jp/list/feed/rss/dol"),
            ("산케이 경제", "https://assets.wor.jp/rss/rdf/sankei/economy.rdf"), ("요미우리 주요", "https://assets.wor.jp/rss/rdf/yomiuri/latestnews.rdf"),
            ("총리관저", "https://www.kantei.go.jp/index-jnews.rdf"), ("재무성", "https://www.mof.go.jp/news.rss"),
            # 2026-12-23 사용자: 일본 휴머노이드 — 제조·전자 전문지 원문
            ("MONOist", "https://rss.itmedia.co.jp/rss/2.0/monoist.xml"), ("EE Times 재팬", "https://rss.itmedia.co.jp/rss/2.0/eetimes.xml"),
            ("ITmedia 뉴스", "https://rss.itmedia.co.jp/rss/2.0/news_bursts.xml")]
_JP_CACHE = {}


# 여러 종목을 한 줄로 묶은 시황 목록 — 그 회사 소식이 아니다
KABU_LIST = re.compile(r"^(今週の|本日の|前日に動いた|前日の|明日の|来週の|＜動意株|話題株|\[?【?話題株|.{0,12}ランキング)")


def kabutan(code):
    """일본 종목별 뉴스·적시공시(가부탄 종목 페이지, 원문 링크) — 일반 뉴스 피드에 잘 안 나오는 회사용(2026-12-23 사용자: 닛토쿠)"""
    page, out = http(f"https://kabutan.jp/stock/news?code={code}"), []
    for tm, href, title in re.findall(r'<time datetime="([^"]*T[^"]*)".{0,400}?<a href="([^"]+)"[^>]*>(.*?)</a>', page, re.S):
        title = html.unescape(re.sub(r"<[^>]+>|\s+", " ", title)).strip()
        if not title or KABU_LIST.search(title):
            continue
        # 공시 제목엔 회사 이름이 없어서 요약 칸에 종목코드를 넣어 단어 거르기를 통과시킨다
        out.append({"title": title, "url": urllib.parse.urljoin("https://kabutan.jp/", html.unescape(href)), "source": "가부탄",
                    "published": datetime.fromisoformat(tm).astimezone(KST), "src_url": "", "snippet": f"종목코드 {code}"})
    return out


def jp_feeds(keys):
    """일본 매체 피드(한 회차에 한 번만 받음)에서 키워드가 든 기사만"""
    if not _JP_CACHE:
        for name, u in JP_FEEDS:
            try:
                _JP_CACHE[u] = parse_rss(http(u), name)
            except Exception as e:
                _JP_CACHE[u] = []
                print(f"일본 피드 실패 {name}: {str(e)[:60]}")
    out, urls = [], set()
    for items in _JP_CACHE.values():
        for it in items:
            if it["url"] in urls:
                continue
            if any(k in it["title"] or k in it["snippet"] for k in keys):
                urls.add(it["url"])
                out.append(dict(it))
    return out

# 잡글: 추천·전망 낚시, 장기 가정, 자동 생성 시세 기사
JUNK = re.compile(
    r"(stocks? to (buy|watch|own)|should you buy|is it (time|too late) to buy|buy (now|right now)\??|"
    r"\binvested in\b|could be worth|millionaire|prediction:|\bmy top\b|\b\d+ (growth|ai|top|best) stocks?\b|"
    r"best stocks?|motley fool|zacks rank|strong buy|here'?s why|what you need to know|top (picks|stocks)|"
    r"wallstreetbets|social buzz|unusual options|options (activity|trading)|short interest|price target (raised|lowered) to \$?\d|"
    r"\bvs\.?\b.*which (stock|is)|economic moat|better buy|better .{0,30} pick|which .{0,20}stock is|"
    r"(in|out)flows detected|advanced charts|research & ratings|company & people|\| [A-Z]{1,5}$|"
    r"stock (quote|price) (today|history)|earnings (preview|call transcript)|"
    r"\b(put|call)\b.*\([A-Z]{1,5}\d{6}|[A-Z]{1,5}\d{6}[PC]\d{6,}|interactive stock chart|we asked chatgpt|"
    r"추천주|급등주|테마주 정리|오늘의 특징주|특징주 \]|\[마감시황\]|\[개장시황\]|장마감|주가 (\d|상승|하락) ?(%|률)|"
    r"\[포토\]|\[인사\]|\[부고\]|\[게시판\]|搜尋結果|懶人包|盤前|盤後|台股盤勢|個股)", re.I)
JUNK_SRC = re.compile(r"(fool\.com|motley fool|zacks|insidermonkey|investorplace|247wallst|24/7 wall|tipranks|"
                      r"gurufocus|marketbeat|simply wall|stocktwits|benzinga|finbold|coincodex)", re.I)

CTX = None


def http(url, timeout=25):
    global CTX
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (VANTAGE tracking)"})
    for ctx in ([CTX] if CTX else [None, ssl._create_unverified_context()]):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
                CTX = ctx
                return r.read().decode("utf-8", "replace")
        except Exception as e:
            err = e
    raise err


def load(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def slugify(term, ticker=""):
    if ticker:
        return re.sub(r"[^a-z0-9]+", "-", ticker.lower()).strip("-")
    a = re.sub(r"[^a-z0-9]+", "-", term.lower()).strip("-")
    return a if a and a.isascii() and len(a) >= 2 else "t-" + hashlib.md5(term.encode("utf-8")).hexdigest()[:8]


def norm_title(t):
    t = re.sub(r"\s+[-|·]\s+[^-|·]{2,40}$", "", t or "")           # 구글 뉴스 제목 끝 '- 매체명' 제거
    return re.sub(r"[\W_]+", "", t.lower())[:80]


# ── 1) 텔레그램 명령 ──────────────────────────────────────────
def telegram_commands(watch, state):
    try:
        import send_telegram as tg
        ups = tg.api("getUpdates", {"offset": state.get("tg_offset", 0), "timeout": 0,
                                    "allowed_updates": json.dumps(["message", "channel_post"])})
    except SystemExit:
        return False
    except Exception as e:
        print("텔레그램 명령 확인 실패:", e)
        return False
    changed = False
    for u in ups:
        state["tg_offset"] = u["update_id"] + 1
        m = u.get("message") or u.get("channel_post") or {}
        text = (m.get("text") or "").strip()
        chat = m.get("chat") or {}
        who = (m.get("from") or {}).get("id") or chat.get("id")
        text = plain_command(text)                     # '기판 추가해줘'·'삼성전기 빼줘' 같은 말도 명령으로
        mt = re.match(r"^/?(추가|삭제|목록|연결|add|del|list|link)(?:@\w+)?\s*(.*)$", text, re.I)
        if not mt:
            continue
        if not state.get("owner"):
            state["owner"] = who                       # 처음 명령한 사람이 주인
        if who != state["owner"] and chat.get("id") != state.get("channel"):
            continue
        cmd, arg = mt.group(1).lower(), mt.group(2).strip().strip('"\'')
        terms = watch.setdefault("terms", [])
        thread = m.get("message_thread_id") if m.get("is_topic_message") else None
        if cmd in ("연결", "link"):
            # 트래킹 전용 그룹의 토픽에서 '/연결 뉴스' · '/연결 블로그' → 그 토픽으로 보낸다(채널엔 안 올림)
            kind = ("blog" if re.search(r"블로그|인터뷰|blog|팟캐", arg, re.I) else "news" if re.search(r"뉴스|news", arg, re.I)
                    else "company" if re.search(r"기업|종목|회사|company", arg, re.I) else "")
            if not kind:
                reply = "어느 쪽을 연결할까요? '연결 기업'(기업별 토픽 그룹) · '연결 뉴스' · '연결 블로그' 중 하나를 보내 주세요."
            else:
                state.setdefault("route", {})[kind] = {"chat": chat.get("id"), "thread": thread}
                changed = True
                if kind == "company":   # 기업별 토픽 그룹 — 토픽은 그룹 전체에 만들므로 thread 는 안 씀
                    state["route"][kind] = {"chat": chat.get("id"), "thread": None}
                    reply = ("✅ 이 그룹을 '기업별 트래킹'으로 연결했습니다.\n기업·섹터마다 토픽을 자동으로 만들고, 기사는 그 토픽과 📋 종합 두 곳에 올립니다. "
                             "기업을 추가하면 토픽도 자동으로 생깁니다(최대 15분).")
                else:
                    reply = ("✅ 이 " + ("토픽" if thread else "대화방") + "에 " + ("트래킹 뉴스" if kind == "news" else "블로그·인터뷰(팟캐스트)") +
                             "를 보냅니다. 채널(돈벌레)에는 더 이상 올리지 않습니다.")
        elif cmd in ("추가", "add") and arg:
            new, dup = [], []
            for term, tk in split_terms(arg):          # 쉼표로 여러 개 보내도 하나씩 따로
                k = keyof(term)
                hit = next((t for t in terms if k in {keyof(x) for x in [t["term"], t.get("ticker", ""), t.get("name", "")] + t.get("aliases", []) if x}), None)
                if hit or (tk and any(tk == t.get("ticker") for t in terms)):
                    dup.append(hit["term"] if hit else term)      # AMAZON·AMZN 처럼 이미 있는 단어의 다른 이름이면 새로 안 만든다
                    continue
                terms.append({"term": term, "slug": slugify(term, tk), "market": "", "ticker": tk,
                              "aliases": [term] + ([tk] if tk else []), "resolved": False,
                              "added": NOW.strftime("%Y-%m-%d %H:%M"), "by": "telegram"})
                new.append(term)
            changed = changed or bool(new)
            reply = (("✅ 트래킹 추가: " + " ".join(f"#{hashtag(x)}" for x in new) + "\n다음 수집(30분 이내)부터 관련 뉴스를 보냅니다.")
                     if new else "") + (("\n" if new else "") + "이미 트래킹 중: " + " ".join(f"#{hashtag(x)}" for x in dup) if dup else "")
        elif cmd in ("삭제", "del") and arg:
            gone = []
            for term, _ in split_terms(arg):           # '삭제 AMZN' 처럼 다른 이름으로 불러도 그 단어를 지운다
                k = keyof(term)
                hit = next((t for t in watch["terms"] if k in {keyof(x) for x in [t["term"], t.get("ticker", ""), t.get("name", "")] + t.get("aliases", []) if x}), None)
                if hit and hit["term"] not in gone:
                    gone.append(hit["term"])
            watch["terms"] = [t for t in watch["terms"] if t["term"] not in gone]
            changed = changed or bool(gone)
            reply = ("🗑 트래킹 삭제: " + ", ".join(gone)) if gone else f"목록에 없는 단어: {arg}"
        else:
            reply = "📋 트래킹 목록\n" + ("\n".join(f"#{hashtag(t['term'])}" for t in terms) or "(비어 있음)") + \
                    "\n\n/추가 단어 · /삭제 단어 · /연결 뉴스(또는 블로그)"
        try:
            params = {"chat_id": chat.get("id"), "text": reply}
            if thread:
                params["message_thread_id"] = thread
            tg.api("sendMessage", params)
        except Exception:
            pass
    return changed


def url_key(u):
    """같은 글을 가리키는 주소를 하나로 — 유튜브는 영상 번호, 네이버 블로그는 글 번호, 나머지는 물음표 앞까지"""
    u = str(u or "")
    m = re.search(r"(?:youtu\.be/|[?&]v=|/shorts/|/live/)([\w-]{11})", u)
    if m:
        return "yt:" + m.group(1)
    m = re.search(r"blog\.naver\.com/PostView\.\w+\?.*?blogId=([\w-]+).*?logNo=(\d{6,})", u) or         re.search(r"blog\.naver\.com/([\w-]+)/(\d{6,})", u)
    if m:
        return f"nb:{m.group(1)}:{m.group(2)}"
    return re.sub(r"^https?://(www\.|m\.)?", "", u.split("?")[0].split("#")[0]).rstrip("/")


def plain_command(text):
    """슬래시·영어 없이 보낸 말을 명령으로 바꾼다. 예: '기판, ABF 추가' · '추가해줘 심텍' · '삼성전기 빼줘' · '목록 보여줘'"""
    t = re.sub(r"\s+", " ", text.strip().lstrip("/")).strip()
    if re.fullmatch(r"(트래킹 ?)?(목록|리스트|뭐 ?있(어|지|냐)\??)( ?보여 ?줘| ?알려 ?줘)?\??", t):
        return "목록"
    ADD = r"(추가|넣어|등록|트래킹)(해)?( ?줘| ?주세요| ?해줘| ?ㄱㄱ| ?하자)?[.!~]*"
    DEL = r"(삭제|빼|제외|지워|그만)(해)?( ?줘| ?주세요| ?해줘| ?ㄱㄱ| ?하자)?[.!~]*"
    for verb, pat in (("추가", ADD), ("삭제", DEL)):
        m = re.fullmatch(r"(.+?) ?(을|를|도|좀)? ?" + pat, t) or re.fullmatch(pat + r" (.+)", t)
        if m:
            arg = m.group(1) if not re.match(pat, t) else m.groups()[-1]
            arg = re.sub(r"\s*(이랑|하고|랑|그리고|및)\s*", ", ", arg.strip())
            return f"{verb} {arg}"
    return text


def keyof(x):
    return re.sub(r"[\s._\-]+", "", str(x).lower())


def hashtag(term):
    return re.sub(r"[^\w가-힣]", "", term.replace(" ", "_"))


def split_terms(arg):
    """'/추가 기판(티엘비, 심텍), 아마존(AMZN), 메타' → [('기판',''), ('티엘비',''), ('심텍',''), ('아마존','AMZN'), ('메타','')]
    쉼표·줄바꿈·슬래시로 나눈다. 괄호 안이 목록이면 묶음 이름과 안의 이름을 각각, 괄호 안이 영문 한 단어면 티커로 본다."""
    out = []

    def group(m):
        head, inner = m.group(1).strip(), m.group(2)
        parts = [p.strip() for p in re.split(r"[,/·\n]+", inner) if p.strip()]
        if len(parts) == 1 and re.fullmatch(r"[A-Za-z0-9.\-]{1,10}", parts[0]):
            return f"{head}\x00{parts[0].upper()}"          # 아마존(AMZN) → 티커 힌트
        return ",".join(([head] if head else []) + parts)
    s = re.sub(r"([^,(\n]*)\(([^)]*)\)", group, arg)
    for p in re.split(r"[,/·\n]+", s):
        p = p.strip().strip('"\'')
        if not p:
            continue
        term, _, tk = p.partition("\x00")
        if term.strip() and term.strip() not in [t for t, _ in out]:
            out.append((term.strip(), tk))
    return out


# ── 2) 출처별 수집 ────────────────────────────────────────────
def parse_rss(xml, default_src=""):
    out = []
    for it in re.findall(r"<item\b.*?</item>", xml, re.S):
        def tag(n):
            m = re.search(rf"<{n}\b[^>]*>(.*?)</{n}>", it, re.S)
            v = m.group(1) if m else ""
            v = re.sub(r"^<!\[CDATA\[(.*)\]\]>$", r"\1", v.strip(), flags=re.S)
            return html.unescape(re.sub(r"<[^>]+>", " ", v)).strip()
        src = tag("source") or default_src
        su = re.search(r'<source[^>]*url="([^"]+)"', it)                 # 구글 뉴스: 원 매체 주소
        try:
            pub = parsedate_to_datetime(tag("pubDate")).astimezone(KST)
        except Exception:
            try:                                                           # RDF(닛케이·요미우리·아사히 등): dc:date ISO
                # 로봇신문 등 pubDate 가 "2026-12-23 10:00:00"(한국 시각)인 곳도 받는다
                iso = tag("dc:date") or tag("pubDate")
                pub = datetime.fromisoformat(iso.replace("Z", "+00:00"))
                pub = pub.astimezone(KST) if pub.tzinfo else pub.replace(tzinfo=KST)
            except Exception:
                continue
        title = re.sub(r"\s+", " ", tag("title"))
        link = tag("link") or (re.search(r"<link>(.*?)</link>", it, re.S) or [None, ""])[1]
        out.append({"title": title, "url": link.strip(), "source": src, "published": pub, "src_url": su.group(1) if su else "",
                    "snippet": re.sub(r"\s+", " ", tag("description"))[:400]})
    return out


def gnews(query, sites, lang):
    """검색은 매체 제한 없이 하고(site: 를 여러 개 걸면 구글 뉴스가 검색어를 무시해 엉뚱한 기사를 줌 — 2026-10-12 확인),
    받은 뒤 원 매체 주소로 허용 목록만 남긴다"""
    q = f"({query}) when:2d"
    hl = {"en": "hl=en-US&gl=US&ceid=US:en", "ko": "hl=ko&gl=KR&ceid=KR:ko", "zh": "hl=zh-TW&gl=TW&ceid=TW:zh-Hant"}[lang]
    items = parse_rss(http("https://news.google.com/rss/search?q=" + urllib.parse.quote(q) + "&" + hl))
    keep = []
    for it in items:   # 구글 뉴스 제목 끝의 ' - 매체명' 은 떼고 매체 칸으로
        it["title"] = re.sub(r"\s+-\s+[^-]{2,40}$", "", it["title"])
        host = urllib.parse.urlparse(it.get("src_url") or "").netloc.lower()
        if any(host == d or host.endswith("." + d) for d in sites):
            keep.append(it)
    return keep


def parse_yt(xml, src):
    """유튜브 채널 새 영상(Atom). 쇼츠(/shorts/)는 뺀다."""
    out = []
    for e in re.findall(r"<entry>.*?</entry>", xml, re.S):
        link = (re.search(r'<link rel="alternate" href="([^"]+)"', e) or [None, ""])[1]
        if not link or "/shorts/" in link:
            continue
        title = html.unescape((re.search(r"<title>(.*?)</title>", e, re.S) or [None, ""])[1]).strip()
        pub = (re.search(r"<published>(.*?)</published>", e) or [None, ""])[1]
        try:
            pub = datetime.fromisoformat(pub.replace("Z", "+00:00")).astimezone(KST)
        except Exception:
            continue
        desc = html.unescape((re.search(r"<media:description>(.*?)</media:description>", e, re.S) or [None, ""])[1])
        out.append({"title": title, "url": link, "source": src, "published": pub, "snippet": re.sub(r"\s+", " ", desc)[:400]})
    return out


def parse_x(t):
    """X(트위터) 계정 새 글 — 파이썬으로는 X를 못 읽어서(공개 피드 막힘) 예약 작업 Claude가 수집 직전에
    InvestingWiki x_user_posts 결과를 data_sources/_x_inbox/<handle>.json 에 그대로 저장해 둔다. 그 파일을 읽는다."""
    h = (t.get("handle") or "").lstrip("@")
    data = load(os.path.join(BASE, "data_sources", "_x_inbox", h + ".json"), None)
    if data is None:
        raise RuntimeError(f"_x_inbox/{h}.json 없음 — x_user_posts 저장 단계 확인")
    out = []
    for p in data.get("posts") or []:
        try:
            pub = datetime.fromisoformat(p["created_at"]).astimezone(KST)
        except Exception:
            continue
        text = re.sub(r"\s+", " ", p.get("text") or "").strip()
        q = p.get("quoted") or {}
        if q.get("text"):
            text += " ‖ 인용 " + (q.get("author") or "") + ": " + re.sub(r"\s+", " ", q["text"]).strip()
        out.append({"title": re.sub(r"https://t\.co/\S+", "", (p.get("text") or "")).strip().split(chr(10))[0][:120] or "(그림·링크만)",
                    "url": p.get("url") or "", "source": t.get("name") or t["term"], "published": pub, "snippet": text[:1200]})
    return out


def fetch_term(t):
    if t.get("market") == "x":                               # X 계정: 새 글 전부 후보(거르기는 요약 단계 4-X)
        try:
            return parse_x(t), [], []
        except Exception as e:
            return [], [f"x {t.get('handle')}: {str(e)[:80]}"], []
    if t.get("market") == "youtube":                         # 유튜브 채널: 새 영상(쇼츠 제외)
        cid = t.get("channel_id") or ""
        try:
            return parse_yt(http(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"), t.get("name") or t["term"]), [], []
        except Exception as e:
            return [], [f"youtube {cid}: {str(e)[:80]}"], []
    if t.get("market") == "blog":                            # 네이버 블로그(blog_id) 또는 일반 RSS(feed — 서브스택 등): 새 글 전부
        bid = t.get("blog_id") or ""
        try:
            items = parse_rss(http(t.get("feed") or f"https://rss.blog.naver.com/{bid}.xml"), t.get("name") or t["term"])
            for it in items:
                it["url"] = re.sub(r"\?fromRss.*$", "", it["url"])
                it["source"] = t.get("name") or t["term"]
            return items, [], []
        except Exception as e:
            return [], [f"blog {bid}: {str(e)[:80]}"], []
    aliases = [a for a in (t.get("aliases") or [t["term"]]) if a]
    market = t.get("market") or ("kr" if re.search(r"[가-힣]", t["term"]) else "us")
    en = [a for a in aliases if not re.search(r"[가-힣]", a)]
    ko = [a for a in aliases if re.search(r"[가-힣]", a)] or [t["term"]]
    q = lambda xs: " OR ".join(f'"{x}"' for x in xs)
    got, errs = [], []

    def add(fn, *a):
        try:
            got.extend(fn(*a))
        except Exception as e:
            errs.append(f"{fn.__name__}: {str(e)[:80]}")

    if t.get("jp_only") and t.get("ja"):                 # 일본 매체 원문만(자민당 정책·경감세율 등) — 한국·영문·대만 검색은 건너뜀
        add(jp_feeds, [a for a in t["ja"] if a])
        if t.get("kabutan"):
            add(kabutan, t["kabutan"])
        return got, errs, aliases + list(t["ja"]) + ([f"종목코드 {t['kabutan']}"] if t.get("kabutan") else [])
    if market in ("us", "theme") and en:
        add(gnews, q(en), EN_SITES, "en")
    if market in ("kr", "theme") or (market == "us" and not en):
        add(gnews, q(ko), KO_SITES, "ko")
        for f in KO_FEEDS:
            add(lambda u: parse_rss(http(u), urllib.parse.urlparse(u).netloc), f)
    zh = [a for a in aliases if re.search(r"[一-鿿]", a) and not re.search(r"[가-힣]", a)]
    if zh or en:                                         # 대만 경제지(공상시보·경제일보)
        add(gnews, q(zh + en), TW_SITES, "zh")
    ja = [a for a in (t.get("ja") or []) if a]
    if ja:                                               # 일본 매체 직접 피드(원문 링크)
        add(jp_feeds, ja)
    for name, u in t.get("feeds") or []:                 # 단어 전용 전문지 RSS(원문 링크) — 옵티머스: 일렉트렉·테슬라라티 등(2026-12-23)
        add(lambda n=name, x=u: parse_rss(http(x), n))
    tk = (t.get("ticker") or "").upper()
    if market == "us" and tk:
        add(lambda: parse_rss(http(f"https://seekingalpha.com/api/sa/combined/{tk}.xml"), "Seeking Alpha"))
        add(lambda: parse_rss(http(f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={tk}&region=US&lang=en-US"), "Yahoo Finance"))
        add(lambda: parse_rss(http(f"https://www.nasdaq.com/feed/rssoutbound?symbol={tk}"), "Nasdaq"))
    return got, errs, aliases + ja + ([tk] if tk else [])


# ── 3) 최근 일주일 중복 확인(2026-10-10 사용자 지시: 새롭고 가장 최근 뉴스만, 지난 보도를 재탕한 기사는 뺀다) ──
STOP = set("the a an of to in on for and with is are as at by from its after over new says said will stock stocks shares "
           "inc corp group co ltd plc 및 등 의 에 를 을 이 가 은 는 와 과 로 으로 한다 했다 위해 대한 관련".split())


def sim(a, b):
    from difflib import SequenceMatcher
    return SequenceMatcher(None, norm_title(a), norm_title(b)).ratio()


def key_words(title, n=7):
    t = re.sub(r"[^\w가-힣$%.\- ]", " ", title)
    ws = [w for w in t.split() if w.lower() not in STOP and len(w) > 1]
    return ws[:n]


def week_check(cands, watch):
    """후보마다 ① 지난 7일 이미 보낸 기사(모든 단어) 중 비슷한 것 ② 다른 매체가 12시간 넘게 먼저 낸 비슷한 기사를 붙인다."""
    from datetime import datetime as _dt
    cut = (NOW - timedelta(days=7)).strftime("%Y-%m-%d %H:%M")
    sent = []
    for t in watch.get("terms", []):
        for it in load(os.path.join(BASE, "docs", "data", "tracking", "items", t["slug"] + ".json"), {}).get("items", []):
            if (it.get("published") or "") >= cut:
                sent.append(it)
    for c in [c for c in cands if c.get("kind") == "news"][:40]:
        if "earlier" in c:                                 # 지난번에 확인한 후보
            continue
        c["sent_similar"] = [{"headline": s["headline"], "title": s["title"], "published": s["published"]}
                             for s in sent if max(sim(c["title"], s["title"]), sim(c["title"], s["headline"])) >= 0.42][:3]
        kw = key_words(c["title"])
        c["earlier"] = []
        if len(kw) < 2:
            continue
        lang = "ko" if re.search(r"[가-힣]", c["title"]) else "en"
        hl = "hl=en-US&gl=US&ceid=US:en" if lang == "en" else "hl=ko&gl=KR&ceid=KR:ko"
        try:
            got = parse_rss(http("https://news.google.com/rss/search?q=" + urllib.parse.quote(" ".join(kw) + " when:7d") + "&" + hl))
        except Exception:
            continue
        mine = _dt.strptime(c["published"][:16], "%Y-%m-%d %H:%M").replace(tzinfo=KST)
        for g in got:
            g["title"] = re.sub(r"\s+-\s+[^-]{2,40}$", "", g["title"])
            if g["published"] < mine - timedelta(hours=12) and sim(c["title"], g["title"]) >= 0.38:
                c["earlier"].append({"title": g["title"], "source": g["source"], "published": g["published"].strftime("%Y-%m-%d %H:%M KST")})
        c["earlier"] = sorted(c["earlier"], key=lambda x: x["published"])[:4]
    return cands


def has_key(k, text):
    """영문 이름은 단어 단위로만('meta' 가 'metal' 에 걸리지 않게), 한글·한자는 포함 여부로"""
    if k.isascii():
        return re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", text) is not None
    return k in text


# ── 사이트 '추가' 요청(깃허브 이슈, 2026-10-13~) ──
# 사이트 트래킹 화면에서 열쇠 없이 추가·삭제하면 제목 "[트래킹] 추가: …" / "[트래킹·블로그] 추가: …" / "[트래킹·유튜브] 추가: …" /
# "[트래킹] 삭제: …" 인 깃허브 이슈 작성 화면이 열린다. 저장소 주인(minwook1011)이 연 이슈만, 처리한 번호는 state["issues_done"].
ISSUE_OWNER = "minwook1011"
ISSUE_RE = re.compile(r"^\[트래킹(?:·(블로그|유튜브))?\]\s*(추가|삭제)\s*[:：]\s*(.+)$")


def yt_channel(s):
    """유튜브 주소·@핸들 → (channel_id, 채널 이름). 못 찾으면 (None, None)"""
    s = s.strip()
    m = re.search(r"(UC[\w-]{22})", s)
    if m:
        cid = m.group(1)
    else:
        h = re.search(r"@[\w.\-가-힣]+", s)
        url = "https://www.youtube.com/" + (h.group(0) if h else s.split("youtube.com/")[-1].strip("/"))
        try:
            page = http(url)
            page = page.decode("utf-8", "replace") if isinstance(page, bytes) else page
            m = re.search(r'"(?:channelId|externalId)":"(UC[\w-]{22})"', page)
            cid = m.group(1) if m else None
        except Exception:
            cid = None
    if not cid:
        return None, None
    try:
        feed = http(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}")
        feed = feed.decode("utf-8", "replace") if isinstance(feed, bytes) else feed
        name = html.unescape((re.search(r"<title>(.*?)</title>", feed) or [None, ""])[1]) or cid
    except Exception:
        name = cid
    return cid, name


def blog_info(s):
    """네이버 블로그 주소·아이디 → (blog_id, 블로그 이름)"""
    s = s.strip()
    m = re.search(r"blog\.naver\.com/(?:PostList\.naver\?blogId=)?([A-Za-z0-9_\-]+)", s)
    bid = m.group(1) if m else (s if re.fullmatch(r"[A-Za-z0-9_\-]{3,40}", s) else None)
    if not bid:
        return None, None
    try:
        rss = http(f"https://rss.blog.naver.com/{bid}.xml")
        rss = rss.decode("utf-8", "replace") if isinstance(rss, bytes) else rss
        name = html.unescape((re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", rss, re.S) or [None, ""])[1]).strip() or bid
    except Exception:
        return None, None
    return bid, name


def site_requests(watch, state):
    """열린 이슈 중 트래킹 요청을 watchlist 에 반영. 바뀌면 True"""
    try:
        raw = http("https://api.github.com/repos/minwook1011/vantage-0910/issues?state=open&per_page=50")
        issues = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
    except Exception as e:
        print("사이트 요청(이슈) 확인 실패:", str(e)[:80])
        return False
    done = state.setdefault("issues_done", [])
    changed = False
    now = NOW.strftime("%Y-%m-%d %H:%M")
    for it in issues:
        if it.get("number") in done or (it.get("user") or {}).get("login") != ISSUE_OWNER or it.get("pull_request"):
            continue
        m = ISSUE_RE.match((it.get("title") or "").strip())
        if not m:
            continue
        kind, op, body = m.group(1), m.group(2), m.group(3)
        parts = [p.strip() for p in re.split(r"[,\n]+", body) if p.strip()]
        terms = watch.setdefault("terms", [])
        for p in parts:
            if op == "삭제":
                n = len(terms)
                terms[:] = [t for t in terms if t["term"] != p and t.get("blog_id") != p and t.get("name") != p]
                if len(terms) != n:
                    print(f"사이트 요청 삭제: {p}"); changed = True
                continue
            if kind == "블로그":
                bid, name = blog_info(p)
                if not bid:
                    print(f"사이트 요청 블로그 못 찾음: {p}"); continue
                if any(t.get("blog_id") == bid for t in terms):
                    continue
                short = re.sub(r"(님)?의\s*블로그$", "", name).strip() or bid
                terms.append({"term": short[:20], "slug": "blog-" + re.sub(r"[^a-z0-9]+", "-", bid.lower()).strip("-"), "market": "blog", "blog_id": bid,
                              "ticker": "", "name": name, "aliases": [], "resolved": True, "added": now, "by": "site", "backfill": 5})
                print(f"사이트 요청 블로그 추가: {name} ({bid})"); changed = True
            elif kind == "유튜브":
                cid, name = yt_channel(p)
                if not cid:
                    print(f"사이트 요청 유튜브 못 찾음: {p}"); continue
                if any(t.get("channel_id") == cid for t in terms):
                    continue
                terms.append({"term": re.sub(r"\s*[-|·].*$", "", name).strip()[:20] or name[:20], "slug": "yt-" + cid[-8:].lower(), "market": "youtube",
                              "channel_id": cid, "ticker": "", "name": name, "aliases": [], "resolved": True, "added": now, "by": "site", "backfill": 3})
                print(f"사이트 요청 유튜브 추가: {name} ({cid})"); changed = True
            else:
                if any(t["term"] == p for t in terms):
                    continue
                terms.append({"term": p, "slug": slugify(p, ""), "market": "", "ticker": "", "aliases": [p], "resolved": False, "added": now, "by": "site"})
                print(f"사이트 요청 단어 추가: {p}"); changed = True
        done.append(it["number"])
    state["issues_done"] = done[-300:]
    return changed


def main():
    a = sys.argv[1:]
    watch = load(WATCH, {"schema": 1, "terms": []})
    state = load(STATE, {"tg_offset": 0, "seen": {}})
    changed = False if "--no-tg" in a else telegram_commands(watch, state)
    if "--no-tg" not in a and site_requests(watch, state):   # 사이트 '추가' 요청(깃허브 이슈)
        changed = True
    if changed:
        watch["updated"] = NOW.strftime("%Y-%m-%d %H:%M KST")
        save(WATCH, watch)

    seen = state.setdefault("seen", {})
    # 지난번 후보를 아직 반영 못 했으면(요약 도중 실패 등) 이어서 처리
    old_cut = (NOW - timedelta(hours=36)).strftime("%Y-%m-%d %H:%M")   # 너무 오래 밀린 뉴스 후보는 버림(블로그·유튜브는 유지)
    cands = [c for c in load(CAND, {}).get("candidates", []) if any(t["term"] == c["term"] for t in watch.get("terms", []))
             and (c.get("kind") != "news" or c.get("published", "") >= old_cut)]
    report = [f"지난번 미처리 후보 {len(cands)}건 이어서"] if cands else []
    popped = []
    for t in watch.get("terms", []):
        slug = t.setdefault("slug", slugify(t["term"], t.get("ticker", "")))
        first = slug not in state.setdefault("started", {})
        since = NOW - timedelta(hours=24 if first else 36)       # 새 단어는 최근 24시간만(첫 수집 폭주 방지)
        # 블로그·유튜브는 글 주소로만 구별한다(2026-12-26 사용자: 농구천재 글 9개 누락 — 「몇 개의 그래프들 - …」의 뒤쪽이 매체명으로 지워져
        # 전부 같은 글로 버려졌음). PC 가 며칠 꺼져 있어도 빠지지 않게 9일치를 다시 본다(이미 본 기록은 10일 남음)
        by_url = t.get("market") in ("blog", "youtube")
        if by_url and not first:
            since = NOW - timedelta(days=9)
        items, errs, keys = fetch_term(t)
        keys_l = [k.lower() for k in keys if k]
        kept = 0
        # 블로그 'backfill: N' — 최근 글 N개는 기간·기록과 상관없이 한 번 다시 올린다(이미 요약한 글은 제외)
        back = int(t.pop("backfill", 0) or 0) if t.get("market") in ("blog", "youtube", "x") else 0
        if back:
            popped.append(t["term"])
            done_ids = {x["id"] for x in load(os.path.join(BASE, "docs", "data", "tracking", "items", slug + ".json"), {}).get("items", [])}
        have_urls = {url_key(x.get("url")) for x in load(os.path.join(BASE, "docs", "data", "tracking", "items", slug + ".json"), {}).get("items", [])}
        for n_i, it in enumerate(sorted(items, key=lambda x: x["published"], reverse=True)):
            nt = norm_title(it["title"])
            sid = hashlib.md5((slug + nt).encode("utf-8")).hexdigest()[:12]
            # 같은 글·영상인데 제목만 고친 경우(유튜브 제목 바꾸기·블로그 제목 수정)도 같은 것으로 본다 — 주소 기준 기록
            uk = url_key(it["url"])
            uid = "u" + hashlib.md5((slug + uk).encode("utf-8")).hexdigest()[:11]
            if by_url:
                sid, nt = uid, nt or uk
            if back and n_i < back and nt and sid not in done_ids and uk not in have_urls:
                pass
            elif not nt or sid in seen or uid in seen or uk in have_urls or it["published"] < since:
                continue
            seen[sid] = seen[uid] = NOW.strftime("%Y-%m-%d")       # 후보로 올린 건 다시 안 올림(채택·탈락 무관)
            blog = t.get("market") in ("blog", "youtube", "x")     # 블로그·유튜브·X는 단어 거르기 없이 새 글 전부 후보
            text = (it["title"] + " " + it["snippet"]).lower()
            if not blog and (JUNK.search(it["title"]) or JUNK_SRC.search(it["source"] + " " + it["url"])):
                continue
            # 구글 뉴스는 제목에 있어야(설명문엔 "Google" 이 늘 들어감). 한경·연합·시킹알파 등 요약문이 정확한 출처는 요약문까지 본다
            where = it["title"].lower() if "news.google.com" in it["url"] else text
            # loose: 구글 뉴스가 검색어로 이미 고른 기사는 제목에 단어가 없어도 후보로(예: '日, 방위산업전략…') — 거르기는 요약 단계 focus 가 함
            if not blog and not any(has_key(k, where) for k in keys_l) and not (t.get("loose") and "news.google.com" in it["url"]):
                continue
            if any(url_key(c["url"]) == uk if by_url else norm_title(c["title"]) == nt for c in cands):
                continue
            cands.append({"id": sid, "term": t["term"], "slug": slug,
                          "kind": "video" if t.get("market") == "youtube" else "x" if t.get("market") == "x" else "blog" if blog else "news",
                          "source": it["source"], "url": it["url"], "title": it["title"], "snippet": it["snippet"],
                          "published": it["published"].strftime("%Y-%m-%d %H:%M KST")}
                         | ({"focus": t["focus"]} if t.get("focus") else {}))      # 단어별 관심 범위(예: 가트너는 AI 관련만)
            kept += 1
        state["started"][slug] = state["started"].get(slug) or NOW.strftime("%Y-%m-%d %H:%M")
        report.append(f"#{hashtag(t['term'])} 원문 {len(items)} → 후보 {kept}" + (f" (실패: {'; '.join(errs)})" if errs else ""))

    if popped:                                     # backfill 표시는 한 번 쓰고 지운다
        save(WATCH, watch)
        report.append("최근 글 다시 올림: " + ", ".join(popped) + " · 목록 바뀜")

    cands = week_check(cands, watch)
    flagged = sum(1 for c in cands if c.get("earlier") or c.get("sent_similar"))
    if flagged:
        report.append(f"지난 7일 비슷한 보도가 있는 후보 {flagged}건(재탕 여부 확인 필요)")

    # 오래된 기록 정리(10일)
    cut = (NOW - timedelta(days=10)).strftime("%Y-%m-%d")
    state["seen"] = {k: v for k, v in seen.items() if v >= cut}
    save(STATE, state)
    unresolved = [t["term"] for t in watch.get("terms", []) if not t.get("resolved")]
    # 지난 3일 우리가 이미 보낸 뉴스 제목(한국어) — 다른 매체·언어로 다시 나온 같은 사건을 걸러내는 기준(예약 작업 4-1)
    recent, cut3 = [], (NOW - timedelta(days=3)).strftime("%Y-%m-%d %H:%M")
    for t in watch.get("terms", []):
        if t.get("market") in ("blog", "youtube", "x"):
            continue
        for x in load(os.path.join(BASE, "docs", "data", "tracking", "items", t["slug"] + ".json"), {}).get("items", []):
            if (x.get("written") or "") >= cut3:
                recent.append({"term": t["term"], "written": x["written"][5:16], "headline": x.get("headline", "")})
    recent.sort(key=lambda r: r["written"], reverse=True)
    save(CAND, {"generated": NOW.strftime("%Y-%m-%d %H:%M KST"), "unresolved": unresolved, "candidates": cands,
                "recent_sent": recent})
    for r in report:
        print(r)
    if unresolved:
        print("정보 확인 필요(시장·티커·영문 이름):", ", ".join(unresolved))
    print(f"후보 {len(cands)}건" + (" · 목록 바뀜" if changed else ""))


if __name__ == "__main__":
    main()
