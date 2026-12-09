/* trends.js — 검색 트렌드 보드 (trends.html)
   2026-10-12 사용자: 소비재 브랜드·상품 검색 관심도를 카드로 모아 트렌드를 먼저 포착.
   2026-12-09 사용자: 구글 선정 순위(#rank — 지금 뜨는 검색어·급상승 관련 검색어)를 보드처럼 한눈에.
   2026-12-09 사용자: 기업마다 대표 상품·IP 키워드를 전수조사해 넣고, 카드 제목 밑에 기업 이름을 작게(x.co).
   데이터: data/trends/board.json (fetch_trend_board.py — 구글 트렌드 최근 5년 주간, 키워드마다 최댓값 100)
   관심(하트): 기기 간 동기화되는 기존 키 "vantage-datahub-favorite-companies-v1" 의 tr 칸(새 키를 만들지 않는다). */
(function () {
  "use strict";
  var app = document.getElementById("tb");
  var FKEY = "vantage-datahub-favorite-companies-v1";
  var CATS = [["all", "전체"], ["food", "먹거리"], ["fashion", "패션·뷰티"], ["house", "생활·집"], ["hobby", "취미·콘텐츠"], ["etc", "기타"]];
  var MKS = [["all", "전체"], ["us", "미국"], ["jp", "일본"], ["kr", "한국"], ["hk", "홍콩"]];
  var SORTS = [["spk", "급등"], ["yoy", "전년 대비"], ["now", "현재 관심도"]];
  var GEO = { US: "미국", JP: "일본", KR: "한국", "": "전 세계" };
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function root() { try { var v = JSON.parse(localStorage.getItem(FKEY) || "{}"); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; } catch (e) { return {}; } }
  function favs() { var r = root(); return Array.isArray(r.tr) ? r.tr : []; }
  function setFavs(a) { try { var r = root(); r.tr = a; localStorage.setItem(FKEY, JSON.stringify(r)); } catch (e) {} }
  var st = { cat: "all", mk: "all", sort: "spk", q: "", fav: false };
  try { var sv = JSON.parse(localStorage.getItem("trends-view") || "null"); if (sv) { st.cat = sv.cat || "all"; st.mk = sv.mk || "all"; st.sort = sv.sort || "spk"; } } catch (e) {}
  function keep() { try { localStorage.setItem("trends-view", JSON.stringify({ cat: st.cat, mk: st.mk, sort: st.sort })); } catch (e) {} }

  function pct(v) { return v == null ? "—" : (v > 0 ? "+" : "") + v.toFixed(1) + "%"; }
  function cls(v) { return v == null ? "" : v > 0 ? "up" : v < 0 ? "dn" : ""; }
  function spark(pts, partial) {
    var n = pts.length; if (n < 2) return "";
    var W = 200, H = 54, max = Math.max.apply(null, pts.concat([1]));
    var xy = pts.map(function (v, i) { return [(i / (n - 1)) * W, H - 3 - (v / max) * (H - 8)]; });
    var full = partial ? xy.slice(0, -1) : xy;
    var d = full.map(function (p, i) { return (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1); }).join("");
    var ya = Math.round(n - 53), mark = ya > 0 ? '<line x1="' + xy[ya][0].toFixed(1) + '" x2="' + xy[ya][0].toFixed(1) + '" y1="2" y2="' + H + '" class="ya"/>' : "";
    var tail = partial ? '<path d="M' + xy[n - 2][0].toFixed(1) + " " + xy[n - 2][1].toFixed(1) + "L" + xy[n - 1][0].toFixed(1) + " " + xy[n - 1][1].toFixed(1) + '" class="pt"/>' : "";
    return '<svg viewBox="0 0 ' + W + " " + H + '" preserveAspectRatio="none" aria-hidden="true">' + mark + '<path d="' + d + '" class="ln"/>' + tail + "</svg>";
  }
  function stockLink(x) {
    if (x.mk === "jp") return "jp-screener.html?u=consumer&code=" + encodeURIComponent(x.tk);
    if (x.hub) return "datahub.html?co=" + encodeURIComponent(x.tk) + "#company";
    return "";
  }
  function gUrl(x) { return "https://trends.google.com/trends/explore?date=today%205-y" + (x.geo ? "&geo=" + x.geo : "") + "&q=" + encodeURIComponent(x.kw); }

  /* ---- 구글 선정 순위 (#rank) — data/trends/rank.json (fetch_trend_rank.py) ---- */
  var RK = null, rs = { tab: "tn", geo: "JP", mk: "all", cat: "all", q: "" };
  try { var rv = JSON.parse(localStorage.getItem("trends-rank") || "null"); if (rv) { rs.tab = rv.tab || "tn"; rs.geo = rv.geo || "JP"; rs.mk = rv.mk || "all"; rs.cat = rv.cat || "all"; } } catch (e) {}
  var GEOS = [["JP", "일본"], ["US", "미국"], ["KR", "한국"]];
  function ago(t) { var m = (Date.now() - new Date(t).getTime()) / 60000; if (!(m >= 0)) return ""; return m < 60 ? Math.round(m) + "분 전" : m < 1440 ? Math.round(m / 60) + "시간 전" : Math.round(m / 1440) + "일 전"; }
  function num(v) { return v >= 10000 ? (v / 10000).toFixed(v >= 100000 ? 0 : 1).replace(/\.0$/, "") + "만" : v.toLocaleString(); }
  function rise(v) { return v >= 5000 ? '<b class="rk-bo">급증</b>' : '<b class="up">+' + v.toLocaleString() + "%</b>"; }
  function qx(q, k2) { return k2 ? esc(k2) + ' <small>' + esc(q) + "</small>" : esc(q); }
  function gq(q, geo, tf) { return "https://trends.google.com/trends/explore?date=" + encodeURIComponent(tf || "today 3-m") + (geo ? "&geo=" + geo : "") + "&q=" + encodeURIComponent(q); }
  function drawRank() {
    if (!RK) {
      app.innerHTML = '<div class="tb-empty">구글 선정 순위를 불러오는 중…</div>';
      fetch("data/trends/rank.json?t=" + Date.now(), { cache: "no-cache" }).then(function (r) { if (!r.ok) throw 0; return r.json(); })
        .then(function (R) { RK = R; drawRank(); })
        .catch(function () { RK = { trending: {}, rising: [], cards: [] }; drawRank(); });
      return;
    }
    try { localStorage.setItem("trends-rank", JSON.stringify(rs)); } catch (e) {}
    var seg = function (k, arr) { return '<div class="tb-seg">' + arr.map(function (o) { return '<button data-r' + k + '="' + o[0] + '"' + (rs[k] === o[0] ? ' aria-pressed="true"' : "") + ">" + o[1] + "</button>"; }).join("") + "</div>"; };
    var TN = RK.trending || {}, q = rs.q.toLowerCase();
    var h = '<div class="tb-head"><div><a class="tb-back" href="#">‹ 키워드 보드</a><div class="kicker">검색 트렌드 · 구글 선정 순위</div><h1>구글 선정 순위</h1>' +
      '<div class="tb-sub">구글 트렌드가 직접 뽑은 순위 · 갱신 ' + esc(RK.updated || "—") + "</div></div></div>" +
      '<div class="tb-bar">' + seg("tab", [["tn", "지금 뜨는 검색어"], ["ri", "급상승 관련 검색어"]]);
    if (rs.tab === "tn") {
      h += seg("geo", GEOS) + '<input type="search" id="tb-q" placeholder="검색어 찾기" value="' + esc(rs.q) + '"></div>';
      var L = (TN[rs.geo] || []).filter(function (x) { return !q || (x.q + " " + (x.ko || "")).toLowerCase().indexOf(q) >= 0; });
      var day = L.filter(function (x) { return Date.now() - new Date(x.t).getTime() < 864e5; }).sort(function (a, b) { return b.tr - a.tr; });
      var wk = L.filter(function (x) { return day.indexOf(x) < 0; }).sort(function (a, b) { return b.tr - a.tr; });
      var row = function (x, i) {
        var n = (x.news || [])[0];
        return '<a class="rk-row" href="https://www.google.com/search?q=' + encodeURIComponent(x.q) + '" target="_blank" rel="noopener">' +
          '<span class="rk-n">' + (i + 1) + "</span>" +
          '<span class="rk-q">' + qx(x.q, x.ko) + (n ? '<em>' + esc(n.ko || n.ti) + (n.s ? " · " + esc(n.s) : "") + "</em>" : "") + "</span>" +
          '<span class="rk-v">검색 ' + num(x.tr) + "+<small>" + ago(x.t) + "</small></span></a>";
      };
      h += '<h2 class="rk-h">최근 24시간 <small>' + day.length + "개 · 검색량 순</small></h2>" +
        '<div class="rk-list">' + (day.length ? day.map(row).join("") : '<div class="tb-empty">최근 24시간 자료가 아직 없습니다.</div>') + "</div>" +
        (wk.length ? '<h2 class="rk-h">지난 7일 <small>' + wk.length + "개</small></h2><div class=\"rk-list\">" + wk.map(row).join("") + "</div>" : "");
      h += '<div class="tb-note"><b>지금 뜨는 검색어</b> = 구글 트렌드 「Trending now」(나라별로 갑자기 검색이 몰린 검색어). 구글이 한 번에 10개씩만 주므로 하루 여러 번 받아 최근 7일치를 쌓습니다. ' +
        "검색량은 구글이 보여 주는 대략값(이상), 시각은 급등이 시작된 때. 일본어·영어는 한국어 번역(기계 번역)을 붙이고 원문은 작게. 누르면 구글 검색이 새 탭으로 열립니다.</div>";
    } else {
      h += seg("mk", MKS) + seg("cat", CATS) + '<input type="search" id="tb-q" placeholder="검색어 · 키워드 · 기업" value="' + esc(rs.q) + '"></div>';
      var ok = function (x) {
        if (rs.mk !== "all" && x.mk !== rs.mk) return false;
        if (rs.cat !== "all" && x.cat !== rs.cat) return false;
        return !q || [x.q || "", x.ko || "", x.label, x.kw, x.co, x.tk].join(" ").toLowerCase().indexOf(q) >= 0 ||
          (x.rising || []).some(function (r) { return (r[0] + " " + (r[2] || "")).toLowerCase().indexOf(q) >= 0; });
      };
      var R = (RK.rising || []).filter(ok).slice(0, 60);
      var C = (RK.cards || []).filter(function (c) { return c.rising && c.rising.length && ok(c); })
        .sort(function (a, b) { return (b.rising[0] ? b.rising[0][1] : 0) - (a.rising[0] ? a.rising[0][1] : 0); });
      h += '<h2 class="rk-h">급상승 순위 <small>보드 키워드들과 함께 검색이 가장 크게 늘어난 검색어 · 최근 3개월</small></h2>' +
        (R.length ? '<div class="rk-list rk-cols">' + R.map(function (x, i) {
          return '<div class="rk-row"><span class="rk-n">' + (i + 1) + "</span>" +
            '<a class="rk-q" href="' + gq(x.q, x.geo) + '" target="_blank" rel="noopener">' + qx(x.q, x.ko) + '<em>' + esc(x.label) + (x.co ? " · " + esc(x.co) : "") + "</em></a>" +
            '<span class="rk-v">' + rise(x.v) + "</span></div>";
        }).join("") + "</div>" : '<div class="tb-empty">관련 검색어 자료를 모으는 중입니다. 키워드가 많아 며칠에 걸쳐 채워집니다(받은 키워드 ' + (RK.rel_n || 0) + "/" + (RK.kw_n || 0) + ").</div>") +
        (C.length ? '<h2 class="rk-h">키워드별 급상승 관련 검색어 <small>' + C.length + "개 키워드</small></h2>" +
          '<div class="tb-grid rk-grid">' + C.map(function (c) {
            return '<article class="tc"><a class="tc-kw" href="' + gq(c.kw, c.geo) + '" target="_blank" rel="noopener">' + esc(c.label) + "</a>" +
              (c.co ? '<button class="tc-co" data-rco="' + esc(c.co) + '">' + esc(c.co) + "</button>" : "") +
              '<ol class="rk-ol">' + c.rising.slice(0, 6).map(function (r) {
                return '<li><a href="' + gq(r[0], c.geo) + '" target="_blank" rel="noopener">' + qx(r[0], r[2]) + "</a>" + rise(r[1]) + "</li>";
              }).join("") + "</ol></article>";
          }).join("") + "</div>" : "");
      h += '<div class="tb-note"><b>급상승 관련 검색어</b> = 구글 트렌드가 키워드마다 보여 주는 「관련 검색어 · 급상승」(최근 3개월, 그 나라). 숫자는 직전 기간 대비 검색 증가율이고, 5,000% 이상은 구글이 <b>급증</b>으로 표시합니다. ' +
        "새 상품·새 IP·이벤트가 먼저 잡힙니다. 키워드마다 7일에 한 번 다시 받습니다(받은 키워드 " + (RK.rel_n || 0) + "/" + (RK.kw_n || 0) + "). 일본어·영어는 기계 번역을 붙였습니다.</div>";
    }
    app.innerHTML = h;
    app.querySelectorAll("[data-rtab]").forEach(function (b) { b.onclick = function () { rs.tab = b.dataset.rtab; rs.q = ""; drawRank(); }; });
    app.querySelectorAll("[data-rgeo]").forEach(function (b) { b.onclick = function () { rs.geo = b.dataset.rgeo; drawRank(); }; });
    app.querySelectorAll("[data-rmk]").forEach(function (b) { b.onclick = function () { rs.mk = b.dataset.rmk; drawRank(); }; });
    app.querySelectorAll("[data-rcat]").forEach(function (b) { b.onclick = function () { rs.cat = b.dataset.rcat; drawRank(); }; });
    app.querySelectorAll("[data-rco]").forEach(function (b) { b.onclick = function () { rs.q = b.dataset.rco; drawRank(); }; });
    var qi = app.querySelector("#tb-q"), tm;
    if (qi) qi.oninput = function () { clearTimeout(tm); tm = setTimeout(function () { rs.q = qi.value.trim(); drawRank(); var q2 = app.querySelector("#tb-q"); q2.focus(); q2.setSelectionRange(q2.value.length, q2.value.length); }, 200); };
  }

  fetch("data/trends/board.json?t=" + Date.now(), { cache: "no-cache" }).then(function (r) { if (!r.ok) throw 0; return r.json(); }).then(function (D) {
    var all = D.items || [];
    function draw() {
      if (location.hash === "#rank") return drawRank();
      keep();
      var F = favs(), q = st.q.toLowerCase();
      var L = all.filter(function (x) {
        if (st.cat !== "all" && x.cat !== st.cat) return false;
        if (st.mk !== "all" && x.mk !== st.mk) return false;
        if (st.fav && F.indexOf(x.k) < 0) return false;
        return !q || x.kw.toLowerCase().indexOf(q) >= 0 || String(x.label || "").toLowerCase().indexOf(q) >= 0 || String(x.co || "").toLowerCase().indexOf(q) >= 0 || String(x.tk).toLowerCase().indexOf(q) >= 0;
      });
      var key = st.sort;
      L.sort(function (a, b) { var va = a[key], vb = b[key]; if (va == null) va = -1e9; if (vb == null) vb = -1e9; return vb - va; });
      var seg = function (k, arr) { return '<div class="tb-seg">' + arr.map(function (o) { return '<button data-' + k + '="' + o[0] + '"' + (st[k] === o[0] ? ' aria-pressed="true"' : "") + ">" + o[1] + "</button>"; }).join("") + "</div>"; };
      var hot = all.filter(function (x) { return x.spk != null && x.spk >= 30 && x.now >= 20; }).length;
      var h = '<div class="tb-head"><div><div class="kicker">검색 트렌드</div><h1>소비재 검색 트렌드</h1>' +
        '<div class="tb-sub">브랜드·상품 ' + all.length + "개 키워드의 구글 검색 관심도 · 최근 4주 급등 " + hot + "개 · 갱신 " + esc(D.updated || "") + "</div></div>" +
        '<a class="tb-go" href="#rank">구글 선정 순위<small>지금 뜨는 검색어 · 급상승 관련 검색어</small><span>›</span></a></div>' +
        '<div class="tb-bar">' + seg("cat", CATS) + seg("mk", MKS) +
        '<input type="search" id="tb-q" placeholder="키워드 · 기업 · 티커 검색" value="' + esc(st.q) + '">' +
        '<button class="tb-fav' + (st.fav ? " on" : "") + '" id="tb-fav">♥ 관심 ' + F.length + "</button>" +
        '<span class="tb-sp"></span>' + seg("sort", SORTS) + "</div>" +
        '<div class="tb-grid">' + (L.length ? L.map(function (x) {
          var on = F.indexOf(x.k) >= 0, link = stockLink(x), main = x[st.sort === "now" ? "spk" : st.sort];
          return '<article class="tc">' +
            '<button class="tc-h' + (on ? " on" : "") + '" data-k="' + esc(x.k) + '" title="관심 표시">' + (on ? "♥" : "♡") + "</button>" +
            '<a class="tc-kw" href="' + gUrl(x) + '" target="_blank" rel="noopener" title="구글 트렌드에서 보기 · 검색어: ' + esc(x.kw) + '">' + esc(x.label || x.kw) + "</a>" +
            (x.co ? '<button class="tc-co" data-co="' + esc(x.co) + '" title="이 기업 키워드만 보기">' + esc(x.co) + "</button>" : "") +
            '<div class="tc-m">' + (link ? '<a class="tc-tk" href="' + link + '" target="_blank" rel="noopener" title="새 탭에서 재무제표·차트">' + esc(x.tk) + "</a>" : '<span class="tc-tk">' + esc(x.tk) + "</span>") +
            '<span class="tc-geo">' + esc(GEO[x.geo] != null ? GEO[x.geo] : x.geo) + "</span>" +
            '<b class="' + cls(x.yoy) + '" title="최근 4주 평균 ÷ 1년 전 같은 4주">전년 ' + pct(x.yoy) + "</b>" +
            '<b class="' + cls(x.spk) + '" title="최근 4주 평균 ÷ 그 앞 12주">급등 ' + pct(x.spk) + "</b></div>" +
            '<div class="tc-now">현재 ' + (x.now != null ? Math.round(x.now) : "—") + "<small>/100</small></div>" +
            '<div class="tc-sp">' + spark(x.pts || [], x.partial) + "</div></article>";
        }).join("") : '<div class="tb-empty">조건에 맞는 키워드가 없습니다.</div>') + "</div>" +
        '<div class="tb-note">구글 트렌드 · 최근 2년 주간(카드 차트), 키워드마다 최근 5년 최댓값을 100으로 둔 상대값이라 <b>키워드끼리 크기 비교는 안 되고 각자의 흐름만</b> 봅니다. ' +
        "<b>급등</b> = 최근 4주 평균 ÷ 그 앞 12주 평균, <b>전년</b> = 최근 4주 평균 ÷ 1년 전 같은 4주. 집계 중인 이번 주는 계산에서 빼고 차트에 점선으로 표시, 세로 점선은 1년 전 위치. " +
        "키워드를 누르면 구글 트렌드 원본, 아래 기업 이름을 누르면 그 기업 키워드만, 티커를 누르면 재무제표·차트가 새 탭으로 열립니다. 매주 월요일 아침 갱신.</div>";
      app.innerHTML = h;
      app.querySelectorAll("[data-cat]").forEach(function (b) { b.onclick = function () { st.cat = b.dataset.cat; draw(); }; });
      app.querySelectorAll("[data-mk]").forEach(function (b) { b.onclick = function () { st.mk = b.dataset.mk; draw(); }; });
      app.querySelectorAll("[data-sort]").forEach(function (b) { b.onclick = function () { st.sort = b.dataset.sort; draw(); }; });
      app.querySelectorAll(".tc-co").forEach(function (b) { b.onclick = function () { st.q = b.dataset.co; draw(); }; });
      app.querySelector("#tb-fav").onclick = function () { st.fav = !st.fav; draw(); };
      app.querySelectorAll(".tc-h").forEach(function (b) { b.onclick = function () { var a = favs(), i = a.indexOf(b.dataset.k); if (i >= 0) a.splice(i, 1); else a.push(b.dataset.k); setFavs(a); draw(); }; });
      var qi = app.querySelector("#tb-q"), tm;
      qi.oninput = function () { clearTimeout(tm); tm = setTimeout(function () { st.q = qi.value.trim(); draw(); var q2 = app.querySelector("#tb-q"); q2.focus(); q2.setSelectionRange(q2.value.length, q2.value.length); }, 200); };
    }
    window.addEventListener("hashchange", function () { draw(); window.scrollTo(0, 0); });
    draw();
  }).catch(function () { app.innerHTML = '<div class="tb-empty">검색 트렌드 자료를 불러오지 못했습니다.</div>'; });
})();
