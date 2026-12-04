/* 일본 기업 스크리너 안의 「테마 스캔」 칸.
   매일 09:40(평일) 예약 작업이 docs/theme-scan/YYYY-MM-DD.html 과 index.json 을 올린다.
   미국(전 거래일)·한국·일본(장중 09:40) 거래대금 상위 200 중 +5% 이상 종목을 산업 테마로 묶은 페이지를 iframe 으로 보여 준다. */
(function () {
  "use strict";
  var btn = document.querySelector('#useg button[data-view="scan"]');
  var box = document.getElementById("themescan");
  if (!btn || !box) return;
  var frame = document.getElementById("ts-frame");
  var sel = document.getElementById("ts-date");
  var info = document.getElementById("ts-info");
  var loaded = false;

  function setHidden(on) { document.body.classList.toggle("ts-on", on); }
  function load(d) {
    frame.src = "theme-scan/" + d + ".html?embed=1&theme=dark";
    var a = document.getElementById("ts-open");
    if (a) a.href = "theme-scan/" + d + ".html";
  }
  function fill() {
    if (loaded) return;
    loaded = true;
    fetch("theme-scan/index.json?v=" + Date.now()).then(function (r) { return r.ok ? r.json() : Promise.reject(r.status); }).then(function (ix) {
      var list = (ix.days || []).slice().sort(function (a, b) { return a.date < b.date ? 1 : -1; });
      if (!list.length) { info.textContent = "아직 올라온 스캔이 없습니다."; return; }
      sel.innerHTML = list.map(function (x) {
        var c = x.counts || {};
        return '<option value="' + x.date + '">' + x.date + "  ·  미국 " + (c.US || 0) + " · 한국 " + (c.KR || 0) + " · 일본 " + (c.JP || 0) + "</option>";
      }).join("");
      info.textContent = "최근 갱신 " + (ix.updated || list[0].date);
      load(list[0].date);
    }).catch(function () { info.textContent = "스캔 목록을 불러오지 못했습니다."; });
  }
  function show(on) {
    box.hidden = !on;
    setHidden(on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    if (on) {
      document.querySelectorAll("#useg button[data-u]").forEach(function (b) { b.setAttribute("aria-pressed", "false"); });
      fill();
      if (location.hash !== "#scan") history.replaceState(null, "", "#scan");
    } else if (location.hash === "#scan") {
      history.replaceState(null, "", location.pathname + location.search);
    }
  }
  btn.addEventListener("click", function () { show(true); });
  document.querySelectorAll("#useg button[data-u]").forEach(function (b) {
    b.addEventListener("click", function () { if (!box.hidden) show(false); });
  });
  sel.addEventListener("change", function () { load(sel.value); });
  if (location.hash === "#scan") show(true);
})();
