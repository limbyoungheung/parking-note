/* 파킹노트 (Parking Note) — 공용 스크립트 (외부 라이브러리 없음) */
(function () {
  'use strict';
  var root = document.body.getAttribute('data-root') || './';

  function $(sel, el) { return (el || document).querySelector(sel); }
  function $all(sel, el) { return Array.prototype.slice.call((el || document).querySelectorAll(sel)); }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function fmtInt(n) { return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ','); }

  /* 1) 헤더 검색 → 홈 검색으로 이동 */
  $all('form[data-search-form]').forEach(function (f) {
    f.addEventListener('submit', function (e) {
      e.preventDefault();
      var q = (f.querySelector('input[name="q"]').value || '').trim();
      window.location.href = root + 'index.html' + (q ? ('?q=' + encodeURIComponent(q)) : '');
    });
  });

  /* 2) 홈 검색 (data/search-index.json 지연 로드) */
  var homeInput = $('#home-search');
  if (homeInput) {
    var homeList = $('#home-results');
    var homeStatus = $('#home-search-status');
    var indexData = null;
    var loading = false;
    var pending = null;

    var loadIndex = function (cb) {
      if (indexData) { cb(); return; }
      pending = cb;
      if (loading) return;
      loading = true;
      if (homeStatus) homeStatus.textContent = '검색 색인을 불러오는 중…';
      fetch(root + 'data/search-index.json')
        .then(function (r) { return r.json(); })
        .then(function (j) { indexData = j.items || []; loading = false; if (pending) pending(); })
        .catch(function () { loading = false; if (homeStatus) homeStatus.textContent = '검색 색인을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.'; });
    };

    var runSearch = function () {
      if (!indexData) { loadIndex(runSearch); return; }
      var raw = (homeInput.value || '').trim();
      if (!raw) {
        homeList.innerHTML = '';
        if (homeStatus) homeStatus.textContent = '';
        return;
      }
      var tokens = raw.toLowerCase().split(/\s+/).filter(Boolean);
      var out = [];
      for (var i = 0; i < indexData.length && out.length < 40; i++) {
        var it = indexData[i]; // [name, region, slug, free(0/1), addr]
        var hay = (it[0] + ' ' + it[1] + ' ' + it[4]).toLowerCase();
        var ok = true;
        for (var t = 0; t < tokens.length; t++) { if (hay.indexOf(tokens[t]) === -1) { ok = false; break; } }
        if (ok) out.push(it);
      }
      if (homeStatus) homeStatus.textContent = out.length ? ('검색 결과 ' + out.length + '곳' + (out.length >= 40 ? ' 이상 (상위 40곳 표시)' : '')) : '검색 결과가 없습니다. 주차장 이름이나 지역명(예: 강서구, 해운대)으로 검색해 보세요.';
      homeList.innerHTML = out.map(function (it) {
        return '<li><a href="' + root + 'parking/' + encodeURIComponent(it[2]) + '.html">' + esc(it[0]) + '</a>' +
          (it[3] ? ' <span class="badge badge-free">무료</span>' : '') +
          '<span class="s-meta">' + esc(it[1]) + ' · ' + esc(it[4]) + '</span></li>';
      }).join('');
    };

    homeInput.addEventListener('input', runSearch);
    homeInput.addEventListener('focus', function () { loadIndex(function () {}); });
    var params = new URLSearchParams(window.location.search);
    var q0 = params.get('q');
    if (q0) { homeInput.value = q0; loadIndex(runSearch); }
  }

  /* 3) 지역 목록 필터 */
  var scope = $('[data-filter-scope]');
  if (scope) {
    var rows = $all('tr[data-row]', scope);
    var qEl = $('#filter-q'), kindEl = $('#filter-kind'), typeEl = $('#filter-type'), feeEl = $('#filter-fee'), dayEl = $('#filter-24');
    var countEl = $('#filter-count');
    var emptyEl = $('#filter-empty');
    var apply = function () {
      var q = (qEl && qEl.value || '').trim().toLowerCase();
      var kind = kindEl ? kindEl.value : '';
      var type = typeEl ? typeEl.value : '';
      var fee = feeEl ? feeEl.value : '';
      var day = dayEl && dayEl.checked ? 'Y' : '';
      var shown = 0;
      rows.forEach(function (r) {
        var ok = true;
        if (q && r.getAttribute('data-search').indexOf(q) === -1) ok = false;
        if (ok && kind && r.getAttribute('data-kind') !== kind) ok = false;
        if (ok && type && r.getAttribute('data-type') !== type) ok = false;
        if (ok && fee && r.getAttribute('data-fee') !== fee) ok = false;
        if (ok && day && r.getAttribute('data-allday') !== 'Y') ok = false;
        r.style.display = ok ? '' : 'none';
        if (ok) shown++;
      });
      if (countEl) countEl.textContent = '표시 ' + fmtInt(shown) + '곳 / 전체 ' + fmtInt(rows.length) + '곳';
      if (emptyEl) emptyEl.style.display = shown ? 'none' : '';
    };
    [qEl, kindEl, typeEl, feeEl, dayEl].forEach(function (el) {
      if (!el) return;
      el.addEventListener('input', apply);
      el.addEventListener('change', apply);
    });
    apply();
  }

  /* 4) 주차요금 계산기 (상세 페이지) */
  var calc = $('[data-calc]');
  if (calc) {
    var baseMin = parseInt(calc.getAttribute('data-base-min') || '0', 10);
    var baseFee = parseInt(calc.getAttribute('data-base-fee') || '0', 10);
    var addMin = parseInt(calc.getAttribute('data-add-min') || '0', 10);
    var addFee = parseInt(calc.getAttribute('data-add-fee') || '0', 10);
    var dayHours = parseInt(calc.getAttribute('data-day-hours') || '0', 10);
    var dayFee = parseInt(calc.getAttribute('data-day-fee') || '0', 10);
    var minEl = $('#calc-min');
    var outEl = $('#calc-out');
    var runCalc = function () {
      var mins = parseInt(minEl.value, 10);
      if (!minEl.value || isNaN(mins) || mins < 0) { outEl.textContent = ''; return; }
      if (mins === 0) { outEl.textContent = '0원'; return; }
      var total;
      if (mins <= baseMin) {
        total = baseFee;
      } else {
        total = baseFee;
        if (addMin > 0) { total += Math.ceil((mins - baseMin) / addMin) * addFee; }
      }
      var txt = fmtInt(total) + '원';
      if (dayFee > 0 && dayHours > 0 && mins > dayHours * 60) {
        txt += ' (1일 주차권 ' + fmtInt(dayFee) + '원보다 비쌉니다 — 1일권 적용 여부를 관리기관에 확인하세요)';
      }
      outEl.textContent = txt;
    };
    if (minEl) { minEl.addEventListener('input', runCalc); runCalc(); }
  }
})();
