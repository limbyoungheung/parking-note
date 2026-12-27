#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_site.py — 파킹노트(전국 공영주차장·주차요금 정보) 정적 SEO 사이트 빌드

  입력 : data/items.json  (fetch_data.py 산출물)
  출력 : dist/  (index.html, 시도 16 + 시군구 231 페이지, 주차장 상세 18,000+, 무료/소개/약관/개인정보, sitemap.xml, robots.txt, ads.txt …)
  사용 :
    python3 build_site.py
    python3 build_site.py --site-url https://limbyoungheung.github.io/parking-note/ --out dist
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import math
import os
import pathlib
import shutil
import sys
import time
from collections import defaultdict
from urllib.parse import quote

ROOT = pathlib.Path(__file__).resolve().parent

# ---------------------------------------------------------------------------
# 사이트 설정 (여기만 바꾸면 사이트 전체에 반영)
# ---------------------------------------------------------------------------
SITE_NAME = "파킹노트"
SITE_TAGLINE = "전국 공영주차장·주차요금 한눈에"
DEFAULT_SITE_URL = "https://limbyoungheung.github.io/parking-note/"
ADSENSE_CLIENT = "ca-pub-8891008381559704"
ADSENSE_PUB = "8891008381559704"
CONTACT_EMAIL = "lbhab123@gmail.com"
BIZ_NAME = "비에이치(BH)"
BIZ_CEO = "임병흥"
BIZ_REG_NO = "120-43-01203"
DATASET_PAGE = "https://www.data.go.kr/data/15012896/standard.do"
KST = dt.timezone(dt.timedelta(hours=9))

ATTR_SOURCE = "공공데이터포털 「전국주차장정보표준데이터」(국토교통부·지방자치단체, 이용허락범위: 출처 표시)"

ALL_DAYS = ("평일", "토요일", "공휴일")


# ---------------------------------------------------------------------------
# 유틸
# ---------------------------------------------------------------------------
def esc(v) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def fmt_int(n) -> str:
    try:
        return f"{int(n):,}"
    except (TypeError, ValueError):
        return "-"


def fmt_won(n) -> str:
    try:
        return f"{int(n):,}원"
    except (TypeError, ValueError):
        return "-"


def q(seg: str) -> str:
    return quote(str(seg), safe="")


def is_all_day_range(o: str, c: str) -> bool:
    return o == "00:00" and c in ("23:59", "24:00")


def days_of(it: dict):
    return [d for d in (it.get("oper_days") or "").replace(" ", "").split("+") if d]


def hours_text(o: str, c: str) -> str:
    if not o or not c:
        return "정보 없음"
    if is_all_day_range(o, c):
        return "24시간 (00:00~23:59)"
    return f"{o} ~ {c}"


def hours_short(it: dict) -> str:
    if it.get("all_day"):
        return "24시간"
    days = days_of(it)
    if "평일" in days and it.get("wd_open"):
        return f"평일 {it['wd_open']}~{it['wd_close']}"
    if "토요일" in days and it.get("sat_open"):
        return f"토요일 {it['sat_open']}~{it['sat_close']}"
    if "공휴일" in days and it.get("hol_open"):
        return f"공휴일 {it['hol_open']}~{it['hol_close']}"
    return "정보 없음"


def fee_kind(it: dict) -> str:
    """'free' | 'paid' | 'mixed' | 'unknown'"""
    if it.get("is_free"):
        return "free"
    if it.get("is_mixed"):
        return "mixed"
    if "유료" in (it.get("fee") or ""):
        return "paid"
    return "unknown"


def fee_badge(it: dict):
    k = fee_kind(it)
    if k == "free":
        return ("무료", "badge-free")
    if k == "mixed":
        return ("혼합", "badge-mixed")
    if k == "paid":
        return ("유료", "badge-paid")
    return (it.get("fee") or "정보 없음", "badge-gray")


def fee_short(it: dict) -> str:
    if fee_kind(it) == "free":
        return "무료"
    parts = []
    if it.get("base_min") and it.get("base_fee") is not None:
        parts.append(f"기본 {fmt_int(it['base_min'])}분 {fmt_won(it['base_fee'])}")
    if it.get("add_min") and it.get("add_fee"):
        parts.append(f"추가 {fmt_int(it['add_min'])}분 {fmt_won(it['add_fee'])}")
    if it.get("day_fee"):
        parts.append(f"1일 {fmt_won(it['day_fee'])}")
    if parts:
        return " · ".join(parts)
    return it.get("fee") or "정보 없음"


def fee_sentence(it: dict) -> str:
    """상세 페이지용 요금 설명 문장"""
    if fee_kind(it) == "free":
        s = "이 주차장은 무료로 이용할 수 있습니다."
        if it.get("note"):
            s += f" 현장 안내: {it['note']}"
        return s
    parts = []
    if it.get("base_min") and it.get("base_fee") is not None:
        parts.append(f"주차 기본 {fmt_int(it['base_min'])}분까지 {fmt_won(it['base_fee'])}")
        if it.get("add_min") and it.get("add_fee"):
            parts.append(f"이후 {fmt_int(it['add_min'])}분마다 {fmt_won(it['add_fee'])}이 추가")
    elif it.get("fee"):
        parts.append(f"요금 정보: {it['fee']}")
    if it.get("day_fee"):
        extra = f" (적용시간 {fmt_int(it['day_hours'])}시간)" if it.get("day_hours") else ""
        parts.append(f"1일 주차권 {fmt_won(it['day_fee'])}{extra}")
    if it.get("month_fee"):
        parts.append(f"월 정기권 {fmt_won(it['month_fee'])}")
    if it.get("pay"):
        parts.append(f"결제 방법은 {it['pay']}")
    if not parts:
        return "요금 정보가 등록되어 있지 않습니다. 현장 안내를 확인하세요."
    return ", ".join(parts) + "입니다."


def distance_m(lat1, lng1, lat2, lng2) -> float:
    """하버사인 거리(m)"""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def fmt_dist(m: float) -> str:
    if m < 1000:
        return f"{int(round(m / 10) * 10):,}m"
    return f"{m / 1000:.1f}km"


# ---------------------------------------------------------------------------
# 광고 자리(주석) · 공통 레이아웃
# ---------------------------------------------------------------------------
def adsense_head_comment() -> str:
    return (
        "<!-- ============================================================\n"
        f" [애드센스 승인 후 활성화] 게시자 ID: {ADSENSE_CLIENT}\n"
        " 사이트 승인 후 아래 주석을 해제하면 애드센스 스크립트가 로드됩니다.\n"
        f' <script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client={ADSENSE_CLIENT}" crossorigin="anonymous"></script>\n'
        " ============================================================ -->"
    )


def ad_slot(name: str) -> str:
    """본문 광고 슬롯 자리(승인 후 주석 해제). HTML 주석 안에는 '--' 를 넣지 않는다."""
    return (
        f"<!-- [애드센스 광고 슬롯: {name}] 승인 후 이 주석을 해제하고 data-ad-slot에 광고 단위 ID를 넣으세요.\n"
        f' <ins class="adsbygoogle" style="display:block" data-ad-client="{ADSENSE_CLIENT}" data-ad-slot="0000000000" data-ad-format="auto" data-full-width-responsive="true"></ins>\n'
        " <script>(adsbygoogle = window.adsbygoogle || []).push({});</script> -->"
    )


FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'%3E"
           "%3Crect width='64' height='64' rx='14' fill='%230b63ce'/%3E"
           "%3Ctext x='32' y='45' font-size='40' font-family='Arial,sans-serif' font-weight='bold' text-anchor='middle' fill='%23fff'%3EP%3C/text%3E%3C/svg%3E")


def render_page(*, rel: str, title: str, desc: str, canon_path: str, site_url: str,
                body: str, jsonld=None, og_type: str = "website", robots: str = "index,follow",
                extra_head: str = "") -> str:
    canonical = site_url + canon_path
    ld = ""
    if jsonld:
        for obj in (jsonld if isinstance(jsonld, list) else [jsonld]):
            ld += ('\n<script type="application/ld+json">'
                   + json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "</script>")
    head = f"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<meta name="robots" content="{robots}">
<link rel="canonical" href="{esc(canonical)}">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="{esc(SITE_NAME)}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(canonical)}">
<meta property="og:locale" content="ko_KR">
<meta name="twitter:card" content="summary">
<meta name="theme-color" content="#0b63ce">
<link rel="icon" href="{FAVICON}">
<link rel="stylesheet" href="{rel}assets/style.css">
{adsense_head_comment()}{extra_head}{ld}
</head>"""
    return f"""{head}
