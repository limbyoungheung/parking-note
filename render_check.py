#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
render_check.py — 빌드된 dist/ 를 헤드리스 Chromium(Playwright)으로 실제 렌더해 동작·반응형 점검

  · 홈/시도/시군구/상세/무료/지역/소개/약관/개인정보/404 페이지 로드 (file://)
  · 360·390·768·1280px 가로 넘침(overflow) 0 확인
  · 홈 검색(색인 지연 로드), 시군구 필터(무료·유형·24시간·검색어), 주차요금 계산기, 헤더 검색 이동
  · 콘솔 오류 0, 활성 애드센스 요소 0
  · 스크린샷 → verify/screenshots/

실행: LD_LIBRARY_PATH=/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu python3 render_check.py
"""
from __future__ import annotations

import json
import pathlib
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parent
DIST = (ROOT / "dist").resolve()
OUT = ROOT / "verify"
SHOTS = OUT / "screenshots"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: A003
        pass


def start_server():
    handler = partial(QuietHandler, directory=str(DIST))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/"

def main():
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:  # noqa: BLE001
        print("playwright 없음:", e)
        sys.exit(2)
    SHOTS.mkdir(parents=True, exist_ok=True)
    srv, base_url = start_server()

    results = {"ok": True, "checks": [], "console_errors": [], "screenshots": []}

    def check(name, ok, detail=""):
        results["checks"].append({"name": name, "ok": bool(ok), "detail": str(detail)})
        if not ok:
            results["ok"] = False
        print(("✅" if ok else "❌"), name, "—", detail)

    def url(rel):
        return base_url + rel

    def shot(pg, name):
        p = SHOTS / name
        pg.screenshot(path=str(p), full_page=False)
        results["screenshots"].append(str(p.relative_to(ROOT)))
        return p

    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, locale="ko-KR")
        pg = ctx.new_page()
        pg.on("console", lambda m: results["console_errors"].append(m.text) if m.type == "error" else None)
        pg.on("pageerror", lambda e: results["console_errors"].append("pageerror: " + str(e)))

        def overflow():
            return pg.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")

        # ---- 홈 ----
        pg.set_viewport_size({"width": 1280, "height": 900})
        pg.goto(url("index.html"))
        check("홈 제목", "파킹노트" in pg.title(), pg.title())
        sw, cw = overflow()
        check("홈 데스크톱 가로 넘침 없음", sw <= cw, f"{sw}/{cw}")
        shot(pg, "01_home_desktop_1280.png")
        pg.set_viewport_size({"width": 390, "height": 844})
        sw, cw = overflow()
        check("홈 모바일(390) 가로 넘침 없음", sw <= cw, f"{sw}/{cw}")
        shot(pg, "02_home_mobile_390.png")

        # 홈 검색
        pg.fill("#home-search", "강서구 화곡")
        pg.wait_for_timeout(1200)
        n = pg.locator("#home-results li").count()
        check("홈 검색 결과(강서구 화곡)", n > 0, f"{n}건 · {pg.inner_text('#home-search-status')}")
        shot(pg, "03_home_search_mobile_390.png")
        pg.fill("#home-search", "존재하지않는주차장xyz")
        pg.wait_for_timeout(300)
        check("홈 검색 결과 없음 안내", pg.locator("#home-results li").count() == 0 and "없습니다" in pg.inner_text("#home-search-status"),
              pg.inner_text("#home-search-status"))
        # 결과 클릭 이동 확인
        pg.fill("#home-search", "강남치매안심센터")
        pg.wait_for_timeout(300)
        link = pg.locator("#home-results li a").first
        href = link.get_attribute("href")
        check("홈 검색 결과 링크 형식", href.endswith("parking/122-2-000007.html"), href)

        # ---- 시군구 페이지 (대구 북구: 283곳 · 무료 176곳) ----
        pg.set_viewport_size({"width": 1280, "height": 900})
        pg.goto(url("region/daegu/buk-gu/index.html"))
        total_rows = pg.locator("tr[data-row]").count()
        pg.select_option("#filter-fee", "free")
        free_rows = pg.evaluate("Array.from(document.querySelectorAll('tr[data-row]')).filter(r=>r.style.display!=='none').length")
        pg.select_option("#filter-fee", "")
        pg.select_option("#filter-type", "노외")
        type_rows = pg.evaluate("Array.from(document.querySelectorAll('tr[data-row]')).filter(r=>r.style.display!=='none').length")
        pg.select_option("#filter-type", "")
        pg.check("#filter-24")
        day_rows = pg.evaluate("Array.from(document.querySelectorAll('tr[data-row]')).filter(r=>r.style.display!=='none').length")
        pg.uncheck("#filter-24")
        first_name = pg.locator("tr[data-row] .lot-name").first.inner_text()
        kw = first_name[:2]
        pg.fill("#filter-q", kw)
        q_rows = pg.evaluate("Array.from(document.querySelectorAll('tr[data-row]')).filter(r=>r.style.display!=='none').length")
        cnt_txt = pg.inner_text("#filter-count")
        check("시군구 목록 로드(대구 북구)", total_rows > 100, f"{total_rows}행")
        check("시군구 필터: 무료", 0 < free_rows < total_rows, f"무료 {free_rows}/{total_rows}")
        check("시군구 필터: 노외", 0 < type_rows < total_rows, f"노외 {type_rows}/{total_rows}")
        check("시군구 필터: 24시간", day_rows > 0, f"24시간 {day_rows}/{total_rows}")
        check(f"시군구 필터: 검색어 '{kw}'", 0 < q_rows < total_rows and "표시" in cnt_txt, f"{q_rows}행 · {cnt_txt}")
        shot(pg, "04_sgg_bukgu_desktop_1280.png")
        pg.set_viewport_size({"width": 390, "height": 844})
        sw, cw = overflow()
        check("시군구 페이지 모바일(390) 가로 넘침 없음", sw <= cw, f"{sw}/{cw}")
        shot(pg, "05_sgg_bukgu_mobile_390.png")

        # ---- 상세 페이지 ----
        pg.set_viewport_size({"width": 1280, "height": 900})
        pg.goto(url("parking/122-2-000007.html"))
        check("상세 h1", "강남치매안심센터" in pg.inner_text("h1"), pg.inner_text("h1"))
        ext = pg.evaluate("Array.from(document.querySelectorAll('a.btn')).map(a=>a.href)")
        check("상세 지도 외부 링크(카카오/네이버)", any("map.kakao.com" in h for h in ext) and any("map.naver.com" in h for h in ext), f"{len(ext)}개")
        pg.fill("#calc-min", "60")
        calc_out = pg.inner_text("#calc-out")
        check("주차요금 계산기(60분 → 4,800원)", "4,800" in calc_out, calc_out)
        pg.fill("#calc-min", "5")
        check("주차요금 계산기(5분 → 400원)", "400" in pg.inner_text("#calc-out"), pg.inner_text("#calc-out"))
        check("상세 활성 애드센스 요소 0", pg.locator(".adsbygoogle").count() == 0, pg.locator(".adsbygoogle").count())
        shot(pg, "06_detail_desktop_1280.png")
        pg.set_viewport_size({"width": 360, "height": 800})
        sw, cw = overflow()
        check("상세 페이지 모바일(360) 가로 넘침 없음", sw <= cw, f"{sw}/{cw}")
        shot(pg, "07_detail_mobile_360.png")

        # 무료(계산기 없는) 주차장 상세
        pg.set_viewport_size({"width": 390, "height": 844})
        pg.goto(url("parking/236-2-000066.html"))
        check("무료 주차장 상세 로드", "무료" in pg.inner_text(".badges"), pg.inner_text(".badges").replace("\n", " "))
        sw, cw = overflow()
        check("무료 상세 모바일 가로 넘침 없음", sw <= cw, f"{sw}/{cw}")

        # ---- 시도/지역/무료/정적 페이지 ----
        pages = [("region/index.html", "지역별"), ("region/seoul/index.html", "서울특별시"), ("free/index.html", "무료 주차장"),
                 ("about.html", "소개"), ("terms.html", "이용약관"), ("privacy.html", "개인정보처리방침"), ("404.html", "찾을 수 없습니다")]
        for rel, needle in pages:
            pg.goto(url(rel))
            pg.set_viewport_size({"width": 390, "height": 844})
            sw, cw = overflow()
            txt = pg.inner_text("h1")
            check(f"{rel} 로드·모바일 넘침 없음", needle in txt and sw <= cw, f"h1={txt[:30]!r} · {sw}/{cw}")
            if rel in ("region/seoul/index.html", "free/index.html"):
                shot(pg, "08_" + rel.replace("/", "_").replace(".html", "") + "_mobile_390.png")

        # 헤더 검색 이동
        pg.goto(url("region/seoul/gangnam-gu/index.html"))
        pg.fill('form[data-search-form] input[name="q"]', "역삼")
        pg.press('form[data-search-form] input[name="q"]', "Enter")
        pg.wait_for_timeout(1200)
        from urllib.parse import unquote
        cur = unquote(pg.url)
        check("헤더 검색 → 홈 검색 이동", "index.html?q=역삼" in cur and pg.input_value("#home-search") == "역삼" and pg.locator("#home-results li").count() > 0,
              f"{cur} · 결과 {pg.locator('#home-results li').count()}건")

        # 데스크톱에서도 시군구 표 확인
        pg.set_viewport_size({"width": 768, "height": 1024})
        pg.goto(url("region/seoul/gangnam-gu/index.html"))
        sw, cw = overflow()
        check("시군구 페이지 태블릿(768) 가로 넘침 없음", sw <= cw, f"{sw}/{cw}")

        browser.close()
    srv.shutdown()

    # 콘솔 오류 (file:// 로드 시 favicon 등 무시 — 실제로는 0이어야 함)
    errs = [e for e in results["console_errors"] if "favicon" not in e.lower()]
    check("콘솔 오류 0건", len(errs) == 0, errs[:3])
    results["console_errors"] = results["console_errors"]

    OUT.mkdir(exist_ok=True)
    (OUT / "render-report.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n렌더 검증:", "✅ 전체 통과" if results["ok"] else "❌ 실패", f"({len(results['checks'])}개 검사)")
    sys.exit(0 if results["ok"] else 1)


if __name__ == "__main__":
    main()
