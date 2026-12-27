#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify_site.py — 파킹노트 산출물(dist/) 자동 검증

검사 항목
  V1  파일 인벤토리: HTML 개수 = 상세+시군구+시도+고정, 필수 파일 존재(ads.txt, robots.txt, sitemap.xml, assets, search-index)
  V2  모든 HTML 필수 메타: title, meta description, canonical, viewport, lang=ko, h1 정확히 1개
  V3  깨진 내부 링크 0건 (href/src 상대경로 → dist 파일 존재 확인) · 외부 링크 스킴 검사
  V4  canonical URL = site-url + 페이지 경로 (전체 페이지)
  V5  JSON-LD 전부 유효한 JSON · 상세 페이지 ParkingFacility + BreadcrumbList 존재
  V6  애드센스 자리: 모든 페이지에 ca-pub-8891008381559704 주석 존재 · 활성 스크립트 0건 · ads.txt 정확
  V7  소개/이용약관/개인정보처리방침 필수 문구 포함
  V8  민감정보 0건: API 키 원문·64자리 hex·serviceKey·개인 휴대폰·타 프로젝트(qc-note, supabase) 문자열
  V9  sitemap.xml 유효 · 모든 URL이 실제 파일과 일치 · 404 제외 전 페이지 포함
  V10 검색 색인(search-index.json) 유효 · 항목 수 = 주차장 수 · 모든 slug 파일 존재
  V11 정적 자산(CSS/JS) 존재 · 반응형 미디어쿼리 · JS 괄호 균형
  V12 중복 title 점검 · 제목 길이 통계
  V13 용량 요약