<body data-root="{rel}">
<header class="site-header">
  <div class="container">
    <a class="brand" href="{rel}index.html"><span class="brand-mark" aria-hidden="true">P</span>{esc(SITE_NAME)}</a>
    <nav class="site-nav" aria-label="주요 메뉴">
      <a href="{rel}region/index.html">지역별 주차장</a>
      <a href="{rel}free/index.html">무료 주차장</a>
      <a href="{rel}about.html">소개</a>
    </nav>
    <form class="header-search" data-search-form role="search" action="{rel}index.html" method="get">
      <input type="search" name="q" placeholder="주차장·지역 검색" aria-label="주차장 검색">
      <button type="submit">검색</button>
    </form>
  </div>
</header>
<main id="main">
<div class="container">
{body}
</div>
</main>
<footer class="site-footer">
  <div class="container">
    <div class="f-links">
      <a href="{rel}index.html">홈</a>
      <a href="{rel}region/index.html">지역별 주차장</a>
      <a href="{rel}free/index.html">무료 주차장</a>
      <a href="{rel}about.html">사이트 소개</a>
      <a href="{rel}terms.html">이용약관</a>
      <a href="{rel}privacy.html">개인정보처리방침</a>
    </div>
    <p>데이터 출처: {esc(ATTR_SOURCE)}. 실제 주차요금·운영시간은 현장 안내를 확인하세요.</p>
    <p class="f-biz">{esc(SITE_NAME)}는 공공데이터를 자동으로 정리해 제공하는 정보 서비스입니다. · 운영: {esc(BIZ_NAME)} · 대표: {esc(BIZ_CEO)} · 사업자등록번호: {esc(BIZ_REG_NO)} · 문의: {esc(CONTACT_EMAIL)}</p>
  </div>
</footer>
<script src="{rel}assets/app.js" defer></script>
</body>
</html>
"""


def breadcrumb_ld(site_url: str, trail):
    items = []
    for i, (name, path) in enumerate(trail, start=1):
        items.append({"@type": "ListItem", "position": i, "name": name, "item": site_url + path})
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": items}


def crumb_html(rel: str, trail) -> str:
    """trail: [(label, href or None)] — 마지막 항목은 현재 페이지"""
    parts = []
    for i, (label, href) in enumerate(trail):
        if href is None or i == len(trail) - 1:
            parts.append(f'<span aria-current="page">{esc(label)}</span>')
        else:
            parts.append(f'<a href="{rel}{href}">{esc(label)}</a>')
    return '<nav class="breadcrumb" aria-label="현재 위치">' + " › ".join(parts) + "</nav>"


# ---------------------------------------------------------------------------
# 사이트 빌더
# ---------------------------------------------------------------------------
class SiteBuilder:
    def __init__(self, data: dict, site_url: str, out_dir: pathlib.Path):
        self.meta = data["meta"]
        self.items = data["items"]
        site_url = (site_url or "").strip() or DEFAULT_SITE_URL
        self.site_url = site_url if site_url.endswith("/") else site_url + "/"
        self.out = out_dir
        self.today = dt.datetime.now(KST).strftime("%Y-%m-%d")
        self.by_sido = defaultdict(list)          # sido_slug -> items
        self.by_sgg = defaultdict(list)           # (sido_slug, sgg_slug) -> items
        self.sido_index = {}                      # sido_slug -> meta entry
        self.sgg_index = {}                       # (sido_slug, sgg_slug) -> meta entry
        self.sitemap = []                         # (path, priority)
        for it in self.items:
            self.by_sido[it["sido_slug"]].append(it)
            self.by_sgg[(it["sido_slug"], it["sigungu_slug"])].append(it)
        for s in self.meta["by_sido"]:
            self.sido_index[s["slug"]] = s
        for r in self.meta["regions"]:
            self.sgg_index[(r["sido_slug"], r["sigungu_slug"])] = r
        # 시군구 내 주변 주차장 캐시
        self.nearby = {}
        self.slug_to_item = {it["slug"]: it for it in self.items}

    # -- 공통 통계 ------------------------------------------------------
    @property
    def total(self): return self.meta["total"]
    @property
    def counts(self): return self.meta["counts"]

    def write(self, rel_path: str, text: str):
        p = self.out / rel_path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def stat(self, n, lbl, suffix="곳"):
        return f'<div class="stat"><div class="num">{fmt_int(n)}{suffix}</div><div class="lbl">{esc(lbl)}</div></div>'

    # -- 홈 ------------------------------------------------------------
    def build_home(self):
        c = self.counts
        top_by_spaces = sorted(self.items, key=lambda x: -(x["spaces"] or 0))[:10]
        top_free_sgg = sorted(self.meta["regions"], key=lambda r: -r["free"])[:12]

        sido_tiles = []
        max_count = max(s["count"] for s in self.meta["by_sido"])
        for s in self.meta["by_sido"]:
            pct = round(s["count"] / max_count * 100)
            sido_tiles.append(
                f'<a class="tile" href="region/{s["slug"]}/index.html">'
                f'<div class="t-name">{esc(s["name"])}</div>'
                f'<div class="t-meta">주차장 {fmt_int(s["count"])}곳 · 무료 {fmt_int(s["free"])}곳</div>'
                f'<div class="t-bar"><i style="width:{pct}%"></i></div></a>')

        top_list = "".join(
            f'<li><a href="parking/{q(it["slug"])}.html">{esc(it["name"])}</a>'
            f'<span class="l-meta">{esc(it["sido"])} {esc(it["sigungu"])} · {esc(it["type"] or it["kind"])} · '
            f'주차면수 {fmt_int(it["spaces"])}면 · {esc(fee_short(it))}</span></li>'
            for it in top_by_spaces)

        sgg_tiles = "".join(
            f'<a class="tile" href="region/{r["sido_slug"]}/{r["sigungu_slug"]}/index.html">'
            f'<div class="t-name">{esc(r["sigungu"])}</div>'
            f'<div class="t-meta">{esc(r["sido"])} · 무료 {fmt_int(r["free"])}곳 / 전체 {fmt_int(r["count"])}곳</div></a>'
            for r in top_free_sgg)

        body = f"""
<section class="hero">
  <h1>전국 공영주차장·주차요금 한눈에</h1>
  <p>전국 {fmt_int(self.total)}곳 주차장의 요금·운영시간·주차면수·위치를 지역별로 정리했습니다. 공공데이터 기준일 {esc(self.meta['ref_date_max'])}.</p>
</section>

<div class="search-box">
  <label for="home-search" class="small muted">주차장 이름 또는 지역으로 찾기</label>
  <input id="home-search" type="search" placeholder="예: 강서구, 해운대, 화곡" autocomplete="off">
</div>
<p id="home-search-status" class="filter-status" aria-live="polite"></p>
<ul id="home-results" class="search-results"></ul>

<div class="stats">
  {self.stat(self.total, "전국 주차장")}
  {self.stat(c["free"], "무료 주차장")}
  {self.stat(c["all_day"], "24시간 개방")}
  {self.stat(c["spaces_total"], "총 주차면수", "면")}
</div>

<div class="btn-row">
  <a class="btn btn-primary" href="region/index.html">지역별로 찾기</a>
  <a class="btn" href="free/index.html">무료 주차장 모아보기</a>
</div>

{ad_slot("홈 상단 배너")}

<h2 class="section-title">시도별 주차장 정보</h2>
<div class="grid grid-sido">
{''.join(sido_tiles)}
</div>

{ad_slot("홈 중단 배너")}

<h2 class="section-title">주차면수가 많은 주차장 TOP 10</h2>
<div class="card"><ul class="link-list">{top_list}</ul></div>

<h2 class="section-title">무료 주차장이 많은 지역</h2>
<div class="grid grid-sgg">{sgg_tiles}</div>

<h2 class="section-title">파킹노트 이용 안내</h2>
<div class="card">
<p>{esc(SITE_NAME)}는 공공데이터포털의 <strong>전국주차장정보표준데이터</strong>(국토교통부·지방자치단체 제공)를 매일 자동으로 내려받아 정리하는 주차장 정보 사이트입니다. 지방자치단체가 관리하는 공영·민영 주차장(노상·노외·부설)의 위치, 주차면수, 운영요일·시간, 주차요금, 결제방법, 장애인전용주차구역 유무 등을 한곳에서 비교할 수 있습니다.</p>
<p>원하는 지역의 시·군·구 페이지에서 <strong>무료·유료</strong>, <strong>노외·노상·부설</strong>, <strong>24시간 개방</strong> 조건으로 목록을 걸러 볼 수 있고, 각 주차장 상세 페이지에서는 요금표와 운영시간, 카카오맵·네이버지도 길찾기 링크, 주차요금 계산기를 제공합니다.</p>
<p class="small muted">※ 주차요금과 운영시간은 지자체가 공개한 데이터 기준일({esc(self.meta['ref_date_min'])} ~ {esc(self.meta['ref_date_max'])}) 시점의 정보이며, 현장 사정에 따라 달라질 수 있습니다. 방문 전 관리기관에 확인하시기 바랍니다.</p>
</div>

