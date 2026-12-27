#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
fetch_data.py — 전국주차장정보표준데이터(공공데이터포털 15012896) 자동 수집·정규화

  · 원천 API : https://api.data.go.kr/openapi/tn_pubr_prkplce_info_api
  · 인증키   : 환경변수 DATA_GO_KR_API_KEY (vault 명칭 DATA_GO_KR_API_KEY) — 값은 절대 파일에 저장하지 않음
  · 출력     : data/items.json  (정규화 항목 + 지역/시도별 집계·검색용 메타)
  · 갱신     : 매일 04:00 KST (GitHub Actions) — 원천 데이터는 매월 초 병합 갱신

사용:
  python3 fetch_data.py                     # 실제 API 호출(전체 페이지)
  python3 fetch_data.py --max-pages 1       # 앞 1페이지만(연결 점검용)
  python3 fetch_data.py --from-file sample.json   # 오프라인 테스트(저장된 응답 JSON 사용)
  python3 fetch_data.py --out data/items.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

ROOT = pathlib.Path(__file__).resolve().parent

DATASET_ID = "15012896"
DATASET_NAME = "전국주차장정보표준데이터"
API_URL = "https://api.data.go.kr/openapi/tn_pubr_prkplce_info_api"
PROVIDER = "국토교통부 · 지방자치단체 (공공데이터포털)"
LICENSE = "공공데이터포털 활용신청 화면 이용허락범위: 저작자표시 (출처 표시)"
KST = dt.timezone(dt.timedelta(hours=9))

PAGE_ROWS = 1000
MAX_PAGES = 60          # 안전 상한 (1000건 × 60 = 60,000건)
TIMEOUT = 60
RETRIES = 3

# ---------------------------------------------------------------------------
# 지역(시도/시군구) 매핑
# ---------------------------------------------------------------------------
# (표준 시도명, slug, 별칭 목록)
# 17개 시도 (2026-07-01 전남광주통합특별시 출범: 광주광역시·전라남도 폐지 → 구 주소 표기는 통합특별시로 합침)
SIDO_TABLE = [
    ("서울특별시", "seoul", ["서울특별시", "서울시"]),
    ("부산광역시", "busan", ["부산광역시", "부산시"]),
    ("대구광역시", "daegu", ["대구광역시", "대구시"]),
    ("인천광역시", "incheon", ["인천광역시", "인천시"]),
    ("전남광주통합특별시", "jeonnam-gwangju", ["전남광주통합특별시", "전남광주통합시", "전남광주특별시", "광주특별시",
                                         "광주광역시", "전라남도"]),
    ("대전광역시", "daejeon", ["대전광역시", "대전시"]),
    ("울산광역시", "ulsan", ["울산광역시", "울산시"]),
    ("세종특별자치시", "sejong", ["세종특별자치시", "세종시"]),
    ("경기도", "gyeonggi", ["경기도"]),
    ("강원특별자치도", "gangwon", ["강원특별자치도", "강원도"]),
    ("충청북도", "chungbuk", ["충청북도", "충북"]),
    ("충청남도", "chungnam", ["충청남도", "충남"]),
    ("전북특별자치도", "jeonbuk", ["전북특별자치도", "전라북도", "전북"]),
    ("경상북도", "gyeongbuk", ["경상북도", "경북"]),
    ("경상남도", "gyeongnam", ["경상남도", "경남"]),
    ("제주특별자치도", "jeju", ["제주특별자치도", "제주도"]),
]
# 별칭 → (시도명, slug). 긴 별칭 우선 매칭(예: '전남광주통합특별시' > '전남').
SIDO_ALIAS = {}
for _name, _slug, _aliases in SIDO_TABLE:
    for _a in _aliases:
        SIDO_ALIAS[_a] = (_name, _slug)
_SIDO_PREFIX_ORDER = sorted(SIDO_ALIAS.keys(), key=len, reverse=True)

SIDO_ORDER = [name for name, _slug, _a in SIDO_TABLE]
SIDO_SLUG = {name: slug for name, slug, _a in SIDO_TABLE}

# ---------------------------------------------------------------------------
# 한글 → 로마자 slug (국어의 로마자 표기법 간이 규칙; URL slug 용도)
# ---------------------------------------------------------------------------
_CHO = ['g', 'kk', 'n', 'd', 'tt', 'r', 'm', 'b', 'pp', 's', 'ss', '', 'j', 'jj', 'ch', 'k', 't', 'p', 'h']
_JUNG = ['a', 'ae', 'ya', 'yae', 'eo', 'e', 'yeo', 'ye', 'o', 'wa', 'wae', 'oe', 'yo', 'u', 'wo', 'we',
         'wi', 'yu', 'eu', 'ui', 'i']
