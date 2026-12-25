/* 더쿠(THECOO, 4255) 워크벤치 — data/thecoo.json 을 읽어 주가 위에 팬 지표(팬클럽 회원번호·앱 매출 순위·검색량·회사 분기 숫자)를 겹쳐 본다.
   팬이 돈을 쓰기까지의 순서(관심 → 팬클럽 가입 → +KIRARI 결제 → 스크래치 → 회사 숫자)대로 추적한다. 수집: fetch_thecoo.py(.github/workflows/thecoo.yml).
   baycurrent.js 와 같은 틀이고 스타일은 ryohin.css(rk-*)·baycurrent.css(bc-*)를 같이 쓴다. 빈 값은 0으로 채우지 않는다. */
(function () {
  "use strict";
  var host = document.getElementById("thecoo-workspace");
  if (!host) return;
  var KEY = "vantage-thecoo-bench-v1", MAX = 5;
  var PRICE_COLOR = "#5b8def";
  var PALETTE = ["#e8833a", "#1f9a72", "#9b6bd6", "#d4507a", "#c9a227", "#3aa7c9"];
  var RANGES = [["1Y", 1], ["2Y", 2], ["3Y", 3], ["5Y", 5], ["ALL", 0]];
  var DEFAULT_SEL = ["mem_milk", "mem_bt8", "co_fans"];
  var esc = function (v) { return String(v == null ? "" : v).replace(/[&<>"']/g, function (ch) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]; }); };
  var safeURL = function (v) { try { var u = new URL(v); return ["https:", "http:"].indexOf(u.protocol) >= 0 ? u.href : ""; } catch (e) { return ""; } };
  var finite = function (v) { return typeof v === "number" && isFinite(v); };
  var ts = function (d) { return Date.parse(d + "T00:00:00Z"); };
  var saved = {}; try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) {}
  var state = {
    selected: Array.isArray(saved.selected) ? saved.selected.filter(function (x) { return typeof x === "string"; }).slice(0, MAX) : DEFAULT_SEL.slice(),
    range: RANGES.some(function (r) { return r[0] === saved.range; }) ? saved.range : "1Y",
    mode: saved.mode === "normalized" ? "normalized" : "units",
    open: Array.isArray(saved.open) ? saved.open : ["company", "pension"],
    picker: saved.picker === true
  };
  var DATA = null, BY = {}, active = false, loading = false, error = "", renderId = 0;
  function store() { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} }
  function good(pts) { return (pts || []).filter(function (p) { return p && /^\d{4}-\d{2}-\d{2}$/.test(p.date) && finite(p.value); }); }
  function colorOf(id) { var i = state.selected.indexOf(id); return i >= 0 ? PALETTE[i % PALETTE.length] : "#8a97ab"; }
  function fmt(v, unit) {
    if (!finite(v)) return "—";
    var s = v.toLocaleString("ko-KR", {minimumFractionDigits: 0, maximumFractionDigits: Math.abs(v) >= 100 ? 0 : 1});
    return unit === "%" ? s + "%" : unit === "엔" ? s + "엔" : unit === "위" ? s + "위" : unit === "만 번" ? s + "만 번" : unit === "만 명" ? s + "만 명" : unit === "억엔" ? s + "억엔" : s;
  }
  function selected() { return state.selected.filter(function (id) { return BY[id]; }); }
  function toggle(id) {
    var i = state.selected.indexOf(id);
    if (i >= 0) state.selected.splice(i, 1);
    else { if (state.selected.length >= MAX) { toast("한 번에 " + MAX + "개까지 겹쳐 볼 수 있어요. 하나를 빼고 고르세요."); return; } state.selected.push(id); }
    store(); render();
  }
  function toast(msg) {
    var old = document.querySelector(".fm-toast"); if (old) old.remove();
    var el = document.createElement("div"); el.className = "fm-toast"; el.setAttribute("role", "status"); el.textContent = msg;
    document.body.appendChild(el); setTimeout(function () { el.remove(); }, 3500);
  }
  function lastOf(s) { var p = good(s.points); return p[p.length - 1]; }

  /* ── 지표 고르기 ── */
  function metricRow(s) {
    var on = state.selected.indexOf(s.id) >= 0, last = lastOf(s);
    return '<label class="fm-metric rk-metric"><input type="checkbox" data-tc-toggle="' + esc(s.id) + '"' + (on ? " checked" : "") + '><i class="fm-metric-color" style="--series-color:' + esc(on ? colorOf(s.id) : "#9aa8bd") + '"></i>' +
      '<span class="fm-metric-info">' + esc(s.label) + "<small>" + esc(s.source + (last ? " · " + last.date.slice(0, 7) : "") + (good(s.points).length === 1 ? " · 기록 1개" : "")) + '</small></span><span class="fm-metric-value">' + esc(last ? fmt(last.value, s.unit) : "—") + "</span></label>";
  }
  function selectorBlock(g) {
    var list = DATA.series.filter(function (s) { return s.group === g.id && good(s.points).length; });
    if (!list.length) return "";
    var count = list.filter(function (s) { return state.selected.indexOf(s.id) >= 0; }).length;
    var chev = '<svg class="fm-chevron" viewBox="0 0 20 20" aria-hidden="true"><path d="m4 7 6 6 6-6" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>';
    return '<details class="fm-selector" data-tc-group="' + esc(g.id) + '"' + (state.open.indexOf(g.id) >= 0 ? " open" : "") + "><summary><div><b>" + esc(g.label) + "</b><small>" + list.length + "개" + (count ? " / " + count + "개 표시 중" : "") + "</small></div>" + chev +
      '</summary><div class="fm-options">' + list.map(metricRow).join("") + "</div></details>";
  }

  /* ── 차트 ── */
  function drawChart() {
    var box = document.getElementById("tc-chart"), legend = document.getElementById("tc-legend");
    if (!box) return;
    var sel = selected(), allPrice = good((DATA.price || {}).points);
    if (allPrice.length < 2) { box.innerHTML = '<div class="fm-chart-empty">주가 데이터가 없습니다.</div>'; return; }
    var pEnd = ts(allPrice[allPrice.length - 1].date), r = RANGES.filter(function (x) { return x[0] === state.range; })[0];
    var t0 = r && r[1] ? pEnd - r[1] * 365.25 * 864e5 : ts(allPrice[0].date);
    // 전망 점이 주가 끝보다 뒤에 있으면 축을 그만큼(최대 120일) 늘린다
    var t1 = pEnd;
    sel.forEach(function (id) { good(BY[id].points).forEach(function (p) { var t = ts(p.date); if (t > t1 && t <= pEnd + 120 * 864e5) t1 = t; }); });
    if (t1 > pEnd) t1 += 10 * 864e5;
    var price = allPrice.filter(function (p) { return ts(p.date) >= t0; });
    // 단위가 같은 지표는 축 하나를 같이 쓴다
    var units = [];
    sel.forEach(function (id) { var u = BY[id].unit; if (units.indexOf(u) < 0) units.push(u); });
    var axesR = state.mode === "normalized" ? 1 : Math.min(2, units.length);
    var W = Math.max(320, box.clientWidth || 900), H = 400, padL = 58, padR = 18 + axesR * 58, padT = 30, padB = 30, iw = W - padL - padR, ih = H - padT - padB;
    var sx = function (t) { return padL + (t - t0) / (t1 - t0 || 1) * iw; };
    var pv = price.map(function (p) { return p.value; }), pmin = Math.min.apply(null, pv), pmax = Math.max.apply(null, pv), ppad = (pmax - pmin) * 0.06 || 1;
    pmin -= ppad; pmax += ppad;
    var sy = function (v) { return padT + (1 - (v - pmin) / (pmax - pmin)) * ih; };
    var inView = function (s) { return good(s.points).filter(function (p) { var t = ts(p.date); return t >= t0 - 100 * 864e5 && t <= t1 + 5 * 864e5; }); };
    var scale = {};
    units.forEach(function (u) {
      var vals = [];
      sel.forEach(function (id) { if (BY[id].unit === u) inView(BY[id]).forEach(function (p) { vals.push(p.value); if (p.range) vals.push(p.range[0], p.range[1]); }); });
      if (!vals.length) return;
      var lo = Math.min.apply(null, vals), hi = Math.max.apply(null, vals), pad = (hi - lo) * 0.08 || Math.abs(hi) * 0.05 || 1;
      scale[u] = {lo: lo >= 0 ? Math.max(0, lo - pad) : lo - pad, hi: hi + pad};
    });
    var svg = '<svg viewBox="0 0 ' + W + " " + H + '" width="' + W + '" height="' + H + '" role="img" aria-label="더쿠 주가와 팬 지표">';
    for (var i = 0; i <= 4; i++) {
      var v = pmin + (pmax - pmin) * i / 4, y = sy(v);
      svg += '<line x1="' + padL + '" x2="' + (W - padR) + '" y1="' + y + '" y2="' + y + '" stroke="rgba(110,130,165,.18)"/><text x="' + (padL - 8) + '" y="' + (y + 3) + '" text-anchor="end">' + Math.round(v).toLocaleString("ko-KR") + "</text>";
    }
    svg += '<text x="' + (padL - 8) + '" y="' + (padT - 15) + '" text-anchor="end">엔</text>';
    var span = (t1 - t0) / 864e5, stepM = (span > 1500 ? 12 : span > 700 ? 6 : 3) * (iw < 420 && span <= 1500 ? 2 : 1), d0 = new Date(t0);
    for (var m = new Date(Date.UTC(d0.getUTCFullYear(), d0.getUTCMonth() + 1, 1)); m.getTime() <= t1; m.setUTCMonth(m.getUTCMonth() + 1)) {
      if (m.getUTCMonth() % stepM) continue;
      svg += '<text x="' + sx(m.getTime()) + '" y="' + (H - 8) + '" text-anchor="middle">' + m.getUTCFullYear() + "." + String(m.getUTCMonth() + 1).padStart(2, "0") + "</text>";
    }
    // 실적 발표일(회사가 숫자를 발표한 날) — 회사 공시 지표를 골랐을 때만 옅은 세로선
    if (sel.some(function (id) { return BY[id].group === "company"; })) {
      (DATA.quarters || []).forEach(function (h) { if (!h.announced) return; var t = ts(h.announced); if (t < t0 || t > t1) return; var x = sx(t).toFixed(1); svg += '<line x1="' + x + '" x2="' + x + '" y1="' + padT + '" y2="' + (padT + ih) + '" stroke="rgba(150,160,180,.35)" stroke-dasharray="2 4"/>'; });
    }
    if (pEnd < t1) { var xe = sx(pEnd).toFixed(1); svg += '<rect x="' + xe + '" y="' + padT + '" width="' + (sx(t1) - sx(pEnd)).toFixed(1) + '" height="' + ih + '" fill="rgba(150,160,180,.07)"/>'; }
    var ppath = price.map(function (p, i) { return (i ? "L" : "M") + sx(ts(p.date)).toFixed(1) + " " + sy(p.value).toFixed(1); }).join("");
    svg += '<path d="' + ppath + "L" + sx(pEnd).toFixed(1) + " " + (padT + ih) + "L" + sx(ts(price[0].date)).toFixed(1) + " " + (padT + ih) + 'Z" fill="rgba(91,141,239,.08)"/>';
    svg += '<path class="fm-series-path fm-price-path" d="' + ppath + '" fill="none" stroke="' + PRICE_COLOR + '" stroke-width="1.6" stroke-linejoin="round"/>';
    svg += '<clipPath id="tc-clip"><rect x="' + padL + '" y="0" width="' + (iw + 6) + '" height="' + H + '"/></clipPath><g clip-path="url(#tc-clip)">';
    var drawn = [];
    sel.forEach(function (id) {
      var s = BY[id], pts = inView(s), col = colorOf(id);
      if (!pts.length) { drawn.push({s: s, pts: []}); return; }
      var lo, hi;
      if (state.mode === "normalized") {
        var vals = pts.map(function (p) { return p.value; }); lo = Math.min.apply(null, vals); hi = Math.max.apply(null, vals);
        var r0 = hi - lo || 1, base = lo; pts = pts.map(function (p) { return {date: p.date, value: hi === lo ? 50 : (p.value - base) / r0 * 100, raw: p.value, announced: p.announced}; }); lo = 0; hi = 100;
      } else { lo = scale[s.unit].lo; hi = scale[s.unit].hi; }
      var inv = s.unit === "위"; // 순위는 1위가 위로 가게 뒤집는다
      var yy = function (v) { var f = (v - lo) / (hi - lo); return padT + (inv ? f : 1 - f) * ih; };
      var isGuide = s.group === "guidance";
      if (isGuide && s.link && BY[s.link] && state.mode === "units") {
        // 전망: 연결된 실제 지표의 마지막 점에서 점선으로 잇고, 범위가 있으면 세로 막대
        var lastA = good(BY[s.link].points).slice(-1)[0];
        pts.forEach(function (p) {
          if (lastA && ts(lastA.date) < ts(p.date)) svg += '<line x1="' + sx(ts(lastA.date)).toFixed(1) + '" y1="' + yy(lastA.value).toFixed(1) + '" x2="' + sx(ts(p.date)).toFixed(1) + '" y2="' + yy(p.value).toFixed(1) + '" stroke="' + col + '" stroke-width="2" stroke-dasharray="5 4"/>';
          var src = good(s.points).filter(function (q) { return q.date === p.date; })[0];
          if (src && src.range) svg += '<line x1="' + sx(ts(p.date)).toFixed(1) + '" x2="' + sx(ts(p.date)).toFixed(1) + '" y1="' + yy(src.range[0]).toFixed(1) + '" y2="' + yy(src.range[1]).toFixed(1) + '" stroke="' + col + '" stroke-width="5" stroke-opacity=".45" stroke-linecap="round"/>';
        });
      } else if (pts.length > 1) {
        var path = pts.map(function (p, i) { return (i ? "L" : "M") + sx(ts(p.date)).toFixed(1) + " " + yy(p.value).toFixed(1); }).join("");
        svg += '<path class="fm-series-path" d="' + path + '" fill="none" stroke="' + col + '" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"' + (isGuide ? ' stroke-dasharray="5 4"' : "") + "/>";
      }
      if (pts.length <= 80) pts.forEach(function (p) { svg += '<circle cx="' + sx(ts(p.date)).toFixed(1) + '" cy="' + yy(p.value).toFixed(1) + '" r="' + (pts.length === 1 ? 4.2 : 2.8) + '" fill="' + (isGuide ? "none" : col) + '" stroke="' + col + '" stroke-width="' + (isGuide ? 2 : 0) + '"/>'; });
      drawn.push({s: s, pts: pts, yy: yy, col: col});
    });
    svg += "</g>";
    // 오른쪽 축: 실제 단위면 단위별(앞의 2개), 흐름 비교면 0–100 하나
    if (state.mode === "normalized") {
      var axn = W - padR + 10;
      for (var j = 0; j <= 4; j++) svg += '<text x="' + axn + '" y="' + (padT + (1 - j / 4) * ih + 3) + '" style="fill:#566987">' + (j * 25) + "</text>";
      svg += '<text x="' + axn + '" y="' + (padT - 15) + '" style="fill:#566987">0–100</text>';
    } else {
      units.slice(0, 2).forEach(function (u, k) {
        var sc = scale[u]; if (!sc) return;
        var firstId = sel.filter(function (id) { return BY[id].unit === u; })[0], col = units.length > 1 || sel.length === 1 ? colorOf(firstId) : "#566987", ax = W - padR + 10 + k * 58;
        for (var j2 = 0; j2 <= 4; j2++) { var vv = sc.lo + (sc.hi - sc.lo) * j2 / 4; svg += '<text x="' + ax + '" y="' + (padT + (u === "위" ? j2 / 4 : 1 - j2 / 4) * ih + 3) + '" style="fill:' + col + '">' + (u === "위" ? Math.max(1, Math.round(vv)) : sc.hi - sc.lo < 8 ? vv.toFixed(1) : Math.round(vv)).toLocaleString("ko-KR") + "</text>"; }
        svg += '<text x="' + ax + '" y="' + (padT - 15) + '" style="fill:' + col + '">' + esc(u) + "</text>";
      });
    }
    svg += '<line id="tc-cross" x1="0" x2="0" y1="' + padT + '" y2="' + (padT + ih) + '" stroke="#6f7f99" stroke-dasharray="3 3" visibility="hidden"/></svg>';
    box.innerHTML = svg + '<div class="rk-tip" id="tc-tip" hidden></div>';
    legend.innerHTML = '<button type="button" disabled><i style="--series-color:' + PRICE_COLOR + '"></i>더쿠 주가<small>기본</small></button>' +
      drawn.map(function (d) { return '<button type="button" data-tc-remove="' + esc(d.s.id) + '"><i style="--series-color:' + colorOf(d.s.id) + '"></i>' + esc(d.s.label) + "<small>" + (d.pts.length ? d.pts.length + "개 점" : "이 기간 자료 없음") + " · ×</small></button>"; }).join("");
    legend.querySelectorAll("[data-tc-remove]").forEach(function (b) { b.onclick = function () { toggle(b.dataset.tcRemove); }; });
    var svgEl = box.querySelector("svg"), tip = document.getElementById("tc-tip"), cross = document.getElementById("tc-cross");
    var near = function (pts, t, maxDays) { var best = null, bd = Infinity; pts.forEach(function (p) { var d = Math.abs(ts(p.date) - t); if (d < bd) { bd = d; best = p; } }); return bd <= maxDays * 864e5 ? best : null; };
    svgEl.addEventListener("mousemove", function (e) {
      var rc = svgEl.getBoundingClientRect(), x = (e.clientX - rc.left) * W / rc.width;
      if (x < padL || x > W - padR) { tip.hidden = true; cross.setAttribute("visibility", "hidden"); return; }
      var t = t0 + (x - padL) / iw * (t1 - t0), pp = near(price, t, 7);
      cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible");
      var html = "<b>" + (pp ? pp.date : new Date(t).toISOString().slice(0, 10)) + "</b><span><i style=\"--series-color:" + PRICE_COLOR + "\"></i>주가 " + (pp ? fmt(pp.value, "엔") : "—") + "</span>";
      drawn.forEach(function (d) {
        var q = near(d.pts, t, d.s.quarterly ? 50 : 20); if (!q) return;
        var src = good(d.s.points).filter(function (z) { return z.date === q.date; })[0] || {};
        html += "<span><i style=\"--series-color:" + d.col + "\"></i>" + esc(d.s.label) + " " + esc(src.text || fmt(q.raw != null ? q.raw : q.value, d.s.unit)) + " <small>" + q.date + (src.announced ? " · 발표 " + src.announced : "") + "</small></span>";
      });
      tip.innerHTML = html; tip.hidden = false;
      var left = (e.clientX - rc.left) + 14; if (left > rc.width - 280) left = (e.clientX - rc.left) - 290;
      tip.style.left = left + "px"; tip.style.top = Math.max(0, e.clientY - rc.top - 20) + "px";
    });
    svgEl.addEventListener("mouseleave", function () { tip.hidden = true; cross.setAttribute("visibility", "hidden"); });
  }

  /* ── 표 ── */
  function n(v, d) { return finite(v) ? v.toLocaleString("ko-KR", {minimumFractionDigits: d || 0, maximumFractionDigits: d || 0}) : "—"; }
  function sign(v, d) { return finite(v) ? (v >= 0 ? "+" : "−") + n(Math.abs(v), d) : "—"; }
  function link(u, t) { u = safeURL(u || ""); return u ? '<a href="' + esc(u) + '" target="_blank" rel="noopener">' + esc(t) + "</a>" : esc(t); }
  function heading(t, sub) { return '<div class="fm-history-heading"><b>' + esc(t) + "</b><span>" + esc(sub) + "</span></div>"; }
  // 기간을 가로(왼쪽→오른쪽 = 과거→최근)로 놓는 표. cols: [{head, sub, cls}], rows: [{label, cells:[html], cls}]
  function wideTable(cols, rows, id) {
    return '<div class="fm-table-wrap rk-wrap bc-wide-wrap" id="' + id + '"><table class="fm-table bc-wide"><thead><tr><th>구분</th>' +
      cols.map(function (c) { return '<th class="' + (c.cls || "") + '">' + esc(c.head) + (c.sub ? "<small>" + esc(c.sub) + "</small>" : "") + "</th>"; }).join("") + "</tr></thead><tbody>" +
      rows.map(function (r) { return '<tr class="' + (r.cls || "") + '"><td>' + esc(r.label) + "</td>" + r.cells.map(function (c, i) { return '<td class="' + (cols[i].cls || "") + '">' + c + "</td>"; }).join("") + "</tr>"; }).join("") + "</tbody></table></div>";
  }
  function scrollRight() { host.querySelectorAll(".bc-wide-wrap").forEach(function (w) { w.scrollLeft = w.scrollWidth; }); }
  function latestText(id) {
    var s = BY[id]; if (!s) return "";
    var p = lastOf(s); if (!p) return "";
    var nm = s.label.replace(/ 팬클럽 회원번호| 매출 순위|구글 트렌드 |\(계산\)/g, "");
    return nm + " " + (p.text || fmt(p.value, s.unit)) + (s.group === "rank" && s.checked && s.now == null ? " (오늘 100위 밖)" : "");
  }
  function trackTable() {
    return heading("무엇을 왜 추적하나", "팬이 돈을 쓰기까지의 순서대로 · 위로 갈수록 먼저 움직인다") + '<div class="fm-table-wrap rk-wrap"><table class="fm-table rk-table tc-track"><thead><tr><th>단계</th><th>지표</th><th>왜 보나</th><th>최근 값</th><th>주의</th><th>갱신</th></tr></thead><tbody>' +
      (DATA.tracks || []).map(function (t) {
        var v = t.ids.map(latestText).filter(Boolean); if (t.step.indexOf("4") === 0) v = [((DATA.scratch || []).slice(-1)[0] || {}).date + " 기록"];
        return '<tr><td class="rk-name">' + esc(t.step) + "</td><td>" + esc(t.what) + "</td><td>" + esc(t.why) + "</td><td>" + v.map(esc).join("<br>") + "</td><td>" + esc(t.caveat) + "</td><td>" + esc(t.cadence) + "</td></tr>";
      }).join("") + "</tbody></table></div>";
  }
  function memberTable() {
    return ["mem_milk", "mem_bt8"].map(function (id) {
      var s = BY[id]; if (!s) return ""; var p = good(s.points);
      return heading(s.label, "공개 글에 나온 가입 번호 · " + s.note) + wideTable(p.map(function (x) { return {head: x.date.slice(2, 7).replace("-", "."), sub: x.date.slice(5)}; }),
        [{label: "번호", cls: "bc-strong", cells: p.map(function (x) { return esc(x.text || n(x.value)); })}], "tc-" + id);
    }).join("");
  }
  function quarterTable() {
    var q = DATA.quarters || [], g = DATA.guidance || {}, cols = q.map(function (r) { return {head: r.q, sub: "발표 " + r.announced.slice(2)}; }).concat([{head: "26.4Q", sub: "회사 전망에서 계산", cls: "bc-guide"}]);
    var row = function (label, k, d, cls, last) { return {label: label, cls: cls, cells: q.map(function (r) { return finite(r[k]) && r[k] < 0 ? "(" + n(-r[k], d) + ")" : n(r[k], d); }).concat([last || "—"])}; };
    var add = function (label, k) { return {label: label, cells: q.map(function (r, i) { return i ? sign(r[k] - q[i - 1][k], 1) : "—"; }).concat(["—"])}; };
    return heading("회사 분기 숫자", "결산설명자료 · 전용 앱 비중은 설명자료 그래프에서 읽은 값(±1%p), 팬 수로 곱해 계산") + wideTable(cols, [
      row("유료 팬 수(만 명)", "fans", 1, "bc-strong"), add("직전 분기 대비", "fans"),
      row("전용 앱 팬 비중(%)", "app_share", 1), row("전용 앱 팬(만 명)", "app_fans", 1, "bc-strong"), add("직전 분기 대비", "app_fans"),
      row("팬니콘 본체 팬(만 명)", "own_fans", 1), row("유통총액(억엔)", "gmv", 1, "bc-strong"), row("팬당 유통총액(엔)", "gmv_per_fan", 0),
      row("매출(억엔)", "sales", 1, "bc-strong", n(g.q4_sales, 1)), row("영업이익(억엔)", "op", 2, "bc-strong", n(g.q4_op, 2)), row("매출총이익률(%)", "gpm", 1)], "tc-q-table");
  }
  function eventTable() {
    var today = new Date(Date.now() + 9 * 36e5).toISOString().slice(0, 10);
    return heading("일정과 확인할 것", "앞으로 남은 일정은 굵게") + '<div class="fm-table-wrap rk-wrap"><table class="fm-table rk-table tc-ev"><thead><tr><th>날짜</th><th>무슨 일</th><th>볼 것</th></tr></thead><tbody>' +
      (DATA.events || []).map(function (e) { var f = e.date >= today; return '<tr><td class="rk-num">' + (f ? "<b>" + esc(e.date) + "</b>" : esc(e.date)) + "</td><td>" + link(e.url, e.what) + "</td><td>" + esc(e.why) + "</td></tr>"; }).join("") + "</tbody></table></div>";
  }
  function scratchTable() {
    var rows = []; (DATA.scratch || []).forEach(function (s) { s.items.forEach(function (i) { rows.push("<tr><td class=\"rk-num\">" + esc(s.date) + "</td><td>" + esc(s.name) + "</td><td>" + esc(i[0]) + '</td><td class="rk-num">' + n(i[1]) + '개</td><td class="rk-num">약 ' + n(i[2]) + "분</td></tr>"); }); });
    return rows.length ? heading("스크래치가 다 팔린 시간", "행사 때 앱 화면을 직접 보고 기록") + '<div class="fm-table-wrap rk-wrap"><table class="fm-table rk-table"><thead><tr><th>날짜</th><th>행사</th><th>경품</th><th>수량</th><th>매진까지</th></tr></thead><tbody>' + rows.join("") + "</tbody></table></div>" : "";
  }

  function render() {
    if (!active) return;
    if (!DATA) {
      host.innerHTML = '<div class="fm-chart-empty">' + (error ? "<b>더쿠 데이터를 불러오지 못했어요.</b><p>" + esc(error) + '</p><button class="fm-add" id="tc-retry" type="button">다시 불러오기</button>' : "더쿠 주가·팬 지표를 불러오는 중입니다.") + "</div>";
      var rt = document.getElementById("tc-retry"); if (rt) rt.onclick = function () { load(true); };
      return;
    }
    var co = DATA.company || {}, ev = DATA.next_event || {}, px = good((DATA.price || {}).points), last = px[px.length - 1], prev = px[px.length - 2];
    var chg = last && prev ? (last.value / prev.value - 1) * 100 : null, q = DATA.quarters || [], q1 = q[q.length - 1] || {}, q0 = q[q.length - 5] || {};
    var kpi = function (label, val, sub) { return '<div class="bc-kpi"><small>' + esc(label) + "</small><b>" + esc(val) + "</b><span>" + esc(sub || "") + "</span></div>"; };
    var mk = function (label, id) { var p = BY[id] ? lastOf(BY[id]) : null; return kpi(label, p ? p.text || fmt(p.value, BY[id].unit) : "—", p ? p.date + " 가입자 기준" : ""); };
    var rk = BY.rk_kirari_ent, rp = rk ? lastOf(rk) : null;
    host.innerHTML =
      '<article class="fm-hero">' +
        '<div class="fm-heading"><div><div class="fm-eyebrow">' + esc((co.brand || "") + " · " + (co.market || "") + " " + (co.code || "")) + "</div><h3>" + esc(co.name || "더쿠") + "<small>" + esc((co.fy_end || "") + (ev.date ? " · 다음 결산 " + ev.date + (ev.est ? " (추정)" : "") : "")) + "</small></h3></div>" +
          '<div class="fm-quote"><strong>' + (last ? esc(fmt(last.value, "엔")) : "—") + "</strong><span>" + (last ? esc(last.date) + (finite(chg) ? ' · <b class="' + (chg >= 0 ? "rk-up" : "rk-down") + '">' + (chg >= 0 ? "+" : "") + chg.toFixed(1) + "%</b>" : "") : "") + "</span></div></div>" +
        '<div class="bc-kpis">' + mk("M!LK 팬클럽 번호", "mem_milk") + mk("초특급 팬클럽 번호", "mem_bt8") +
          kpi("+KIRARI 매출 순위 (엔터)", rk ? (rk.now == null ? "100위 밖" : fmt(rk.now, "위")) : "—", rk ? (rk.checked || (rp || {}).date) + " · 일본 아이폰" : "") +
          kpi("유료 팬 수 (회사)", n(q1.fans, 1) + "만 명", q1.q + " · 1년 전 " + n(q0.fans, 1) + "만") +
          kpi("전용 앱 팬 (계산)", n(q1.app_fans, 1) + "만 명", q1.q + " · 1년 전 " + n(q0.app_fans, 1) + "만") + "</div>" +
        '<div class="fm-head-tools"><span class="fm-status"><i></i>' + esc(String(DATA.generated_at || "—").slice(0, 16).replace("T", " ")) + " 수집 · 주가·앱 순위·검색량 매일 자동, 회원번호·스크래치·분기 숫자는 수동</span>" +
          (DATA.errors && DATA.errors.length ? '<span class="fm-divider"></span><span class="fm-status pending"><i></i>일부 소스 지연 ' + DATA.errors.length + "건 · 마지막 값 유지</span>" : "") + '<button type="button" id="tc-refresh">새 데이터 확인 ↻</button></div>' +
        '<div class="fm-toolbar"><div class="fm-segment" aria-label="차트 기간">' + RANGES.map(function (r) { return '<button type="button" data-tc-range="' + r[0] + '" class="' + (state.range === r[0] ? "on" : "") + '">' + (r[0] === "ALL" ? "전체" : r[0]) + "</button>"; }).join("") + "</div>" +
          '<label class="fm-view-options">비교 방식<select id="tc-mode"><option value="units"' + (state.mode === "units" ? " selected" : "") + '>실제 단위 · 같은 단위는 한 축</option><option value="normalized"' + (state.mode === "normalized" ? " selected" : "") + ">흐름 비교 · 0–100</option></select></label></div>" +
        '<div class="fm-chart rk-chart" id="tc-chart"></div><div class="fm-legend" id="tc-legend"></div>' +
        '<details class="bc-picker" id="tc-picker"' + (state.picker ? " open" : "") + '><summary><b>지표 고르기</b><small>' + DATA.series.filter(function (s) { return good(s.points).length; }).length + "개 중 " + selected().length + '개 표시 중 · 눌러서 ' + (state.picker ? "접기" : "펼치기") + '</small><svg class="fm-chevron" viewBox="0 0 20 20" aria-hidden="true"><path d="m4 7 6 6 6-6" fill="none" stroke="currentColor" stroke-width="1.6"/></svg></summary>' +
          '<div class="fm-selectors rk-selectors">' + (DATA.groups || []).map(selectorBlock).join("") + "</div></details>" +
        '<p class="fm-note">파란 선이 주가(왼쪽 축, 엔)입니다. 팬클럽 회원번호는 더쿠 매출이 아니라 다른 회사가 운영하는 팬클럽의 누적 가입 번호이고, 더쿠에 돈이 되는 것은 그 팬이 +KIRARI에 가입하고 결제할 때입니다. 순위 지표는 1위가 위로 가게 뒤집어 그렸습니다.</p>' +
        trackTable() + memberTable() + quarterTable() + scratchTable() + eventTable() +
        '<p class="fm-sources">출처: ' + (DATA.sources || []).map(function (s) { return link(s.url, s.name); }).join(" · ") + " · 주가 Yahoo Finance · 순위 애플 앱스토어 · 검색량 구글 트렌드. 회원번호는 팬이 공개 글로 밝힌 가입 번호에서 숫자만 옮겼습니다. 수집 fetch_thecoo.py, 수동 자료 data_sources/thecoo_manual.json</p>" +
      "</article>";
    host.querySelectorAll("[data-tc-toggle]").forEach(function (c) { c.onchange = function () { toggle(c.dataset.tcToggle); }; });
    host.querySelectorAll("[data-tc-range]").forEach(function (b) { b.onclick = function () { state.range = b.dataset.tcRange; store(); render(); }; });
    host.querySelectorAll("details[data-tc-group]").forEach(function (d) { d.ontoggle = function () { var g = d.dataset.tcGroup, i = state.open.indexOf(g); if (d.open && i < 0) state.open.push(g); if (!d.open && i >= 0) state.open.splice(i, 1); store(); }; });
    var pk = document.getElementById("tc-picker"); if (pk) pk.ontoggle = function () { state.picker = pk.open; store(); var sm = pk.querySelector("summary small"); if (sm) sm.textContent = sm.textContent.replace(/눌러서 (접기|펼치기)/, "눌러서 " + (pk.open ? "접기" : "펼치기")); };
    var mode = document.getElementById("tc-mode"); if (mode) mode.onchange = function () { state.mode = mode.value; store(); render(); };
    var b = document.getElementById("tc-refresh"); if (b) b.onclick = function () { load(true); };
    drawChart();
    scrollRight(); requestAnimationFrame(scrollRight); setTimeout(scrollRight, 400);
  }
  function load(manual) {
    if (loading) return; loading = true;
    var get = window.vantageJSON ? function (p) { return window.vantageJSON(p, manual); } : function (p) { return fetch(p, {cache: "no-cache"}).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }); };
    get("data/thecoo.json").then(function (d) {
      if (!d || !Array.isArray(d.series)) throw new Error("파일 형식 불일치");
      DATA = d; BY = {}; d.series.forEach(function (s) { BY[s.id] = s; }); error = "";
      if (manual) toast("서버에 저장된 최신 데이터를 불러왔어요.");
    }, function (e) { error = "data/thecoo.json 수신 실패 (" + e.message + ")"; }).then(function () { loading = false; render(); });
  }
  document.addEventListener("vantage-company-change", function (e) {
    active = !!(e.detail && e.detail.company === "더쿠"); host.hidden = !active;
    if (active) { render(); if (!DATA) load(false); }
  });
  window.addEventListener("resize", function () { cancelAnimationFrame(renderId); renderId = requestAnimationFrame(function () { if (active && DATA) drawChart(); }); });
})();