{ad_slot("홈 하단 배너")}
"""
        jsonld = [
            {"@context": "https://schema.org", "@type": "WebSite", "name": SITE_NAME, "url": self.site_url,
             "description": f"전국 공영주차장·주차요금·운영시간 정보 — {SITE_TAGLINE}", "inLanguage": "ko-KR",
             "potentialAction": {"@type": "SearchAction",
                                  "target": {"@type": "EntryPoint", "urlTemplate": self.site_url + "index.html?q={search_term_string}"},
                                  "query-input": "required name=search_term_string"}},
            breadcrumb_ld(self.site_url, [("홈", "index.html")]),
        ]
        title = f"{SITE_NAME} — {SITE_TAGLINE} | 전국 {fmt_int(self.total)}곳 주차장 요금·운영시간"
        desc = (f"전국 {fmt_int(self.total)}곳 공영·민영 주차장의 주차요금·운영시간·주차면수·위치를 지역별로 정리. "
                f"무료 주차장 {fmt_int(c['free'])}곳, 24시간 개방 {fmt_int(c['all_day'])}곳. 공공데이터 기준일 {self.meta['ref_date_max']}.")
        self.write("index.html", render_page(rel="./", title=title, desc=desc, canon_path="index.html",
                                             site_url=self.site_url, body=body, jsonld=jsonld))
        self.sitemap.append(("index.html", "1.0"))

    # -- 지역 인덱스 -----------------------------------------------------
    def build_region_index(self):
        tiles = []
        max_count = max(s["count"] for s in self.meta["by_sido"])
        for s in self.meta["by_sido"]:
            pct = round(s["count"] / max_count * 100)
            sggs = [r for r in self.meta["regions"] if r["sido_slug"] == s["slug"]]
            tiles.append(
                f'<a class="tile" href="{s["slug"]}/index.html">'
                f'<div class="t-name">{esc(s["name"])}</div>'
                f'<div class="t-meta">주차장 {fmt_int(s["count"])}곳 · 무료 {fmt_int(s["free"])}곳 · {len(sggs)}개 시군구</div>'
                f'<div class="t-bar"><i style="width:{pct}%"></i></div></a>')
        body = f"""
{crumb_html("./", [("홈", "index.html"), ("지역별 주차장", None)])}
<h1 class="page-title">전국 지역별 주차장 찾기</h1>
<p class="lead">16개 시·도, {len(self.meta['regions'])}개 시·군·구별로 공영·민영 주차장의 주차요금과 운영시간을 정리했습니다. 지역을 선택하면 해당 지역 주차장 목록과 상세 정보를 볼 수 있습니다.</p>
<div class="grid grid-sido">
{''.join(tiles)}
</div>
{ad_slot("지역 인덱스 하단")}
"""
        jsonld = [breadcrumb_ld(self.site_url, [("홈", "index.html"), ("지역별 주차장", "region/index.html")])]
        self.write("region/index.html", render_page(
            rel="../", title=f"지역별 주차장 찾기 — 시도·시군구별 공영주차장 목록 | {SITE_NAME}",
            desc=f"전국 16개 시도 {len(self.meta['regions'])}개 시군구의 공영·민영 주차장 목록. 지역별 주차요금·운영시간·무료 주차장 정보를 한눈에.",
            canon_path="region/index.html", site_url=self.site_url, body=body, jsonld=jsonld))
        self.sitemap.append(("region/index.html", "0.8"))

    # -- 시도 페이지 -----------------------------------------------------
    def build_sido_pages(self):
        sido_links_all = "".join(
            f'<a class="badge badge-kind" href="../{s["slug"]}/index.html">{esc(s["name"])}</a> '
            for s in self.meta["by_sido"])
        for s in self.meta["by_sido"]:
            slug = s["slug"]
            items = self.by_sido[slug]
            sggs = sorted([r for r in self.meta["regions"] if r["sido_slug"] == slug], key=lambda r: -r["count"])
            tiles = "".join(
                f'<a class="tile" href="{r["sigungu_slug"]}/index.html">'
                f'<div class="t-name">{esc(r["sigungu"])}</div>'
                f'<div class="t-meta">주차장 {fmt_int(r["count"])}곳 · 무료 {fmt_int(r["free"])}곳 · {fmt_int(r["spaces"])}면</div></a>'
                for r in sggs)
            top = sorted(items, key=lambda x: -(x["spaces"] or 0))[:15]
            top_list = "".join(
                f'<li><a href="../../parking/{q(it["slug"])}.html">{esc(it["name"])}</a>'
                f'<span class="l-meta">{esc(it["sigungu"])} · {esc(it["type"] or it["kind"])} · 주차면수 {fmt_int(it["spaces"])}면 · {esc(fee_short(it))}</span></li>'
                for it in top)
            free_sggs = sorted(sggs, key=lambda r: -r["free"])[:6]
            free_list = "".join(
                f'<li><a href="{r["sigungu_slug"]}/index.html">{r["sigungu"]} 무료 주차장</a>'
                f'<span class="l-meta">무료 {fmt_int(r["free"])}곳 / 전체 {fmt_int(r["count"])}곳</span></li>'
                for r in free_sggs)
            body = f"""
{crumb_html("../../", [("홈", "index.html"), ("지역별 주차장", "region/index.html"), (s["name"], None)])}
<h1 class="page-title">{esc(s["name"])} 공영주차장 목록 — 시군구별 주차요금·운영시간</h1>
<p class="lead">{esc(s["name"])}에는 공공데이터 기준 주차장 <strong>{fmt_int(s["count"])}곳</strong>이 등록되어 있습니다. 이 중 무료 주차장은 {fmt_int(s["free"])}곳, 24시간 개방 주차장은 {fmt_int(s["all_day"])}곳이며, 총 주차면수는 {fmt_int(s["spaces"])}면입니다. 시·군·구를 선택해 주차장 목록을 확인하세요.</p>
<div class="stats">
  {self.stat(s["count"], "주차장")}
  {self.stat(s["free"], "무료 주차장")}
  {self.stat(s["all_day"], "24시간 개방")}
  {self.stat(s["spaces"], "총 주차면수", "면")}
</div>
{ad_slot(s["name"] + " 상단 배너")}
<h2 class="section-title">시군구별 주차장 ({len(sggs)}개 지역)</h2>
<div class="grid grid-sgg">
{tiles}
</div>
{ad_slot(s["name"] + " 중단 배너")}
<h2 class="section-title">{esc(s["name"])} 주차면수가 많은 주차장 TOP 15</h2>
<div class="card"><ul class="link-list">{top_list}</ul></div>
<h2 class="section-title">{esc(s["name"])} 무료 주차장이 많은 지역</h2>
<div class="card"><ul class="link-list">{free_list}</ul></div>
<h2 class="section-title">다른 지역 바로가기</h2>
<div class="card"><p class="small">{sido_links_all}</p></div>
"""
            jsonld = [
                breadcrumb_ld(self.site_url, [("홈", "index.html"), ("지역별 주차장", "region/index.html"),
                                              (s["name"], f"region/{slug}/index.html")]),
                {"@context": "https://schema.org", "@type": "CollectionPage", "name": f"{s['name']} 주차장 목록",
                 "url": self.site_url + f"region/{slug}/index.html", "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": self.site_url}},
            ]
            title = f"{s['name']} 공영주차장 목록 — 시군구별 주차요금·운영시간 | {SITE_NAME}"
            desc = (f"{s['name']} 주차장 {fmt_int(s['count'])}곳(무료 {fmt_int(s['free'])}곳, 24시간 {fmt_int(s['all_day'])}곳, 총 {fmt_int(s['spaces'])}면). "
                    f"시군구별 주차요금·운영시간·주차면수 비교.")
            self.write(f"region/{slug}/index.html", render_page(
                rel="../../", title=title, desc=desc, canon_path=f"region/{slug}/index.html",
                site_url=self.site_url, body=body, jsonld=jsonld))
            self.sitemap.append((f"region/{slug}/index.html", "0.8"))

    # -- 시군구 페이지 ----------------------------------------------------
    def build_sgg_pages(self):
        for r in self.meta["regions"]:
            sido_slug, sgg_slug = r["sido_slug"], r["sigungu_slug"]
            items = sorted(self.by_sgg[(sido_slug, sgg_slug)], key=lambda x: (-(x["spaces"] or 0), x["name"]))
            sid = self.sido_index[sido_slug]
            rel = "../../../"
            # 같은 시도 형제 지역
            siblings = sorted([x for x in self.meta["regions"] if x["sido_slug"] == sido_slug and x["sigungu_slug"] != sgg_slug],
                              key=lambda x: -x["count"])[:24]
            sib_html = "".join(
                f'<a class="badge badge-kind" href="../{x["sigungu_slug"]}/index.html">{esc(x["sigungu"])}</a> '
                for x in siblings)

            rows = []
            for it in items:
                lbl, cls = fee_badge(it)
                fk = fee_kind(it)
                kind_c = esc(it["kind"] or "-")
                rows.append(
                    f'<tr data-row data-search="{esc((it["name"] + " " + it["addr"] + " " + it["org"]).lower())}" '
                    f'data-kind="{esc(it["kind"])}" data-type="{esc(it["type"])}" data-fee="{fk}" data-allday="{"Y" if it["all_day"] else "N"}">'
                    f'<td><a class="lot-name" href="{rel}parking/{q(it["slug"])}.html">{esc(it["name"])}</a>'
                    f'<span class="lot-addr">{esc(it["addr"])}</span></td>'
                    f'<td class="nowrap"><span class="badge badge-kind">{kind_c}</span></td>'
                    f'<td class="nowrap">{esc(it["type"] or "-")}</td>'
                    f'<td class="nowrap">{fmt_int(it["spaces"]) if it["spaces"] else "-"}</td>'
                    f'<td><span class="badge {cls}">{esc(lbl)}</span><span class="lot-addr">{esc(fee_short(it))}</span></td>'
                    f'<td class="nowrap">{esc(hours_short(it))}</td>'
                    f'</tr>')

            head_title = f"{r['sigungu']} 주차장 목록 — 주차요금·운영시간·주차면수"
            body = f"""
{crumb_html(rel, [("홈", "index.html"), ("지역별 주차장", "region/index.html"),
                  (sid["name"], f"region/{sido_slug}/index.html"), (r["sigungu"], None)])}