사용: python3 verify_site.py [--dist dist] [--data data/items.json] [--report verify/verify-report.json]
"""
from __future__ import annotations

import argparse
import collections
import html as htmlmod
import json
import os
import pathlib
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent
SITE_NAME = "파킹노트"
ADSENSE_CLIENT = "ca-pub-8891008381559704"
ADSENSE_PUB = "8891008381559704"
DEFAULT_SITE_URL = "https://limbyoungheung.github.io/parking-note/"

RE_TITLE = re.compile(r"<title>(.*?)</title>", re.S)
RE_DESC = re.compile(r'<meta name="description" content="(.*?)">', re.S)
RE_CANON = re.compile(r'<link rel="canonical" href="(.*?)">')
RE_VIEWPORT = re.compile(r'<meta name="viewport" content="[^"]*width=device-width')
RE_ROBOTS = re.compile(r'<meta name="robots" content="(.*?)">')
RE_H1 = re.compile(r"<h1[\s>]")
RE_LD = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
RE_LINK = re.compile(r'(?:href|src)="([^"]+)"')
RE_COMMENT = re.compile(r"<!--.*?-->", re.S)
RE_HEX64 = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")
EXT_SCHEMES = ("http://", "https://", "mailto:", "tel:", "data:", "#", "javascript:")


def js_bracket_balance(src: str):
    """문자열·주석·정규식 리터럴을 건너뛰고 괄호 짝을 검사"""
    stack = []
    pairs = {')': '(', ']': '[', '}': '{'}
    opens = set('([{')
    i, n = 0, len(src)
    prev = ''
    regex_prev = set('(,=:[!&|?{};+-*%<>~^')
    while i < n:
        c = src[i]
        nxt = src[i + 1] if i + 1 < n else ''
        if c == '/' and nxt == '/':
            j = src.find('\n', i)
            i = n if j < 0 else j
            continue
        if c == '/' and nxt == '*':
            j = src.find('*/', i + 2)
            i = n if j < 0 else j + 2
            continue
        if c in ('"', "'", '`'):
            quote = c
            i += 1
            while i < n:
                if src[i] == '\\':
                    i += 2
                    continue
                if src[i] == quote:
                    i += 1
                    break
                i += 1
            prev = quote
            continue
        if c == '/' and (prev == '' or prev in regex_prev):
            i += 1
            in_class = False
            while i < n:
                ch = src[i]
                if ch == '\\':
                    i += 2
                    continue
                if ch == '[':
                    in_class = True
                elif ch == ']':
                    in_class = False
                elif ch == '/' and not in_class:
                    i += 1
                    break
                elif ch == '\n':
                    break
                i += 1
            prev = '/'
            continue
        if c in opens:
            stack.append(c)
            prev = c
            i += 1
            continue
        if c in pairs:
            if not stack or stack[-1] != pairs[c]:
                return False, f"짝 불일치 '{c}' (위치 {i})"
            stack.pop()
            prev = c
            i += 1
            continue
        if not c.isspace():
            prev = c
        i += 1
    if stack:
        return False, f"닫히지 않은 괄호: {''.join(stack)}"
    return True, "OK"


def is_text_file(p: pathlib.Path) -> bool:
    return p.suffix.lower() in (".html", ".htm", ".css", ".js", ".json", ".txt", ".xml", ".md", ".yaml", ".yml", ".py")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dist", default=str(ROOT / "dist"))
    ap.add_argument("--data", default=str(ROOT / "data" / "items.json"))
    ap.add_argument("--report", default=str(ROOT / "verify" / "verify-report.json"))
    ap.add_argument("--site-url", default=os.environ.get("SITE_URL", DEFAULT_SITE_URL))
    args = ap.parse_args()

    dist = pathlib.Path(args.dist)
    data = json.loads(pathlib.Path(args.data).read_text(encoding="utf-8"))
    meta, items = data["meta"], data["items"]
    site_url = args.site_url if args.site_url.endswith("/") else args.site_url + "/"

    checks, errors = [], []

    def add(cid, name, ok, detail=""):
        checks.append({"id": cid, "name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            errors.append(f"[{cid}] {name}: {detail}")

    if not dist.exists():
        print("dist 없음 — build_site.py 먼저 실행", file=sys.stderr)
        sys.exit(2)

    all_files = sorted(p for p in dist.rglob("*") if p.is_file())
    rel_files = [p.relative_to(dist).as_posix() for p in all_files]
    file_set = set(rel_files)
    html_files = [r for r in rel_files if r.endswith(".html")]
    sizes = {p.relative_to(dist).as_posix(): p.stat().st_size for p in all_files}
    total_bytes = sum(sizes.values())

    # ---------------- V1 인벤토리 ----------------
    detail_expected = meta["total"]
    sgg_expected = len(meta["regions"])
    sido_expected = len(meta["by_sido"])
    fixed_expected = ["index.html", "about.html", "terms.html", "privacy.html", "404.html", "free/index.html", "region/index.html"]

    detail_files = [r for r in html_files if r.startswith("parking/")]
    sgg_files = [r for r in html_files if re.fullmatch(r"region/[^/]+/[^/]+/index\.html", r)]
    sido_files = [r for r in html_files if re.fullmatch(r"region/[^/]+/index\.html", r)]
    fixed_missing = [f for f in fixed_expected if f not in file_set]
    required_assets = ["assets/style.css", "assets/app.js", "data/search-index.json", "ads.txt", "robots.txt", "sitemap.xml"]
    assets_missing = [f for f in required_assets if f not in file_set]
    exp_html = detail_expected + sgg_expected + sido_expected + len(fixed_expected)
    inv_ok = (len(detail_files) == detail_expected and len(sgg_files) == sgg_expected and
              len(sido_files) == sido_expected and not fixed_missing and not assets_missing and
              len(html_files) == exp_html)
    add("V1", "파일 인벤토리(HTML 개수 · 필수 파일)",
        inv_ok,
        f"HTML {len(html_files):,} / 기대 {exp_html:,} (상세 {len(detail_files):,}/{detail_expected:,}, 시군구 {len(sgg_files)}/{sgg_expected}, 시도 {len(sido_files)}/{sido_expected}, 고정 {len(fixed_expected)-len(fixed_missing)}/{len(fixed_expected)}) · 필수 자산 누락 {len(assets_missing)} · 전체 파일 {len(rel_files):,}개 {total_bytes/1024/1024:.1f} MB")

    # ---------------- V2~V7 전체 HTML 스캔 ----------------
    missing_title = missing_desc = missing_canon = missing_viewport = bad_h1 = bad_lang = 0
    bad_canon = 0
    bad_ld = 0
    detail_missing_parking_ld = 0
    missing_breadcrumb_ld = 0
    missing_ad_comment = 0
    active_adsense = 0
    broken_links = []
    bad_scheme = []
    title_counter = collections.Counter()
    title_lens = []
    desc_lens = []
    internal_link_count = 0
    external_link_count = 0
    detail_linked_from_sgg = 0
    noindex_pages = []
    h1_missing_pages = []

    # 링크 해석 캐시
    link_ok_cache = {}

    def resolve_exists(page_rel: str, href: str) -> bool:
        href = htmlmod.unescape(href).strip()
        if href.startswith(EXT_SCHEMES):
            return True
        if href == "":
            return True
        u = urllib.parse.urlsplit(href)
        path = urllib.parse.unquote(u.path)
        if not path:
            return True
        base = os.path.dirname(page_rel)
        target = os.path.normpath(os.path.join(base, path)).replace("\\", "/")
        if target.startswith("./"):
            target = target[2:]
        if target.startswith("../"):
            return False
        if target not in file_set:
            # 디렉터리 링크는 index.html 로 허용
            if (target.rstrip("/") + "/index.html") in file_set or target in ("", "."):
                return True
            return False
        return True

    for rel in html_files:
        text = (dist / rel).read_text(encoding="utf-8")
        m = RE_TITLE.search(text)
        if not m or not m.group(1).strip():
            missing_title += 1
            title = ""
        else:
            title = htmlmod.unescape(m.group(1))
            title_counter[title] += 1
            title_lens.append(len(title))
        m = RE_DESC.search(text)
        if not m or not m.group(1).strip():
            missing_desc += 1
        else:
            desc_lens.append(len(htmlmod.unescape(m.group(1))))
        m = RE_CANON.search(text)
        if not m:
            missing_canon += 1
        else:
            canon = htmlmod.unescape(m.group(1))
            expect = site_url + urllib.parse.quote(rel, safe="/-_.~")
            if canon != expect:
                bad_canon += 1
                if len(errors) < 200:
                    errors.append(f"[V4] canonical 불일치 {rel}: {canon} != {expect}")
        if not RE_VIEWPORT.search(text):
            missing_viewport += 1
        if '<html lang="ko">' not in text:
            bad_lang += 1
        h1n = len(RE_H1.findall(text))
        if h1n != 1:
            bad_h1 += 1
            h1_missing_pages.append((rel, h1n))
        rm = RE_ROBOTS.search(text)
        if rm and "noindex" in rm.group(1):
            noindex_pages.append(rel)

        lds = RE_LD.findall(text)
        types = []
        for blob in lds:
            try:
                obj = json.loads(blob)
                types.append(obj.get("@type"))
            except Exception as e:  # noqa: BLE001
                bad_ld += 1
                errors.append(f"[V5] JSON-LD 파싱 실패 {rel}: {e}")
        if rel.startswith("parking/"):
            if "ParkingFacility" not in types:
                detail_missing_parking_ld += 1
        if "BreadcrumbList" not in types and rel not in ("404.html",):
            missing_breadcrumb_ld += 1

        if ADSENSE_CLIENT not in text:
            missing_ad_comment += 1
        stripped = RE_COMMENT.sub("", text)
        if "adsbygoogle" in stripped or "pagead2.googlesyndication.com" in stripped:
            active_adsense += 1

        for href in RE_LINK.findall(text):
            h = htmlmod.unescape(href).strip()
            if h.startswith(EXT_SCHEMES):
                external_link_count += 1
                continue
            if h.startswith("//") or h.startswith("ftp:") or h.startswith("file:"):
                bad_scheme.append((rel, h))
                continue
            internal_link_count += 1
            key = (os.path.dirname(rel), h)
            ok = link_ok_cache.get(key)
            if ok is None:
                ok = resolve_exists(rel, h)
                link_ok_cache[key] = ok
            if not ok:
                if len(broken_links) < 100:
                    broken_links.append((rel, h))
            if rel in sgg_files and h.startswith("../../../parking/"):
                detail_linked_from_sgg += 1

    add("V2", "모든 HTML 필수 메타(title·description·canonical·viewport·lang·h1 1개)",
        (missing_title == 0 and missing_desc == 0 and missing_canon == 0 and missing_viewport == 0 and
         bad_h1 == 0 and bad_lang == 0),
        f"title 누락 {missing_title} · description 누락 {missing_desc} · canonical 누락 {missing_canon} · viewport 누락 {missing_viewport} · h1≠1 {bad_h1} · lang≠ko {bad_lang}")
    add("V3", "깨진 내부 링크 0건 · 외부 링크 스킴 정상",
        (len(broken_links) == 0 and len(bad_scheme) == 0),
        f"내부 링크 {internal_link_count:,}개(고유 {len(link_ok_cache):,}) 검사 · 깨짐 {len(broken_links)}건 · 이상 스킴 {len(bad_scheme)}건 · 외부 링크 {external_link_count:,}개"
        + ((" · 예: " + str(broken_links[:5])) if broken_links else ""))
    add("V4", "canonical URL = site-url + 페이지 경로",
        bad_canon == 0, f"불일치 {bad_canon}건 (기준 {site_url})")
    add("V5", "JSON-LD 유효 · 상세 ParkingFacility · BreadcrumbList",
        (bad_ld == 0 and detail_missing_parking_ld == 0 and missing_breadcrumb_ld == 0),
        f"파싱 실패 {bad_ld} · 상세 ParkingFacility 누락 {detail_missing_parking_ld} · BreadcrumbList 누락 {missing_breadcrumb_ld}")
    add("V6", "애드센스 자리(주석) 완비 · 활성 스크립트 0건",
        (missing_ad_comment == 0 and active_adsense == 0),
        f"게시자 ID 주석 누락 {missing_ad_comment} · 주석 밖 애드센스 스크립트 {active_adsense}")

    # ads.txt · robots.txt
    ads_txt = (dist / "ads.txt").read_text(encoding="utf-8").strip() if "ads.txt" in file_set else ""
    ads_ok = ads_txt == f"google.com, pub-{ADSENSE_PUB}, DIRECT, f08c47fec0942fa0"
    robots_txt = (dist / "robots.txt").read_text(encoding="utf-8") if "robots.txt" in file_set else ""
    robots_ok = ("User-agent: *" in robots_txt and f"Sitemap: {site_url}sitemap.xml" in robots_txt)
    add("V6b", "ads.txt · robots.txt 형식",
        ads_ok and robots_ok,
        f"ads.txt={'OK' if ads_ok else ads_txt!r} · robots.txt={'OK' if robots_ok else 'Sitemap 누락'}")

    # ---------------- V7 정적 페이지 필수 문구 ----------------
    def has_all(rel, needles):
        t = (dist / rel).read_text(encoding="utf-8") if rel in file_set else ""
        miss = [n for n in needles if n not in t]
        return miss

    miss_privacy = has_all("privacy.html", ["개인정보처리방침", "쿠키", "Google AdSense", "개인정보 보호책임자", "개인정보", "제3자"])
    miss_terms = has_all("terms.html", ["이용약관", "면책", "공공데이터", "책임", "광고", "지적재산권"])
    miss_about = has_all("about.html", ["소개", "전국주차장정보표준데이터", "출처 표시", "수집 시각", "자주 묻는 질문"])
    add("V7", "소개/이용약관/개인정보처리방침 필수 문구",
        not (miss_privacy or miss_terms or miss_about),
        f"privacy 누락 {miss_privacy} · terms 누락 {miss_terms} · about 누락 {miss_about}")

    # ---------------- V8 민감정보 0건 ----------------
    key = os.environ.get("DATA_GO_KR_API_KEY", "").strip()
    key_variants = set()
    if key:
        key_variants = {key, urllib.parse.quote(key, safe=""), urllib.parse.quote_plus(key)}
    sensitive_patterns = {
        "개인 휴대폰": re.compile(r"5832[- ]?3358|010[- ]?5832"),
        "타 프로젝트(qc-note)": re.compile(r"qc-note\.kr|QC_NOTE|qc_note", re.I),
        "supabase": re.compile(r"supabase", re.I),
    }
    scan_files = [dist / r for r in rel_files if is_text_file(dist / r)]
    # 프로젝트 소스( tmp 제외 )도 검사
    for p in ROOT.rglob("*"):
        if p.is_file() and is_text_file(p) and "dist" not in p.parts and "tmp" not in p.parts and "verify" not in p.parts and p.name != "verify_site.py":
            scan_files.append(p)
    hits_key = hits_hex = hits_servicekey = hits_other = 0
    other_hits = []
    for p in scan_files:
        try:
            t = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:  # noqa: BLE001
            continue
        if key_variants and any(v and v in t for v in key_variants):
            hits_key += 1
            errors.append(f"[V8] API 키 원문 발견: {p}")
        if p.is_relative_to(dist) and RE_HEX64.search(t):
            hits_hex += 1
            errors.append(f"[V8] 64자리 hex 문자열: {p.relative_to(dist)}")
        if p.is_relative_to(dist) and "serviceKey=" in t:
            hits_servicekey += 1
            errors.append(f"[V8] serviceKey= 파라미터: {p.relative_to(dist)}")
        for name, rx in sensitive_patterns.items():
            if rx.search(t):
                hits_other += 1
                other_hits.append((str(p.relative_to(ROOT) if p.is_relative_to(ROOT) else p), name))
    key_note = "있음" if key else "없음(정규식만)"
    add("V8", "민감정보 0건 (API 키 원문·64hex·serviceKey·개인 휴대폰·타 프로젝트 문자열)",
        (hits_key == 0 and hits_hex == 0 and hits_servicekey == 0 and hits_other == 0),
        f"검사 파일 {len(scan_files):,}개 · API키 {hits_key} · 64hex {hits_hex} · serviceKey {hits_servicekey} · 기타 {hits_other} {other_hits[:5]} · 키 env {key_note}")

    # ---------------- V9 sitemap ----------------
    sm_ok = True
    sm_detail = ""
    try:
        tree = ET.parse(dist / "sitemap.xml")
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        urls = [e.text for e in tree.getroot().findall("s:url/s:loc", ns)]
        sm_missing = 0
        sm_set = set()
        for u in urls:
            if not u.startswith(site_url):
                sm_missing += 1
                continue
            relp = urllib.parse.unquote(u[len(site_url):])
            sm_set.add(relp)
            if relp not in file_set:
                sm_missing += 1
        html_indexable = set(r for r in html_files if r not in noindex_pages)
        not_in_sitemap = len(html_indexable - sm_set)
        sm_ok = (sm_missing == 0 and not_in_sitemap == 0)
        sm_detail = f"URL {len(urls):,}개 · 파일 없는 URL {sm_missing} · sitemap 누락 색인대상 페이지 {not_in_sitemap} · noindex 페이지 {noindex_pages}"
    except Exception as e:  # noqa: BLE001
        sm_ok = False
        sm_detail = f"XML 파싱 오류: {e}"
    add("V9", "sitemap.xml 유효 · 모든 index 대상 페이지 포함 · 파일 존재", sm_ok, sm_detail)

    # ---------------- V10 검색 색인 ----------------
    si_ok = True
    si_detail = ""
    try:
        si = json.loads((dist / "data" / "search-index.json").read_text(encoding="utf-8"))
        arr = si["items"]
        bad_slug = 0
        for row in arr:
            if f"parking/{row[2]}.html" not in file_set:
                bad_slug += 1
        si_ok = (len(arr) == meta["total"] and bad_slug == 0 and all(len(r) == 5 for r in arr[:1000]))
        si_detail = f"항목 {len(arr):,} / 주차장 {meta['total']:,} · 없는 slug {bad_slug} · {(dist/'data'/'search-index.json').stat().st_size/1024/1024:.2f} MB"
    except Exception as e:  # noqa: BLE001
        si_ok = False
        si_detail = f"오류: {e}"
    add("V10", "검색 색인(search-index.json) 유효 · 항목 수 = 주차장 수 · 모든 slug 존재", si_ok, si_detail)

    # ---------------- V11 정적 자산 ----------------
    css = (dist / "assets" / "style.css").read_text(encoding="utf-8") if "assets/style.css" in file_set else ""
    js = (dist / "assets" / "app.js").read_text(encoding="utf-8") if "assets/app.js" in file_set else ""
    css_ok = ("@media" in css and "grid-template-columns" in css and len(css) > 2000)
    js_bal, js_msg = js_bracket_balance(js)
    js_keys = all(k in js for k in ("data-search-form", "home-search", "data-filter-scope", "data-calc"))
    add("V11", "정적 자산(CSS/JS) 존재 · 반응형 미디어쿼리 · JS 괄호 균형",
        css_ok and bool(js) and js_bal and js_keys,
        f"style.css {len(css):,}B · app.js {len(js):,}B · 미디어쿼리 {'OK' if css_ok else '없음'} · JS 괄호 균형 {js_msg} · JS 핵심 기능 {'OK' if js_keys else '누락'}")

    # ---------------- V12 제목 통계 ----------------
    dups = [(t, c) for t, c in title_counter.most_common(10) if c > 1]
    avg_title = round(sum(title_lens) / max(1, len(title_lens)), 1)
    add("V12", "제목 품질(중복 title 점검 · 길이)",
        avg_title <= 70 and len(title_lens) == len(html_files) - missing_title,
        f"제목 {len(title_lens):,}개 · 평균 {avg_title}자 · 최대 {max(title_lens) if title_lens else 0}자 · 중복 제목 {sum(c-1 for _, c in dups)}건"
        + (f" · 상위 중복: {dups[:3]}" if dups else ""))

    # ---------------- V13 용량 ----------------
    by_dir = collections.Counter()
    for r, s in sizes.items():
        by_dir[r.split("/")[0] if "/" in r else "(root)"] += s
    largest = sorted(sizes.items(), key=lambda kv: -kv[1])[:5]
    add("V13", "용량 요약(참고)",
        total_bytes < 1024 ** 3,
        f"전체 {total_bytes/1024/1024:.1f} MB · HTML 평균 {sum(sizes[r] for r in html_files)/max(1,len(html_files))/1024:.1f} KB · "
        f"디렉터리별: " + ", ".join(f"{k} {v/1024/1024:.1f}MB" for k, v in by_dir.most_common(6)) +
        f" · 최대 파일: " + ", ".join(f"{k} {v/1024/1024:.2f}MB" for k, v in largest))

    ok = all(c["ok"] for c in checks)
    report = {
        "ok": ok,
        "generated_at": __import__("datetime").datetime.now().astimezone().isoformat(timespec="seconds"),
        "dist": str(dist),
        "site_url": site_url,
        "data": {"total": meta["total"], "regions": len(meta["regions"]), "sido": len(meta["by_sido"]),
                 "ref_date_max": meta["ref_date_max"], "fetched_at": meta["fetched_at"]},
        "stats": {
            "files": len(rel_files), "html": len(html_files), "detail_pages": len(detail_files),
            "sgg_pages": len(sgg_files), "sido_pages": len(sido_files), "fixed_pages": len(fixed_expected),
            "total_bytes": total_bytes, "internal_links_checked": internal_link_count,
            "unique_internal_links": len(link_ok_cache), "external_links": external_link_count,
            "broken_links": len(broken_links), "sensitive_hits": hits_key + hits_hex + hits_servicekey + hits_other,
            "detail_linked_from_sgg_pages": detail_linked_from_sgg,
            "duplicate_titles": sum(c - 1 for _, c in dups), "noindex_pages": noindex_pages,
        },
        "checks": checks,
        "errors": errors[:200],
    }
    rp = pathlib.Path(args.report)
    rp.parent.mkdir(parents=True, exist_ok=True)
    rp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 70)
    print(f"파킹노트 검증 결과: {'✅ 전체 통과' if ok else '❌ 실패'}  ({len(checks)}개 검사)")
    print("=" * 70)
    for c in checks:
        print(f"{'✅' if c['ok'] else '❌'} {c['id']:<4} {c['name']}")
        print(f"      {c['detail']}")
    if errors:
        print("\n오류(최대 20):")
        for e in errors[:20]:
            print("  -", e)
    print(f"\n리포트 저장: {rp}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