_JONG = ['', 'k', 'k', 'k', 'n', 'n', 'n', 't', 'l', 'k', 'k', 'l', 'l', 'l', 'p', 'l', 'm', 'p', 'p', 't',
         't', 'ng', 't', 't', 't', 'k', 't', 'p', 't']


def romanize(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch)
        if 0xAC00 <= code <= 0xD7A3:
            s = code - 0xAC00
            out.append(_CHO[s // 588] + _JUNG[(s % 588) // 28] + _JONG[s % 28])
        elif ch.isalnum() and ord(ch) < 128:
            out.append(ch.lower())
        elif ch in (' ', '-', '_'):
            out.append('-')
        # 그 외 기호는 버림
    return re.sub(r'-+', '-', ''.join(out)).strip('-')


def sigungu_slug(name: str) -> str:
    """시군구명 → URL slug. 예: 강서구 → gangseo-gu, 수원시 → suwon-si, 세종특별자치시 → sejong"""
    name = (name or "").strip()
    if not name:
        return "etc"
    if name in ("세종특별자치시", "세종시"):
        return "sejong"
    m = re.match(r'^(.+?)(구|시|군)$', name)
    if m and len(m.group(1)) >= 1:
        return romanize(m.group(1)) + "-" + romanize(m.group(2))
    return romanize(name) or "etc"


# ---------------------------------------------------------------------------
# 주소 → 시도/시군구
# ---------------------------------------------------------------------------
# 시도명 뒤에 공백 없이 붙은 주소(예: '경기도동두천시평화로 2687')까지 잡기 위한 접두 매칭
_SIDO_PREFIX_RE = re.compile(r'^(' + '|'.join(re.escape(a) for a in _SIDO_PREFIX_ORDER) + r')')
# 시군구 추출: '강남구영동대로…', '동두천시평화로…', '홍성군 …' → 앞 토큰
_SGG_RE = re.compile(r'^([가-힣]{1,6}?(?:특별자치시|시|군|구))')
# 기관명에서 시군구 추출: '충청남도 홍성군청', '강원특별자치도 강릉시청 교통과', '강남구도시관리공단'
_SGG_ORG_RE = re.compile(r'([가-힣]{1,6}?(?:시|군|구))(?:청|도시|시설|공단|의회|\s|$)')


def _match_sido_token(token: str):
    token = re.sub(r'\s+', '', token or '')
    if not token:
        return None
    if token in SIDO_ALIAS:                       # 정확 일치 우선
        return SIDO_ALIAS[token]
    for alias in _SIDO_PREFIX_ORDER:              # 접두 일치(긴 별칭 우선)
        if token.startswith(alias):
            return SIDO_ALIAS[alias]
    return None


def parse_region(addr: str):
    """주소 문자열 → (시도명, 시도slug, 시군구명, 시군구slug) 또는 None. 시군구를 못 찾으면 ''"""
    a = re.sub(r'\s+', ' ', (addr or '').strip())
    if not a:
        return None
    m = _SIDO_PREFIX_RE.match(a)
    if not m:
        return None
    sido_name, sido_slug = SIDO_ALIAS[m.group(1)]
    rest = a[m.end():].strip()
    sigungu = ""
    if sido_name == "세종특별자치시":
        sigungu = "세종특별자치시"
    else:
        mm = _SGG_RE.match(rest)
        if mm:
            sigungu = mm.group(1)
    if sigungu == sido_name:
        sigungu = ""
    return sido_name, sido_slug, sigungu, (sigungu_slug(sigungu) if sigungu else "")


def parse_org_region(org: str, fallback_sido=None):
    """기관명(예: '충청남도 홍성군청', '경상남도 양산시청')에서 (시도명, 시도slug, 시군구명) 보완"""
    o = re.sub(r'\s+', ' ', (org or '').strip())
    if not o:
        return None
    sido_name, sido_slug = (fallback_sido if fallback_sido else (None, None))
    hit = _match_sido_token(o.split(' ')[0])
    if hit:
        sido_name, sido_slug = hit
    if not sido_name:
        return None
    sigungu = ""
    if sido_name != "세종특별자치시":
        mm = _SGG_ORG_RE.search(o)
        if mm:
            cand = mm.group(1)
            if cand != sido_name and not cand.endswith(("특별시", "광역시", "특별자치시", "특별자치도")):
                sigungu = cand
    return sido_name, sido_slug, sigungu


# ---------------------------------------------------------------------------
# 값 정규화 도우미
# ---------------------------------------------------------------------------
def s(v) -> str:
    if v is None:
        return ""
    return str(v).strip()


def to_int(v):
    t = s(v).replace(',', '')
    if not t:
        return None
    m = re.search(r'-?\d+', t)
    return int(m.group()) if m else None


def to_float(v):
    t = s(v).replace(',', '')
    if not t:
        return None
    try:
        return float(t)
    except ValueError:
        m = re.search(r'-?\d+(?:\.\d+)?', t)
        return float(m.group()) if m else None


def norm_time(v) -> str:
    """'0000' / '0:00' / '23:59' → 'HH:MM' (비어 있으면 '')"""
    t = re.sub(r'[^0-9:]', '', s(v))
    if not t:
        return ""
    if ':' in t:
        hh, _, mm = t.partition(':')
    elif len(t) <= 2:
        hh, mm = t, '00'
    elif len(t) == 3:
        hh, mm = t[:1], t[1:]
    else:
        hh, mm = t[:-2], t[-2:]
    try:
        h, mnt = int(hh), int(mm)
    except ValueError:
        return ""
    if not (0 <= h <= 24 and 0 <= mnt <= 59):
        return ""
    if h == 24:
        h, mnt = 23, 59
    return f"{h:02d}:{mnt:02d}"


def is_all_day(open_t: str, close_t: str) -> bool:
    return open_t in ("00:00", "0:00") and close_t in ("23:59", "24:00")


def safe_slug(raw: str) -> str:
    raw = (raw or "").strip()
    if raw and re.fullmatch(r'[0-9A-Za-z][0-9A-Za-z_-]{0,40}', raw):
        return raw
    return "p" + hashlib.sha1(raw.encode('utf-8')).hexdigest()[:10]


# ---------------------------------------------------------------------------
# API 호출
# ---------------------------------------------------------------------------
def _redact(text: str, key: str) -> str:
    if not key:
        return text
    for k in {key, urllib.parse.quote(key, safe=''), urllib.parse.quote_plus(key)}:
        if k:
            text = text.replace(k, "[REDACTED]")
    return text


def call_api(page_no: int, num_rows: int, key: str, key_param: str = "serviceKey") -> dict:
    params = {
        key_param: key,
        "pageNo": str(page_no),
        "numOfRows": str(num_rows),
        "type": "json",
    }
    url = API_URL + "?" + urllib.parse.urlencode(params, safe='')
    req = urllib.request.Request(url, headers={
        "User-Agent": "ParkingNote-data-collector/1.0 (+public data portal standard dataset)",
        "Accept": "application/json",
    })
    last_err = None
    for attempt in range(1, RETRIES + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                body = r.read()
                ctype = r.headers.get("Content-Type", "")
            if not body:
                raise RuntimeError("빈 응답")
            txt = body.decode("utf-8", "replace")
            try:
                return json.loads(txt)
            except json.JSONDecodeError:
                # 일부 게이트웨이가 XML 오류를 JSON 형식으로 돌려줄 때
                m = re.search(r'<returnAuthMsg>(.*?)</returnAuthMsg>', txt)
                rc = re.search(r'<returnReasonCode>(.*?)</returnReasonCode>', txt)
                if m:
                    raise RuntimeError(f"API 오류 코드 {rc.group(1) if rc else '?'}: {m.group(1)}")
                raise RuntimeError(f"JSON 아님 (Content-Type {ctype}): {txt[:200]}")
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", "replace")
            except Exception:
                body = ""
            msg = ""
            try:
                j = json.loads(body)
                h = j.get("OpenAPI_ServiceResponse", {}).get("cmmMsgHeader", {})
                msg = f"{h.get('errMsg', '')} / {h.get('returnAuthMsg', '')} (code {h.get('returnReasonCode', '')})"
            except Exception:
                msg = body[:200]
            last_err = RuntimeError(f"HTTP {e.code}: {_redact(msg, key)}")
        except Exception as e:  # noqa: BLE001
            last_err = RuntimeError(_redact(f"{type(e).__name__}: {e}", key))
        if attempt < RETRIES:
            time.sleep(2 * attempt)
    raise last_err  # type: ignore[misc]


def extract_items(resp: dict):
    """표준데이터 API 응답 → (items list, totalCount)"""
    response = resp.get("response", resp)
    header = response.get("header", {})
    code = s(header.get("resultCode"))
    if code and code != "00":
        raise RuntimeError(f"API resultCode {code}: {header.get('resultMsg', '')}")
    body = response.get("body", {}) or {}
    total = to_int(body.get("totalCount")) or 0
    items = body.get("items")
    if isinstance(items, dict):
        items = items.get("item", [])
    if isinstance(items, dict):       # 단건이면 dict 로 오는 경우
        items = [items]
    if items is None:
        items = []
    return items, total


def collect(key: str, page_rows: int = PAGE_ROWS, max_pages: int = MAX_PAGES):
    all_items, total, pages = [], 0, 0
    page = 1
    while page <= max_pages:
        resp = call_api(page, page_rows, key)
        items, total = extract_items(resp)
        pages = page
        if not items:
            break
        all_items.extend(items)
        print(f"  [page {page}] {len(items)}건 수신 (누적 {len(all_items):,}/{total:,})", flush=True)
        if len(all_items) >= total or len(items) < page_rows:
            break
        page += 1
        time.sleep(0.25)   # 예의상 간격
    return all_items, total, pages


# ---------------------------------------------------------------------------
# 정규화
# ---------------------------------------------------------------------------
def normalize(raw: dict, used_slugs: set, idx: int) -> dict | None:
    name = s(raw.get("prkplceNm"))
    road = s(raw.get("rdnmadr"))
    jibun = s(raw.get("lnmadr"))
    addr = road or jibun
    if not name and not addr:
        return None

    prk_no = s(raw.get("prkplceNo"))
    org = s(raw.get("institutionNm"))
    # 1) 도로명주소 → 2) 지번주소 → 3) 기관명(주소 오타·누락 보완)
    sido = sido_slug = sigungu = sgg_slug = ""
    for addr_try in (road, jibun):
        reg = parse_region(addr_try)
        if reg:
            sido, sido_slug, sigungu, sgg_slug = reg
            if sigungu:
                break
    if not sido:
        org_reg = parse_org_region(org)
        if org_reg:
            sido, sido_slug, sigungu = org_reg
    elif not sigungu:
        org_reg = parse_org_region(org, fallback_sido=(sido, sido_slug))
        if org_reg and org_reg[2]:
            sigungu = org_reg[2]
    if not sido:
        sido, sido_slug, sigungu, sgg_slug = "기타", "etc", "기타", "etc"
    elif not sigungu:
        sigungu = sido
    sgg_slug = sigungu_slug(sigungu)

    lat = to_float(raw.get("latitude"))
    lng = to_float(raw.get("longitude"))
    if lat is not None and not (33.0 <= lat <= 39.0):
        lat = None
    if lng is not None and not (124.0 <= lng <= 132.0):
        lng = None

    wd_o, wd_c = norm_time(raw.get("weekdayOperOpenHhmm")), norm_time(raw.get("weekdayOperColseHhmm"))
    sat_o, sat_c = norm_time(raw.get("satOperOperOpenHhmm")), norm_time(raw.get("satOperCloseHhmm"))
    hol_o, hol_c = norm_time(raw.get("holidayOperOpenHhmm")), norm_time(raw.get("holidayCloseOpenHhmm"))

    fee_info = s(raw.get("parkingchrgeInfo"))
    kind = s(raw.get("prkplceSe"))          # 공영 / 민영
    ptype = s(raw.get("prkplceType"))       # 노외 / 노상 / 부설

    item = {
        "id": prk_no,
        "name": name or "(이름 없음)",
        "kind": kind,
        "type": ptype,
        "road_addr": road,
        "jibun_addr": jibun,
        "addr": addr,
        "spaces": to_int(raw.get("prkcmprt")),
        "grade": s(raw.get("feedingSe")),
        "restrict": s(raw.get("enforceSe")),
        "oper_days": s(raw.get("operDay")),
        "wd_open": wd_o, "wd_close": wd_c,
        "sat_open": sat_o, "sat_close": sat_c,
        "hol_open": hol_o, "hol_close": hol_c,
        "fee": fee_info,
        "base_min": to_int(raw.get("basicTime")),
        "base_fee": to_int(raw.get("basicCharge")),
        "add_min": to_int(raw.get("addUnitTime")),
        "add_fee": to_int(raw.get("addUnitCharge")),
        "day_hours": to_int(raw.get("dayCmmtktAdjTime")),
        "day_fee": to_int(raw.get("dayCmmtkt")),
        "month_fee": to_int(raw.get("monthCmmtkt")),
        "pay": s(raw.get("metpay")),
        "note": s(raw.get("spcmnt")),
        "org": org,
        "tel": s(raw.get("phoneNumber")),
        "lat": lat, "lng": lng,
        "disabled": s(raw.get("pwdbsPpkZoneYn")),
        "ref_date": s(raw.get("referenceDate"))[:10],
        "sido": sido, "sido_slug": sido_slug,
        "sigungu": sigungu, "sigungu_slug": sgg_slug,
    }

    # 파생 플래그
    fee_txt = (fee_info or "").replace(" ", "")
    item["is_free"] = fee_txt.startswith("무료") and "유료" not in fee_txt
    item["is_mixed"] = ("혼합" in fee_txt) or ("유료" in fee_txt and "무료" in fee_txt)
    # 24시간 개방: 평일·토요일·공휴일 모두 00:00~23:59
    _days = set((item["oper_days"] or "").replace(" ", "").split("+"))
    item["all_day"] = bool(wd_o and wd_c and is_all_day(wd_o, wd_c) and is_all_day(sat_o, sat_c)
                          and is_all_day(hol_o, hol_c) and {"평일", "토요일", "공휴일"} <= _days)
    # slug(상세 페이지 파일명) — 안정적·ASCII
    base_slug = safe_slug(prk_no) if prk_no else "p" + hashlib.sha1(f"{name}|{addr}".encode("utf-8")).hexdigest()[:10]
    slug, n = base_slug, 2
    while slug in used_slugs:
        slug = f"{base_slug}-{n}"
        n += 1
    used_slugs.add(slug)
    item["slug"] = slug
    return item


def _richness(it: dict) -> int:
    """중복 관리번호 중 더 정보가 많은 항목을 남기기 위한 점수"""
    keys = ("spaces", "lat", "lng", "base_fee", "add_fee", "day_fee", "month_fee", "pay", "note",
            "tel", "org", "disabled", "road_addr", "jibun_addr", "oper_days", "wd_open", "fee")
    return sum(1 for k in keys if it.get(k) not in (None, "", 0))


def build_dataset(raw_items: list, total_reported: int, pages: int, source_mode: str) -> dict:
    used_slugs = set()
    items, skipped, merged_dupes = [], 0, 0
    by_id = {}
    for i, raw in enumerate(raw_items):
        it = normalize(raw, used_slugs, i)
        if not it:
            skipped += 1
            continue
        key = it["id"] or it["slug"]
        if key in by_id:                          # 같은 관리번호 중복 행 → 정보가 많은 쪽 1건만 유지
            merged_dupes += 1
            prev = by_id[key]
            if _richness(it) > _richness(prev):
                it["slug"] = prev["slug"]        # slug 는 먼저 잡힌 값 유지
                by_id[key] = it
            continue
        by_id[key] = it
    items = list(by_id.values())

    now = dt.datetime.now(KST)
    items.sort(key=lambda x: (
        SIDO_ORDER.index(x["sido"]) if x["sido"] in SIDO_ORDER else 99,
        x["sigungu"], x["name"], x["slug"]))

    by_sido = []
    sido_acc = defaultdict(lambda: {"count": 0, "free": 0, "spaces": 0, "all_day": 0})
    sgg_acc = defaultdict(lambda: {"count": 0, "free": 0, "spaces": 0, "all_day": 0})
    for it in items:
        a = sido_acc[(it["sido"], it["sido_slug"])]  # noqa: E501
        a["count"] += 1
        a["free"] += 1 if it["is_free"] else 0
        a["spaces"] += it["spaces"] or 0
        a["all_day"] += 1 if it["all_day"] else 0
        b = sgg_acc[(it["sido"], it["sido_slug"], it["sigungu"], it["sigungu_slug"])]
        b["count"] += 1
        b["free"] += 1 if it["is_free"] else 0
        b["spaces"] += it["spaces"] or 0
        b["all_day"] += 1 if it["all_day"] else 0

    def _sido_key(k):
        return SIDO_ORDER.index(k[0]) if k[0] in SIDO_ORDER else 99

    for (name, slug), a in sorted(sido_acc.items(), key=lambda kv: _sido_key(kv[0])):
        by_sido.append({"name": name, "slug": slug, "count": a["count"], "free": a["free"],
                        "spaces": a["spaces"], "all_day": a["all_day"]})

    regions = []
    for (sido, sido_slug, sgg, sgg_slug), a in sorted(
            sgg_acc.items(), key=lambda kv: (_sido_key((kv[0][0],)), kv[0][2])):
        regions.append({"sido": sido, "sido_slug": sido_slug, "sigungu": sgg, "sigungu_slug": sgg_slug,
                        "key": f"{sido_slug}/{sgg_slug}", "count": a["count"], "free": a["free"],
                        "spaces": a["spaces"], "all_day": a["all_day"]})

    ref_dates = sorted({it["ref_date"] for it in items if it["ref_date"]})
    meta = {
        "schema_version": "1.0",
        "site": "파킹노트",
        "dataset_id": DATASET_ID,
        "dataset_name": DATASET_NAME,
        "provider": PROVIDER,
        "endpoint": API_URL,
        "license": LICENSE,
        "source_mode": source_mode,
        "fetched_at": now.isoformat(timespec="seconds"),
        "fetched_date": now.strftime("%Y-%m-%d"),
        "api_total_reported": total_reported,
        "api_pages": pages,
        "collected_raw": len(raw_items),
        "total": len(items),
        "skipped": skipped,
        "duplicate_ids_merged": merged_dupes,
        "ref_date_min": ref_dates[0] if ref_dates else "",
        "ref_date_max": ref_dates[-1] if ref_dates else "",
        "counts": {
            "free": sum(1 for i in items if i["is_free"]),
            "paid": sum(1 for i in items if not i["is_free"] and not i["is_mixed"]),
            "mixed": sum(1 for i in items if i["is_mixed"]),
            "all_day": sum(1 for i in items if i["all_day"]),
            "disabled": sum(1 for i in items if i["disabled"] == "Y"),
            "with_coords": sum(1 for i in items if i["lat"] is not None and i["lng"] is not None),
            "spaces_total": sum(i["spaces"] or 0 for i in items),
        },
        "by_kind": dict(Counter(i["kind"] or "미상" for i in items)),
        "by_type": dict(Counter(i["type"] or "미상" for i in items)),
        "by_fee": dict(Counter(i["fee"] or "미상" for i in items)),
        "by_sido": by_sido,
        "regions": regions,
    }
    return {"meta": meta, "items": items}


def main():
    ap = argparse.ArgumentParser(description="전국주차장정보표준데이터 수집·정규화")
    ap.add_argument("--out", default=str(ROOT / "data" / "items.json"))
    ap.add_argument("--page-rows", type=int, default=PAGE_ROWS)
    ap.add_argument("--max-pages", type=int, default=MAX_PAGES)
    ap.add_argument("--from-file", default="", help="저장된 API 응답 JSON으로 오프라인 테스트")
    args = ap.parse_args()

    t0 = time.time()
    if args.from_file:
        data = json.loads(pathlib.Path(args.from_file).read_text(encoding="utf-8"))
        if isinstance(data, list):
            raw_items, total, pages = data, len(data), 1
        else:
            raw_items, total = extract_items(data)
            pages = 1
        mode = f"offline:{pathlib.Path(args.from_file).name}"
        print(f"[오프라인] {args.from_file}: {len(raw_items)}건")
    else:
        key = os.environ.get("DATA_GO_KR_API_KEY", "").strip()
        if not key:
            print("오류: 환경변수 DATA_GO_KR_API_KEY 가 없습니다. (vault 명칭 DATA_GO_KR_API_KEY → 셸 환경변수로 전달)", file=sys.stderr)
            sys.exit(2)
        print(f"[수집] {DATASET_NAME} ({DATASET_ID}) — {API_URL}")
        raw_items, total, pages = collect(key, args.page_rows, args.max_pages)
        mode = "api"
        if total and len(raw_items) < total:
            print(f"경고: totalCount {total:,} 대비 {len(raw_items):,}건만 수신 (page_rows={args.page_rows}, pages={pages})", file=sys.stderr)

    ds = build_dataset(raw_items, total, pages, mode)
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(ds, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(out)
    m = ds["meta"]
    print(f"[완료] {m['total']:,}곳 → {out} ({out.stat().st_size/1024/1024:.2f} MB, {time.time()-t0:.1f}s)")
    print(f"  시도 {len(m['by_sido'])}개 · 시군구 {len(m['regions'])}개 · 무료 {m['counts']['free']:,} · 24시간 {m['counts']['all_day']:,} · 좌표 {m['counts']['with_coords']:,}")
    print(f"  기준일 {m['ref_date_min']} ~ {m['ref_date_max']} · 수집시각 {m['fetched_at']}")


if __name__ == "__main__":
    main()