<h1 class="page-title">{esc(r['sigungu'])} 주차장 목록 — 주차요금·운영시간·주차면수 ({fmt_int(r['count'])}곳)</h1>
<p class="lead">{esc(sid['name'])} {esc(r['sigungu'])}의 공영·민영 주차장 <strong>{fmt_int(r['count'])}곳</strong>을 모았습니다. 무료 주차장 {fmt_int(r['free'])}곳, 24시간 개방 {fmt_int(r['all_day'])}곳, 총 주차면수 {fmt_int(r['spaces'])}면입니다. 아래 목록에서 주차장명·주소로 검색하거나 무료·유료, 주차장 유형, 24시간 개방 조건으로 걸러 볼 수 있습니다.</p>
<div class="stats">
  {self.stat(r["count"], f"{r['sigungu']} 주차장")}
  {self.stat(r["free"], "무료 주차장")}
  {self.stat(r["all_day"], "24시간 개방")}
  {self.stat(r["spaces"], "총 주차면수", "면")}
</div>
{ad_slot(r["sigungu"] + " 상단 배너")}
<div class="filter-bar">
  <input id="filter-q" type="search" placeholder="주차장명·주소 검색" aria-label="목록 검색">
  <div class="row">
    <select id="filter-kind" aria-label="주차장 구분">
      <option value="">구분: 전체</option>
      <option value="공영">공영</option>
      <option value="민영">민영</option>
    </select>
    <select id="filter-type" aria-label="주차장 유형">
      <option value="">유형: 전체</option>
      <option value="노외">노외</option>
      <option value="노상">노상</option>
      <option value="부설">부설</option>
    </select>
  </div>
  <div class="row">
    <select id="filter-fee" aria-label="요금">
      <option value="">요금: 전체</option>
      <option value="free">무료</option>
      <option value="paid">유료</option>
      <option value="mixed">혼합</option>
    </select>
    <label class="filter-check"><input type="checkbox" id="filter-24"> 24시간만</label>
  </div>
</div>
<p id="filter-count" class="filter-status" aria-live="polite"></p>
<div class="table-wrap" data-filter-scope>
<table>
  <thead><tr><th>주차장명 / 주소</th><th>구분</th><th>유형</th><th>주차면수</th><th>요금</th><th>운영시간</th></tr></thead>
  <tbody>
{''.join(rows)}
  </tbody>
</table>
</div>
<p id="filter-empty" class="notice" style="display:none">조건에 맞는 주차장이 없습니다. 검색어나 필터를 바꿔 보세요.</p>
{ad_slot(r["sigungu"] + " 목록 하단 배너")}
<h2 class="section-title">{esc(sid['name'])} 다른 시군구 주차장</h2>
<div class="card"><p class="small">{sib_html}</p></div>
<p class="small muted">※ 요금·운영시간은 지자체가 공개한 데이터 기준일(최신 {esc(self.meta['ref_date_max'])}) 시점 기준이며, 실제와 다를 수 있습니다. 방문 전 관리기관({esc(r['sigungu'])} 등)에 확인하세요. 출처: {esc(ATTR_SOURCE)}.</p>
"""
            jsonld = [
                breadcrumb_ld(self.site_url, [("홈", "index.html"), ("지역별 주차장", "region/index.html"),
                                              (sid["name"], f"region/{sido_slug}/index.html"),
                                              (r["sigungu"], f"region/{sido_slug}/{sgg_slug}/index.html")]),
                {"@context": "https://schema.org", "@type": "CollectionPage",
                 "name": f"{r['sigungu']} 주차장 목록", "url": self.site_url + f"region/{sido_slug}/{sgg_slug}/index.html",
                 "isPartOf": {"@type": "WebSite", "name": SITE_NAME, "url": self.site_url},
                 "mainEntity": {"@type": "ItemList", "numberOfItems": len(items),
                                "itemListElement": [
                                    {"@type": "ListItem", "position": i + 1, "name": it["name"],
                                     "url": self.site_url + f"parking/{q(it['slug'])}.html"}
                                    for i, it in enumerate(items[:20])]}},
            ]
            title = f"{head_title} | {r['sigungu']} {fmt_int(r['count'])}곳 | {SITE_NAME}"
            desc = (f"{sid['name']} {r['sigungu']} 주차장 {fmt_int(r['count'])}곳 (무료 {fmt_int(r['free'])}곳, "
                    f"24시간 {fmt_int(r['all_day'])}곳, 총 {fmt_int(r['spaces'])}면). 주차장별 주차요금·운영시간·주차면수·주소를 한눈에.")
            self.write(f"region/{sido_slug}/{sgg_slug}/index.html", render_page(
                rel=rel, title=title, desc=desc, canon_path=f"region/{sido_slug}/{sgg_slug}/index.html",
                site_url=self.site_url, body=body, jsonld=jsonld))
            self.sitemap.append((f"region/{sido_slug}/{sgg_slug}/index.html", "0.6"))

    # -- 상세 페이지 -----------------------------------------------------
    def compute_nearby(self):
        for key, items in self.by_sgg.items():
            with_xy = [x for x in items if x["lat"] is not None and x["lng"] is not None]
            for it in items:
                cands = []
                if it["lat"] is not None and it["lng"] is not None and len(with_xy) > 1:
                    for o in with_xy:
                        if o["slug"] == it["slug"]:
                            continue
                        cands.append((distance_m(it["lat"], it["lng"], o["lat"], o["lng"]), o))
                    cands.sort(key=lambda t: t[0])
                    self.nearby[it["slug"]] = cands[:6]
                else:
                    others = [o for o in items if o["slug"] != it["slug"]]
                    others.sort(key=lambda o: (-(o["spaces"] or 0), o["name"]))
                    self.nearby[it["slug"]] = [(None, o) for o in others[:6]]

    def build_detail_pages(self):
        self.compute_nearby()
        # 제목 중복 제거: 같은 이름·지역 주차장이 여럿이면 주소 일부를 제목에 넣는다
        def base_title(it):
            nm = it["name"]
            t = f"{nm} 주차요금·운영시간·주차면수 ({it['sigungu']} {it['type'] or it['kind']}주차장) | {SITE_NAME}"
            return t if len(t) <= 80 else f"{nm} 주차요금·운영시간 ({it['sigungu']} {it['type'] or it['kind']}주차장) | {SITE_NAME}"
        def loc_short(it):
            toks = (it["road_addr"] or it["jibun_addr"] or "").split()
            rest = [x for x in toks if x not in (it["sido"], it["sigungu"]) and x != it["name"]]
            return " ".join(rest[:2])
        counts = defaultdict(int)
        for it in self.items:
            counts[base_title(it)] += 1
        self.detail_titles = {}
        alt_counts = defaultdict(int)
        for it in self.items:
            bt = base_title(it)
            if counts[bt] == 1:
                self.detail_titles[it["slug"]] = bt
            else:
                ls = loc_short(it)
                alt = f"{it['name']} ({it['sigungu']} {ls}) 주차요금·운영시간·주차면수 | {SITE_NAME}" if ls else \
                    f"{it['name']} ({it['sigungu']} 주차장) 주차요금·운영시간·주차면수 | {SITE_NAME}"
                alt_counts[alt] += 1
                self.detail_titles[it["slug"]] = alt
        for it in self.items:
            alt = self.detail_titles[it["slug"]]
            if alt_counts.get(alt, 0) > 1:
                self.detail_titles[it["slug"]] = alt[:-len(f" | {SITE_NAME}")] + f" ({it['slug']}) | {SITE_NAME}"
        for idx, it in enumerate(self.items):
            sid = self.sido_index[it["sido_slug"]]
            sgg_meta = self.sgg_index[(it["sido_slug"], it["sigungu_slug"])]
            rel = "../"
            lbl, cls = fee_badge(it)
            fk = fee_kind(it)

            # 운영시간 표
            days = days_of(it)
            hrows = []
            if "평일" in days or not days:
                hrows.append(("평일", hours_text(it["wd_open"], it["wd_close"])))
            if "토요일" in days:
                hrows.append(("토요일", hours_text(it["sat_open"], it["sat_close"])))
            if "공휴일" in days:
                hrows.append(("공휴일", hours_text(it["hol_open"], it["hol_close"])))
            hours_html = "".join(f'<tr><th>{d} 운영시간</th><td>{esc(t)}</td></tr>' for d, t in hrows) if hrows else \
                '<tr><th>운영시간</th><td>정보 없음</td></tr>'

            def row(label, val):
                return f'<tr><th>{esc(label)}</th><td>{val}</td></tr>' if val not in (None, "") else ""

            addr_cell = esc(it["road_addr"]) if it["road_addr"] else ""
            if it["jibun_addr"] and it["jibun_addr"] != it["road_addr"]:
                addr_cell = (addr_cell + ("<br>" if addr_cell else "") + '<span class="small muted">지번: ' + esc(it["jibun_addr"]) + "</span>")
            info_rows = []
            info_rows.append(row("주소", addr_cell or esc(it["addr"]) or "-"))
            info_rows.append(row("주차장 구분", esc(it["kind"] or "-")))
            info_rows.append(row("주차장 유형", esc(it["type"] or "-")))
            info_rows.append(row("주차구획수", (fmt_int(it["spaces"]) + "면") if it["spaces"] is not None else ""))
            info_rows.append(row("급지구분", (esc(it["grade"]) + "급지") if (it.get("grade") or "").isdigit() else esc(it["grade"])))
            info_rows.append(row("부제(요일제) 시행", esc(it["restrict"])))
            info_rows.append(row("운영요일", esc(it["oper_days"])))
            info_rows.append("".join(f'<tr><th>{d} 운영시간</th><td>{esc(t)}</td></tr>' for d, t in hrows) if hrows else "")
            info_rows.append(row("요금정보", esc(it["fee"])))
            if it.get("base_min") and it.get("base_fee") is not None:
                info_rows.append(row("주차기본시간 / 기본요금", f"{fmt_int(it['base_min'])}분 / {fmt_won(it['base_fee'])}"))
            if it.get("add_min") and it.get("add_fee"):
                info_rows.append(row("추가단위시간 / 추가요금", f"{fmt_int(it['add_min'])}분 / {fmt_won(it['add_fee'])}"))
            if it.get("day_fee"):
                hrs = f" (적용시간 {fmt_int(it['day_hours'])}시간)" if it.get("day_hours") else ""
                info_rows.append(row("1일 주차권", fmt_won(it["day_fee"]) + hrs))
            if it.get("month_fee"):
                info_rows.append(row("월 정기권 요금", fmt_won(it["month_fee"])))
            info_rows.append(row("결제방법", esc(it["pay"])))
            info_rows.append(row("특기사항", esc(it["note"])))
            info_rows.append(row("관리기관", esc(it["org"])))
            if it.get("tel"):
                info_rows.append(row("전화번호", f'<a href="tel:{esc(it["tel"].replace(" ", ""))}">{esc(it["tel"])}</a>'))
            if it.get("disabled"):
                info_rows.append(row("장애인전용주차구역", "보유" if it["disabled"] == "Y" else "없음"))
            info_rows.append(row("데이터 기준일", esc(it["ref_date"])))
            if it.get("lat") is not None and it.get("lng") is not None:
                info_rows.append(row("위도 / 경도", f"{it['lat']}, {it['lng']}"))

            # 지도 링크 (외부)
            q_name = f"{it['name']} {it['sigungu']}"
            kakao_search = "https://map.kakao.com/link/search/" + quote(q_name)
            naver_search = "https://map.naver.com/p/search/" + quote(f"{it['name']} {it['addr']}")
            map_btns = [
                f'<a class="btn btn-kakao" href="{esc(kakao_search)}" target="_blank" rel="noopener noreferrer">카카오맵에서 보기</a>',
                f'<a class="btn btn-naver" href="{esc(naver_search)}" target="_blank" rel="noopener noreferrer">네이버 지도에서 보기</a>',
            ]
            if it.get("lat") is not None and it.get("lng") is not None:
                kakao_route = f"https://map.kakao.com/link/to/{quote(it['name'])},{it['lat']},{it['lng']}"
                map_btns.append(f'<a class="btn" href="{esc(kakao_route)}" target="_blank" rel="noopener noreferrer">카카오맵 길찾기</a>')

            # 주차요금 계산기
            calc_html = ""
            if (not it["is_free"]) and it.get("base_min") and it.get("base_fee") is not None and it.get("add_min") and it.get("add_fee"):
                calc_html = f"""
<section class="card" data-calc data-base-min="{it['base_min']}" data-base-fee="{it['base_fee']}" data-add-min="{it['add_min']}" data-add-fee="{it['add_fee']}" data-day-hours="{it.get('day_hours') or 0}" data-day-fee="{it.get('day_fee') or 0}">
  <h2 class="section-title" style="margin-top:0">주차요금 계산기</h2>
  <div class="calc">
    <label for="calc-min">주차 시간</label>
    <input id="calc-min" type="number" min="0" step="5" inputmode="numeric" placeholder="분"> <span>분</span>
  </div>
  <div class="calc-result" id="calc-out" aria-live="polite"></div>
  <p class="calc-note">기본 {fmt_int(it['base_min'])}분 {fmt_won(it['base_fee'])} + {fmt_int(it['add_min'])}분마다 {fmt_won(it['add_fee'])} 기준의 예상 금액입니다. 실제 요금은 현장 안내를 확인하세요.</p>
</section>"""

            # 주변 주차장
            nb = self.nearby.get(it["slug"], [])
            nb_list = ""
            if nb:
                lis = []
                for dist, o in nb:
                    d_txt = f" · 약 {fmt_dist(dist)}" if dist is not None else ""
                    olbl, ocls = fee_badge(o)
                    lis.append(
                        f'<li><a href="{q(o["slug"])}.html">{esc(o["name"])}</a>'
                        f'<span class="l-meta">{esc(o["addr"])}{d_txt} · {esc(o["type"] or o["kind"])} · '
                        f'{fmt_int(o["spaces"]) if o["spaces"] else "-"}면 · <span class="badge {ocls}">{esc(olbl)}</span></span></li>')
                nb_list = f'<section class="card"><h2 class="section-title" style="margin-top:0">주변 주차장 (같은 {esc(it["sigungu"])})</h2><ul class="link-list">{"".join(lis)}</ul></section>'

            badge_html = [f'<span class="badge badge-kind">{esc(it["kind"] or "주차장")}</span>',
                          f'<span class="badge badge-gray">{esc(it["type"] or "유형 미상")}</span>',
                          f'<span class="badge {cls}">{esc(lbl)}</span>']
            if it["all_day"]:
                badge_html.append('<span class="badge badge-free">24시간 개방</span>')
            if it["disabled"] == "Y":
                badge_html.append('<span class="badge badge-gray">장애인전용구역 보유</span>')
            if it["spaces"]:
                badge_html.append(f'<span class="badge badge-gray">주차면수 {fmt_int(it["spaces"])}면</span>')

            # 페이지 제목: 주차장명이 이미 '주차장'을 포함하면 그대로
            name_s = it["name"]
            h1_s = name_s if "주차장" in name_s else f"{name_s} 주차장"
            title = self.detail_titles[it["slug"]]
            desc = (f"{it['sido']} {it['sigungu']} {name_s}({it['kind'] or '주차장'}·{it['type'] or '기타'}) · "
                    f"주차요금 {fee_short(it)} · 운영 {hours_short(it)} · "
                    f"주차면수 {fmt_int(it['spaces']) if it['spaces'] else '정보 없음'}면 · {it['addr']}")
            if len(desc) > 165:
                desc = desc[:162].rstrip() + "…"

            body = f"""
{crumb_html(rel, [("홈", "index.html"), ("지역별 주차장", "region/index.html"),
                  (sid["name"], f"region/{it['sido_slug']}/index.html"),
                  (it["sigungu"], f"region/{it['sido_slug']}/{it['sigungu_slug']}/index.html"),
                  (name_s, None)])}
<h1 class="page-title">{esc(h1_s)}</h1>
<div class="badges">{''.join(badge_html)}</div>
<p class="lead">{esc(it['sido'])} {esc(it['sigungu'])} · {esc(it['addr'])}</p>

<section class="card">
  <h2 class="section-title" style="margin-top:0">주차장 기본 정보</h2>
  <div class="table-wrap"><table class="info">
    <tbody>
    {''.join(info_rows)}
    </tbody>
  </table></div>
  <p class="small" style="margin-top:10px">{esc(fee_sentence(it))}</p>
</section>

{ad_slot("상세 정보 아래 배너")}

<section class="card">
  <h2 class="section-title" style="margin-top:0">지도로 찾기</h2>
  <div class="btn-row">{''.join(map_btns)}</div>
  <p class="small muted">지도 앱에서 위치를 확인하고 길찾기를 이용할 수 있습니다. (외부 사이트로 이동합니다)</p>
</section>

{calc_html}

{nb_list}

<section class="card">
  <h2 class="section-title" style="margin-top:0">데이터 출처 및 안내</h2>
  <p class="small">이 페이지는 공공데이터포털의 <a href="{DATASET_PAGE}" target="_blank" rel="noopener">전국주차장정보표준데이터</a>(국토교통부·지방자치단체, 이용허락범위: 출처 표시)를 바탕으로 자동 생성되었습니다. 데이터 기준일 {esc(it['ref_date'] or self.meta['ref_date_max'])}.</p>
  <p class="small muted">주차요금·운영시간·주차면수는 현장 사정에 따라 달라질 수 있으므로 이용 전 관리기관에 확인하시기 바랍니다.</p>
</section>

{ad_slot("상세 하단 배너")}
"""
            canon = f"parking/{q(it['slug'])}.html"
            jsonld = [
                breadcrumb_ld(self.site_url, [("홈", "index.html"), ("지역별 주차장", "region/index.html"),
                                              (sid["name"], f"region/{it['sido_slug']}/index.html"),
                                              (it["sigungu"], f"region/{it['sido_slug']}/{it['sigungu_slug']}/index.html"),
                                              (name_s, canon)]),
                self._parking_ld(it, canon, desc),
            ]
            self.write(canon, render_page(rel=rel, title=title, desc=desc, canon_path=canon,
                                          site_url=self.site_url, body=body, jsonld=jsonld))
            self.sitemap.append((canon, "0.5"))
            if idx % 3000 == 0 and idx:
                print(f"  ... 상세 {idx:,}/{self.total:,}", flush=True)

    def _parking_ld(self, it, canon, desc):
        ld = {"@context": "https://schema.org", "@type": "ParkingFacility",
              "name": it["name"], "url": self.site_url + canon, "description": desc,
              "address": {"@type": "PostalAddress",
                          "streetAddress": it["road_addr"] or it["jibun_addr"] or it["addr"],
                          "addressLocality": it["sigungu"], "addressRegion": it["sido"], "addressCountry": "KR"}}
        if it.get("lat") is not None and it.get("lng") is not None:
            ld["geo"] = {"@type": "GeoCoordinates", "latitude": it["lat"], "longitude": it["lng"]}
        if it.get("tel"):
            ld["telephone"] = it["tel"]
        if it["all_day"]:
            ld["openingHours"] = "Mo-Su 00:00-23:59"
        ld["isAccessibleForFree"] = bool(it["is_free"])
        if it.get("spaces"):
            ld["maximumAttendeeCapacity"] = it["spaces"]
        return ld

    # -- 무료 주차장 ------------------------------------------------------
    def build_free_page(self):
        c = self.counts
        by_sido_rows = "".join(
            f'<tr><td><a href="../region/{s["slug"]}/index.html">{esc(s["name"])}</a></td>'
            f'<td class="nowrap">{fmt_int(s["count"])}곳</td><td class="nowrap">{fmt_int(s["free"])}곳</td>'
            f'<td class="nowrap">{round(s["free"] / s["count"] * 100) if s["count"] else 0}%</td>'
            f'<td class="nowrap">{fmt_int(s["spaces"])}면</td></tr>'
            for s in self.meta["by_sido"])
        top_free_sgg = sorted(self.meta["regions"], key=lambda r: -r["free"])[:24]
        sgg_tiles = "".join(
            f'<a class="tile" href="../region/{r["sido_slug"]}/{r["sigungu_slug"]}/index.html">'
            f'<div class="t-name">{esc(r["sigungu"])}</div>'
            f'<div class="t-meta">{esc(r["sido"])} · 무료 {fmt_int(r["free"])}곳 / 전체 {fmt_int(r["count"])}곳</div></a>'
            for r in top_free_sgg)
        free_items = [x for x in self.items if x["is_free"]]
        top_free = sorted(free_items, key=lambda x: (-(x["spaces"] or 0), x["name"]))[:30]
        top_list = "".join(
            f'<li><a href="../parking/{q(it["slug"])}.html">{esc(it["name"])}</a>'
            f'<span class="l-meta">{esc(it["sido"])} {esc(it["sigungu"])} · {esc(it["type"] or it["kind"])} · '
            f'주차면수 {fmt_int(it["spaces"])}면 · {esc(hours_short(it))}</span></li>'
            for it in top_free)

        body = f"""
{crumb_html("../", [("홈", "index.html"), ("무료 주차장", None)])}
<h1 class="page-title">무료 주차장 모아보기 — 전국 {fmt_int(c['free'])}곳</h1>
<p class="lead">전국 주차장 {fmt_int(self.total)}곳 가운데 <strong>무료로 이용할 수 있는 주차장 {fmt_int(c['free'])}곳</strong>을 정리했습니다. 시·도별 무료 주차장 수와 무료 주차장이 많은 시군구, 주차면수가 큰 무료 주차장을 확인하세요.</p>
<div class="stats">
  {self.stat(c['free'], "무료 주차장")}
  {self.stat(c['paid'], "유료 주차장")}
  {self.stat(c['mixed'], "무료·유료 혼합")}
  {self.stat(c['all_day'], "24시간 개방")}
</div>
{ad_slot("무료 주차장 상단 배너")}
<h2 class="section-title">시도별 무료 주차장 현황</h2>
<div class="table-wrap"><table>
<thead><tr><th>시도</th><th>전체</th><th>무료</th><th>무료 비율</th><th>총 주차면수</th></tr></thead>
<tbody>{by_sido_rows}</tbody>
</table></div>
<h2 class="section-title">무료 주차장이 많은 시군구</h2>
<div class="grid grid-sgg">{sgg_tiles}</div>
<h2 class="section-title">주차면수가 큰 무료 주차장 TOP 30</h2>
<div class="card"><ul class="link-list">{top_list}</ul></div>
<p class="small muted">※ 각 시군구 페이지의 '요금: 무료' 필터로 해당 지역의 무료 주차장만 따로 볼 수 있습니다. 무료여도 시간 제한이나 부제(요일제)가 있는 경우가 있으니 상세 페이지의 운영시간·부제 시행 정보를 확인하세요.</p>
{ad_slot("무료 주차장 하단 배너")}
"""
        jsonld = [breadcrumb_ld(self.site_url, [("홈", "index.html"), ("무료 주차장", "free/index.html")])]
        self.write("free/index.html", render_page(
            rel="../", title=f"무료 주차장 모아보기 — 전국 {fmt_int(c['free'])}곳 무료 공영주차장 | {SITE_NAME}",
            desc=f"전국 무료 주차장 {fmt_int(c['free'])}곳을 시도·시군구별로 정리. 무료 공영주차장의 위치·주차면수·운영시간·주차요금 정보.",
            canon_path="free/index.html", site_url=self.site_url, body=body, jsonld=jsonld))
        self.sitemap.append(("free/index.html", "0.8"))

    # -- 고정 페이지 (소개/이용약관/개인정보) -------------------------------
    def build_static_pages(self):
        c = self.counts
        m = self.meta
        eff = self.today
        # 소개
        about_body = f"""
{crumb_html("./", [("홈", "index.html"), ("사이트 소개", None)])}
<h1 class="page-title">{esc(SITE_NAME)} 소개</h1>
<p class="lead">{esc(SITE_NAME)}는 전국 공영·민영 주차장의 주차요금, 운영시간, 주차면수, 위치 정보를 한눈에 비교할 수 있도록 정리한 공공데이터 생활정보 사이트입니다.</p>

<section class="card">
<h2 class="section-title" style="margin-top:0">무엇을 제공하나요?</h2>
<ul>
<li><strong>전국 {fmt_int(self.total)}곳</strong> 주차장 정보 (16개 시·도, {len(m['regions'])}개 시·군·구)</li>
<li>주차장별 주차요금(기본요금·추가요금·1일권·월정기권), 운영요일·시간, 주차면수, 결제방법, 부제(요일제) 시행 여부, 장애인전용주차구역 유무</li>
<li>지역별 목록에서 무료·유료, 노외·노상·부설, 24시간 개방 조건으로 거르기</li>
<li>주차장별 카카오맵·네이버 지도 링크와 주차요금 계산기</li>
</ul>
</section>

<section class="card">
<h2 class="section-title" style="margin-top:0">데이터는 어디서 오나요?</h2>
<p>공공데이터포털의 <a href="{DATASET_PAGE}" target="_blank" rel="noopener">전국주차장정보표준데이터</a>(국토교통부·지방자치단체 제공)를 이용합니다. 이용허락범위는 <strong>출처 표시(저작자표시)</strong>이며, 본 사이트는 출처를 표시하고 데이터를 가공해 제공합니다.</p>
<ul>
<li>수집 시각: {esc(m['fetched_at'])} (매일 04:00 KST 자동 갱신)</li>
<li>데이터 기준일: {esc(m['ref_date_min'])} ~ {esc(m['ref_date_max'])}</li>
<li>원본 갱신 주기: 반기(지자체 등록 데이터는 매월 초 병합)</li>
</ul>
<p class="small muted">2026년 7월 전남광주통합특별시 출범에 따라, 원본에 남아 있는 '광주광역시'·'전라남도' 표기 주소는 현 행정구역명인 '전남광주통합특별시'로 통합해 표시합니다. 같은 관리번호로 중복 등록된 주차장은 정보가 많은 1건만 표시합니다.</p>
</section>

<section class="card">
<h2 class="section-title" style="margin-top:0">자주 묻는 질문</h2>
<h3>주차요금이 실제와 다른데요?</h3>
<p>본 사이트의 정보는 지자체가 공개한 표준데이터 기준일 시점의 내용입니다. 요금 인상·운영시간 변경 등은 지자체 데이터 갱신 시점에 따라 시차가 생길 수 있습니다. 방문 전 관리기관에 확인하시기 바랍니다.</p>
<h3>실시간 주차면수(빈자리)를 알 수 있나요?</h3>
<p>전국주차장정보표준데이터는 주차장의 시설 정보(면수·요금·운영시간 등)를 제공하며, 실시간 빈자리 정보는 포함하지 않습니다.</p>
<h3>정보 오류를 알려주고 싶어요</h3>
<p>원본 데이터는 공공데이터포털의 '오류신고 및 문의'를 통해 제보할 수 있으며, 본 사이트 관련 문의는 {esc(CONTACT_EMAIL)}로 보내 주세요.</p>
</section>

<section class="card">
<h2 class="section-title" style="margin-top:0">운영 정보</h2>
<p>운영: {esc(BIZ_NAME)} · 대표: {esc(BIZ_CEO)} · 사업자등록번호: {esc(BIZ_REG_NO)}<br>문의: <a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a></p>
<p class="small muted">본 사이트는 광고(Google AdSense)를 통해 운영 비용을 충당할 수 있습니다. 광고 정책은 <a href="privacy.html">개인정보처리방침</a>을 참고하세요.</p>
</section>
"""
        self.write("about.html", render_page(
            rel="./", title=f"사이트 소개 — {SITE_NAME} 공공데이터 주차장 정보",
            desc=f"{SITE_NAME}는 공공데이터포털 전국주차장정보표준데이터로 전국 주차장의 요금·운영시간·주차면수를 정리하는 정보 사이트입니다.",
            canon_path="about.html", site_url=self.site_url, body=about_body,
            jsonld=[breadcrumb_ld(self.site_url, [("홈", "index.html"), ("사이트 소개", "about.html")])]))
        self.sitemap.append(("about.html", "0.4"))

        # 개인정보처리방침
        privacy_body = f"""
{crumb_html("./", [("홈", "index.html"), ("개인정보처리방침", None)])}
<h1 class="page-title">개인정보처리방침</h1>
<p class="lead">{esc(SITE_NAME)}(이하 "사이트")는 이용자의 개인정보를 소중히 여기며, 관련 법령을 준수합니다. 본 방침은 {eff}부터 적용됩니다.</p>

<section class="card">
<h2 class="section-title" style="margin-top:0">1. 수집하는 개인정보 항목 및 수집 방법</h2>
<p>본 사이트는 회원가입·로그인·댓글 기능이 없는 <strong>정적 정보 제공 사이트</strong>로, 이용자에게 이름·연락처 등 개인정보를 직접 입력받지 않습니다.</p>
<ul>
<li>이용자가 문의 이메일을 보내는 경우: 이메일 주소, 문의 내용 (문의 응대 목적으로만 사용)</li>
<li>자동 수집 정보: 접속 기록(IP 주소, 브라우저 정보, 방문 일시, 이용 페이지) — 호스팅 제공자(GitHub Pages) 및 광고 사업자(Google)가 서비스 제공·통계·광고 목적으로 처리할 수 있음</li>
</ul>
</section>

<section class="card">
<h2 class="section-title" style="margin-top:0">2. 쿠키 및 광고</h2>
<p>본 사이트는 Google AdSense 등 제3자 광고 서비스를 사용할 수 있습니다. Google을 포함한 제3자 광고 사업자는 쿠키를 사용하여 이용자의 이전 방문 기록을 바탕으로 광고를 게재할 수 있습니다.</p>
<ul>
<li>Google의 광고 쿠키 사용을 통해 본 사이트 및 다른 사이트 방문 기록에 기반한 맞춤형 광고가 제공될 수 있습니다.</li>
<li>이용자는 <a href="https://adssettings.google.com" target="_blank" rel="noopener">Google 광고 설정</a>에서 맞춤형 광고를 해제할 수 있으며, <a href="https://www.aboutads.info" target="_blank" rel="noopener">aboutads.info</a> 등에서 제3자 광고 사업자의 쿠키를 거부할 수 있습니다.</li>
<li>브라우저 설정을 통해 쿠키 저장을 거부할 수 있으나, 일부 기능 이용에 제한이 있을 수 있습니다.</li>
</ul>
</section>

<section class="card">
<h2 class="section-title" style="margin-top:0">3. 개인정보의 이용 목적 및 보유 기간</h2>
<p>문의 이메일로 제공된 정보는 문의 응대가 완료된 후 지체 없이 파기합니다. 다만 관련 법령에 따라 보존이 필요한 경우 해당 기간 동안 보관합니다. 자동 수집되는 접속 기록은 호스팅·광고 사업자의 정책에 따라 보관됩니다.</p>
</section>

<section class="card">
<h2 class="section-title" style="margin-top:0">4. 제3자 제공 및 처리 위탁</h2>
<p>본 사이트는 이용자의 개인정보를 제3자에게 판매하거나 제공하지 않습니다. 다만 사이트 운영을 위해 아래 서비스를 이용합니다.</p>
<ul>
<li>호스팅: GitHub Pages (GitHub, Inc.)</li>
<li>광고: Google AdSense (Google LLC) — 승인 후 적용</li>
</ul>
</section>

<section class="card">
<h2 class="section-title" style="margin-top:0">5. 이용자의 권리</h2>
<p>이용자는 자신의 개인정보 열람·정정·삭제·처리 정지를 요구할 수 있으며, 아래 연락처로 요청할 수 있습니다.</p>
</section>

<section class="card">
<h2 class="section-title" style="margin-top:0">6. 개인정보 보호책임자 및 문의처</h2>
<p>운영자: {esc(BIZ_NAME)} ({esc(BIZ_CEO)}) · 사업자등록번호: {esc(BIZ_REG_NO)}<br>이메일: <a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a></p>
<p class="small muted">본 방침은 법령·서비스 변경에 따라 개정될 수 있으며, 변경 시 본 페이지에 공지합니다.</p>
</section>
"""
        self.write("privacy.html", render_page(
            rel="./", title=f"개인정보처리방침 | {SITE_NAME}",
            desc=f"{SITE_NAME} 개인정보처리방침 — 수집 항목, 쿠키·광고(Google AdSense), 개인정보 보호책임자 안내.",
            canon_path="privacy.html", site_url=self.site_url, body=privacy_body,
            jsonld=[breadcrumb_ld(self.site_url, [("홈", "index.html"), ("개인정보처리방침", "privacy.html")])]))
        self.sitemap.append(("privacy.html", "0.3"))

        # 이용약관
        terms_body = f"""
{crumb_html("./", [("홈", "index.html"), ("이용약관", None)])}
<h1 class="page-title">이용약관</h1>
<p class="lead">본 약관은 {esc(SITE_NAME)}(이하 "사이트")의 서비스 이용 조건을 정합니다. 본 약관은 {eff}부터 적용됩니다.</p>

<section class="card">
<h2 class="section-title" style="margin-top:0">제1조 (목적)</h2>
<p>본 약관은 사이트가 제공하는 주차장 정보 조회 서비스의 이용 조건 및 절차, 이용자와 사이트 운영자의 권리·의무를 정하는 것을 목적으로 합니다.</p>
</section>
<section class="card">
<h2 class="section-title" style="margin-top:0">제2조 (서비스의 내용)</h2>
<p>사이트는 공공데이터포털의 전국주차장정보표준데이터를 가공하여 주차장의 위치, 주차요금, 운영시간, 주차면수 등의 정보를 제공합니다. 사이트는 정보 제공 서비스이며 주차장 예약·결제 기능을 제공하지 않습니다.</p>
</section>
<section class="card">
<h2 class="section-title" style="margin-top:0">제3조 (정보의 정확성 및 면책)</h2>
<ul>
<li>사이트가 제공하는 정보는 지방자치단체가 공개한 공공데이터를 기준으로 하며, 데이터 기준일 이후의 변경 사항(요금 인상, 운영시간 변경, 주차장 폐쇄 등)은 반영되지 않을 수 있습니다.</li>
<li>사이트의 정보는 참고용으로 제공되며, 사이트 운영자는 정보의 오류·지연·누락 또는 이를 신뢰하여 발생한 손해에 대해 책임을 지지 않습니다. 방문 전 반드시 관리기관의 현장 안내를 확인하시기 바랍니다.</li>
<li>사이트는 천재지변, 시스템 장애 등 불가항력으로 서비스를 제공하지 못하는 경우 책임을 지지 않습니다.</li>
</ul>
</section>
<section class="card">
<h2 class="section-title" style="margin-top:0">제4조 (이용자의 의무)</h2>
<p>이용자는 사이트를 자동화된 수단으로 과도하게 부하를 주는 방식으로 이용하거나, 사이트의 콘텐츠를 무단으로 복제·배포하여 타인의 권리를 침해하는 행위를 하여서는 안 됩니다.</p>
</section>
<section class="card">
<h2 class="section-title" style="margin-top:0">제5조 (지적재산권 및 공공데이터 출처)</h2>
<p>사이트의 구성·디자인·편집물에 대한 권리는 운영자에게 있습니다. 원천 데이터인 전국주차장정보표준데이터는 공공데이터포털 이용허락범위(출처 표시)에 따라 이용하며, 원본 데이터에 대한 권리는 국토교통부 및 지방자치단체에 있습니다.</p>
</section>
<section class="card">
<h2 class="section-title" style="margin-top:0">제6조 (광고)</h2>
<p>사이트는 운영 비용 충당을 위해 제3자 광고(Google AdSense 등)를 게재할 수 있습니다. 광고주의 상품·서비스에 대한 책임은 해당 광고주에게 있습니다.</p>
</section>
<section class="card">
<h2 class="section-title" style="margin-top:0">제7조 (약관의 변경)</h2>
<p>운영자는 필요한 경우 본 약관을 변경할 수 있으며, 변경된 약관은 본 페이지에 게시함으로써 효력이 발생합니다.</p>
</section>
<section class="card">
<h2 class="section-title" style="margin-top:0">제8조 (문의)</h2>
<p>서비스 관련 문의: <a href="mailto:{esc(CONTACT_EMAIL)}">{esc(CONTACT_EMAIL)}</a> · 운영: {esc(BIZ_NAME)} · 대표: {esc(BIZ_CEO)} · 사업자등록번호: {esc(BIZ_REG_NO)}</p>
</section>
"""
        self.write("terms.html", render_page(
            rel="./", title=f"이용약관 | {SITE_NAME}",
            desc=f"{SITE_NAME} 이용약관 — 서비스 내용, 정보 정확성 및 면책, 공공데이터 출처, 광고 안내.",
            canon_path="terms.html", site_url=self.site_url, body=terms_body,
            jsonld=[breadcrumb_ld(self.site_url, [("홈", "index.html"), ("이용약관", "terms.html")])]))
        self.sitemap.append(("terms.html", "0.3"))

        # 404
        body404 = f"""
<h1 class="page-title">페이지를 찾을 수 없습니다 (404)</h1>
<p class="lead">주소가 바뀌었거나 삭제된 페이지입니다. 아래에서 다시 찾아보세요.</p>
<div class="btn-row">
  <a class="btn btn-primary" href="./index.html">홈으로</a>
  <a class="btn" href="./region/index.html">지역별 주차장</a>
  <a class="btn" href="./free/index.html">무료 주차장</a>
</div>
"""
        self.write("404.html", render_page(
            rel="./", title=f"페이지를 찾을 수 없습니다 | {SITE_NAME}",
            desc="요청하신 페이지를 찾을 수 없습니다.", canon_path="404.html", site_url=self.site_url,
            body=body404, robots="noindex,follow"))

        # ads.txt / robots.txt / .nojekyll
        self.write("ads.txt", f"google.com, pub-{ADSENSE_PUB}, DIRECT, f08c47fec0942fa0\n")
        self.write(".nojekyll", "")
        self.write("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {self.site_url}sitemap.xml\n")

    # -- 검색 색인 --------------------------------------------------------
    def build_search_index(self):
        arr = []
        for it in self.items:
            region = f"{it['sido']} {it['sigungu']}" if it["sigungu"] != it["sido"] else it["sido"]
            addr = it["road_addr"] or it["jibun_addr"]
            arr.append([it["name"], region, it["slug"], 1 if it["is_free"] else 0, addr])
        p = self.out / "data" / "search-index.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"v": 1, "date": self.meta["fetched_date"], "items": arr},
                                ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # -- sitemap ---------------------------------------------------------
    def build_sitemap(self):
        lastmod = self.today
        parts = ['<?xml version="1.0" encoding="UTF-8"?>',
                 '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for path, pri in self.sitemap:
            loc = html.escape(self.site_url + quote(path, safe="/-_.~"))
            parts.append(f"<url><loc>{loc}</loc><lastmod>{lastmod}</lastmod><priority>{pri}</priority></url>")
        parts.append("</urlset>")
        self.write("sitemap.xml", "\n".join(parts) + "\n")

    # -- 자산 복사 --------------------------------------------------------
    def copy_assets(self):
        src = ROOT / "assets"
        dst = self.out / "assets"
        dst.mkdir(parents=True, exist_ok=True)
        for name in ("style.css", "app.js"):
            shutil.copyfile(src / name, dst / name)

    # -- 전체 실행 --------------------------------------------------------
    def build(self):
        t0 = time.time()
        if self.out.exists():
            shutil.rmtree(self.out)
        self.out.mkdir(parents=True)
        self.copy_assets()
        self.build_home()
        self.build_region_index()
        self.build_sido_pages()
        print(f"  시도 페이지 {len(self.meta['by_sido'])}개", flush=True)
        self.build_sgg_pages()
        print(f"  시군구 페이지 {len(self.meta['regions'])}개", flush=True)
        self.build_detail_pages()
        print(f"  상세 페이지 {self.total:,}개", flush=True)
        self.build_free_page()
        self.build_static_pages()
        self.build_search_index()
        self.build_sitemap()
        print(f"[빌드 완료] {self.out} · {time.time() - t0:.1f}s · sitemap {len(self.sitemap):,} URL", flush=True)


def load_data(path: pathlib.Path) -> dict:
    if not path.exists():
        print(f"오류: {path} 가 없습니다. 먼저 fetch_data.py 를 실행하세요.", file=sys.stderr)
        sys.exit(2)
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser(description="파킹노트 정적 사이트 빌드")
    ap.add_argument("--data", default=str(ROOT / "data" / "items.json"))
    ap.add_argument("--out", default=str(ROOT / "dist"))
    ap.add_argument("--site-url", default=(os.environ.get("SITE_URL") or "").strip() or DEFAULT_SITE_URL)
    args = ap.parse_args()
    args.site_url = (args.site_url or "").strip() or DEFAULT_SITE_URL   # 빈 문자열(--site-url "" · SITE_URL="")는 기본 URL로
    data = load_data(pathlib.Path(args.data))
    sb = SiteBuilder(data, args.site_url, pathlib.Path(args.out))
    sb.build()
    m = data["meta"]
    print(f"  데이터: {m['total']:,}곳 · 시도 {len(m['by_sido'])} · 시군구 {len(m['regions'])} · 기준일 {m['ref_date_max']} · 수집 {m['fetched_at']}")
    print(f"  사이트 URL: {sb.site_url}")


if __name__ == "__main__":
    main()
