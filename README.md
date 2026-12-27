# 🅿️ 파킹노트 (Parking Note) — 공공데이터 생활정보 자동 비교 웹 MVP

> 파이프라인 #14 · **공공데이터 생활정보 웹** · 2026-12-27 (KST)
> 원천: 공공데이터포털 **전국주차장정보표준데이터(15012896)** · 초기·유지 비용 **0원** · 유료 결제·도메인 구매 없음
> 🌐 **라이브 사이트: https://limbyoungheung.github.io/parking-note/** — 공개 저장소 `limbyoungheung/parking-note`, GitHub Pages(Source: GitHub Actions) 첫 배포 완료(2026-12-27), 매일 04:00 KST 자동 수집·재빌드·배포

![홈 데스크톱](verify/screenshots/01_home_desktop_1280.png)

---

## 1. 한눈에 보기

| 항목 | 결과 |
| --- | --- |
| 선정 API | **전국주차장정보표준데이터** (`15012896`, 국토교통부·지방자치단체, JSON, 저작자표시) — 실제 호출 **HTTP 200 OK** 검증 |
| 활용신청 | data.go.kr **개발계정 · 자동승인 · 승인 완료** (2026-12-27, 무료) — 마이페이지 "활용 중 3 / 승인 3" |
| 실제 수집 | API 원천 **19,699행** (20페이지 × 1,000건) → 중복 1,126행 병합 → **18,573곳** |
| 지역 | **16개 시·도 · 231개 시·군·구** (2026-07-01 전남광주통합특별시 출범 반영) |
| 집계 | 무료 12,969 · 유료 4,951 · 혼합 653 · 24시간 개방 14,789 · 공영 17,643/민영 930 · 총 **1,020,908면** · 데이터 기준일 2026-04-08~2026-11-20 |
| 빌드 산출물 | `dist/` **HTML 18,827개** (상세 18,573 · 시군구 231 · 시도 16 · 고정 7) + 자산 · 전체 **18,834파일 / 228.6MB** (빌드 5.6초) |
| SEO | 페이지마다 title·description·canonical·OG·Viewport, JSON-LD(WebSite/CollectionPage/**ParkingFacility**/BreadcrumbList), `sitemap.xml` 18,826 URL, `robots.txt`, 중복 title 0 |
| 수익화 자리 | `ads.txt` (`google.com, pub-8891008381559704, DIRECT, …`) + 모든 페이지에 `ca-pub-8891008381559704` **광고 슬롯 주석**(승인 후 활성화) — 활성 스크립트 0 |
| 법적 페이지 | 소개 / **개인정보처리방침**(쿠키·제3자 광고 고지) / **이용약관**(정보 정확성·면책·출처) / 404 |
| 자동화 | `fetch_data.py` → `build_site.py` → `verify_site.py` → `github_actions_daily.yml` (**매일 04:00 KST** 수집→재빌드→Pages 배포) |
| 검증 | 정적 검증 **14/14 통과** (`verify/verify-report.json`) · 헤드리스 Chromium 렌더·동작 **30/30 통과** (`verify/render-report.json`) · 깨진 링크 **0** · 민감정보 **0** |
| 금지사항 | API 키 하드코딩/노출 0(env만) · 유료 결제·도메인 구매 0 · 기존 품질노트 저장소 무변경 |

---

## 2. API 선정 — 왜 전국주차장정보표준데이터인가

후보 3종을 같은 키로 실제 호출 테스트한 결과, 2026-12-27 현재 키에는 세 후보 모두 **활용신청이 안 된 상태**(HTTP 403 `SERVICE_KEY_IS_NOT_REGISTERED_ERROR`)였고(기존 승인 2종은 200), 셋 중 **① 주차장**을 골라 활용신청→승인(자동)→재호출 **200 OK**를 확인했습니다. 자세한 근거·응답 필드·정규화 규칙은 [`api-verification-2026-12-27.md`](api-verification-2026-12-27.md).

| 후보 | 원천 규모 | 형식 | 전량 호출 | SEO 롱테일 | 판정 |
| --- | --- | --- | ---: | --- | --- |
| **① 전국주차장정보표준데이터(15012896)** | **18,573곳** · 연중 수요 | JSON | **20회** | 지역×주차장명 **18,573개 상세 페이지** | ✅ **선정** |
| ② 전기차 충전소(15076352) | 충전기 20만+ | XML | 40회+ | 포털·지도 앱 경쟁 심함 | 보류 |
| ③ 고캠핑(15101933) | 3,115곳 · 계절성 | JSON | 4회(+이미지 3천회) | 시즌 한정 | 보류 |

---

## 3. 파이프라인 (완전자동)

```
data.go.kr API ──(env DATA_GO_KR_API_KEY)──▶ fetch_data.py ──▶ data/items.json (15.9MB)
                                                                   │
                                            build_site.py ◀────────┘
                                                 │
                                                 ▼
                              dist/  (18,827 HTML · sitemap · robots · ads.txt · assets · search-index)
                                                 │
                                    verify_site.py (14검사)  ·  render_check.py (Playwright 30검사)
```

| 파일 | 역할 |
| --- | --- |
| `fetch_data.py` | API 20페이지 수집 → 정규화(주소→시도/시군구, 오타는 기관명으로 보완, 중복 관리번호 병합, 시간/금액/좌표 정리) → `data/items.json` (항목 + 지역·시도별 집계·검색 메타) |
| `build_site.py` | 정적 SEO HTML 생성. 설정 상수(`SITE_NAME`, `SITE_URL`, `CONTACT_EMAIL`, `ADSENSE_CLIENT` 등)는 파일 상단 |
| `assets/style.css` · `assets/app.js` | 모바일 우선 반응형 CSS · 홈 검색(색인 지연 로드) · 시군구 필터 · 주차요금 계산기 (외부 라이브러리 0) |
| `verify_site.py` | 파일 인벤토리·메타·**깨진 링크 0**·canonical·JSON-LD·애드센스 자리·약관 문구·**민감정보 0**·sitemap·검색색인·자산·제목 품질 검증 → `verify/verify-report.json` |
| `render_check.py` | 헤드리스 Chromium으로 실제 렌더(로컬 HTTP) → 360/390/768/1280px 가로 넘침·검색·필터·계산기·헤더 검색 이동·콘솔 오류 0 → `verify/render-report.json` + `verify/screenshots/` |
| `github_actions_daily.yml` | 매일 04:00 KST 크론 워크플로 초안 → 저장소 `.github/workflows/daily.yml` 로 복사해 사용 |
| `.gitignore` | `dist/` 등 빌드 산출물 제외 (워크플로가 매번 새로 빌드) |

### 로컬 실행

```bash
cd work/biz-automation/14-public-data-web
# 1) 수집 (vault 명칭 DATA_GO_KR_API_KEY 가 셸 env 로 전달된 상태에서만 동작; 키는 어디에도 저장되지 않음)
python3 fetch_data.py                     # 약 2분 · 20페이지 · 18,573곳 → data/items.json
# 2) 빌드 (기본 site-url: https://limbyoungheung.github.io/parking-note/)
python3 build_site.py                     # 약 6초 · dist/ 18,827 HTML
python3 build_site.py --site-url https://내도메인/ --out dist
# 3) 검증
python3 verify_site.py                    # 14개 검사 (모두 통과해야 종료코드 0)
LD_LIBRARY_PATH=/workspace/.pwlibs/root/usr/lib/x86_64-linux-gnu python3 render_check.py   # 렌더 30검사
# 4) 미리보기 (임의 포트 정적 서버)
python3 -m http.server 8000 -d dist
```

> 오프라인 테스트: `python3 fetch_data.py --from-file 응답.json` (저장된 API 응답으로 정규화만 검증) · `--max-pages N` 으로 앞 페이지만 받기.

---

## 4. 사이트 구성

| 경로 | 내용 | 페이지 수 |
| --- | --- | ---: |
| `index.html` | 홈 — 검색, 전국 통계, 시도별 타일, 주차면수 TOP 10, 무료 많은 지역, 이용 안내 | 1 |
| `region/index.html` | 전국 지역별 주차장 인덱스 (16개 시도) | 1 |
| `region/{시도}/index.html` | 시도 개요(통계·시군구 타일·TOP 15·무료 많은 지역) | 16 |
| `region/{시도}/{시군구}/index.html` | 시군구 목록 + **필터(검색어·공영/민영·노외/노상/부설·무료/유료/혼합·24시간)** | 231 |
| `parking/{관리번호}.html` | 주차장 상세 — 요금표, 운영시간(평일/토/공휴일), 면수, 부제, 결제, 관리기관·전화, 장애인구역, 기준일, **카카오맵/네이버지도 링크·길찾기**, **주차요금 계산기**, **주변 주차장(거리순)**, 출처 | 18,573 |
| `free/index.html` | 무료 주차장 모아보기 (시도별 현황·무료 많은 시군구·TOP 30) | 1 |
| `about.html` · `terms.html` · `privacy.html` · `404.html` | 소개(FAQ·운영정보) · 이용약관 · 개인정보처리방침 · 404 | 4 |
| `sitemap.xml` · `robots.txt` · `ads.txt` · `.nojekyll` | 검색엔진·애드센스용 | — |
| `data/search-index.json` | 홈 검색용 색인 18,573건(지연 로드) | — |

**SEO·수익화 구현 포인트**

- 페이지별 `<title>`/`<meta description>` 자동 생성(평균 43.9자 · 최대 76자 · **중복 0** — 같은 이름 주차장은 주소 일부를 제목에 넣어 구분)
- JSON-LD: 홈 `WebSite`+`SearchAction`, 상세 `ParkingFacility`(주소·좌표·전화·개방시간·무료여부·면수)+`BreadcrumbList`, 목록 `CollectionPage`+`ItemList`
- 모든 내부 링크 **상대 경로** → GitHub Pages 프로젝트 사이트(`/parking-note/`)와 커스텀 도메인(`/`) 모두에서 그대로 동작
- **애드센스 `ca-pub-8891008381559704`**: `<head>`에 스크립트 주석 1개 + 본문 각 광고 자리(홈 상단/중단/하단, 시도·시군구 상단/하단, 상세 정보 아래/하단, 무료 상단/하단)에 `<ins class="adsbygoogle">` **전체 주석 블록**. 지금은 렌더되지 않음(`.adsbygoogle` 0개). `ads.txt`는 이미 실제 라인으로 배치:
  `google.com, pub-8891008381559704, DIRECT, f08c47fec0942fa0`
- 신뢰·정책 페이지: 개인정보처리방침(수집 항목 없음·쿠키/Google 광고 고지·광고 설정 링크·보호책임자), 이용약관(정보 정확성·면책·공공데이터 출처·광고), 소개(데이터 출처·갱신·통합특별시 표기·중복 병합·FAQ)

![시군구 모바일](verify/screenshots/05_sgg_bukgu_mobile_390.png) ![상세 데스크톱](verify/screenshots/06_detail_desktop_1280.png)

---

## 5. 완전자동 갱신 (매일 04:00 KST)

`github_actions_daily.yml` → 저장소의 `.github/workflows/daily.yml`:

1. `cron: "0 19 * * *"` (UTC 19:00 = **KST 04:00 다음 날**) + 수동 `workflow_dispatch`
2. 체크아웃 → Python 3.12 → `fetch_data.py` (`secrets.DATA_GO_KR_API_KEY` env) → `build_site.py` (`vars.SITE_URL`) → `verify_site.py`(실패 시 배포 중단)
3. `data/items.json` 변경 시 봇 커밋(`parking-note-bot`)으로 이력 보관
4. `actions/upload-pages-artifact@v3` → `actions/deploy-pages@v4` (Source: GitHub Actions)
5. 수집(1단계)이 실패하면 경고·진단 로그만 남기고 저장소에 커밋된 `data/items.json`으로 빌드·배포를 계속함(`continue-on-error`, 데이터 파일은 실패 시 덮어쓰지 않음)

필요한 1회 설정(저장소): Secret `DATA_GO_KR_API_KEY`(= vault 값) · (선택) Variable `SITE_URL` · Pages Source=GitHub Actions · Actions 권한 Read and write.

---

## 6. 공개 배포 순서 (승인 받은 뒤 진행)

### 1단계 — 무료 GitHub Pages 선공개 (**0원**, 지금 바로 가능)
1. GitHub에 새 공개 저장소 생성 (권장 이름 `parking-note` → 주소 `https://limbyoungheung.github.io/parking-note/`)
2. 이 폴더의 파일을 저장소 루트에 올림: `fetch_data.py` `build_site.py` `verify_site.py` `render_check.py` `assets/` `data/items.json` `github_actions_daily.yml`(→ `.github/workflows/daily.yml`) `.gitignore` `README.md` `api-verification-2026-12-27.md` — **`dist/`는 올리지 않음**(워크플로가 빌드)
3. Settings → Secrets and variables → Actions: Secret `DATA_GO_KR_API_KEY`, Variable `SITE_URL`(비워도 기본값이 `parking-note` URL)
4. Settings → Pages → **Source: GitHub Actions** · Settings → Actions → Workflow permissions: Read and write
5. Actions → "파킹노트 일일 갱신·배포" → **Run workflow** → 배포 완료 후 URL 접속 확인 (첫 배포 3~5분, 아티팩트 약 230MB)
6. (선택) Google Search Console · 네이버 서치어드바이저에 사이트 등록 후 `sitemap.xml` 제출

> 저장소 이름을 `parking-note`가 아닌 다른 이름으로 하면: Variable `SITE_URL`을 `https://limbyoungheung.github.io/<저장소명>/`으로 설정 (canonical·sitemap·robots가 이 값으로 생성됨).

### 2단계 — 도메인 연결 (**약 1.7만 원/년 · 사용자 승인 필요 · 결제는 사용자가 직접**)
- 아직 도메인 구매·결제는 하지 않았습니다. 원하는 도메인(예: `parkingnote.kr` 등, 가비아/후이즈 약 1.7만 원)을 사용자가 정하고 결제합니다.
- 연결 절차: GitHub Settings → Pages → Custom domain 입력 → DNS에 A 레코드 4개(`185.199.108.153` `185.199.109.153` `185.199.110.153` `185.199.111.153`) + `www` CNAME `limbyoungheung.github.io` → **Enforce HTTPS** 체크(인증서 자동)
- `SITE_URL` 변수를 `https://<도메인>/`로 바꾸고 워크플로 재실행 → canonical·sitemap·robots 자동 갱신
- (선택) 도메인이 생기면 문의 이메일을 도메인 주소로 바꿀 수 있음 — 현재 `CONTACT_EMAIL = lbhab123@gmail.com` (Gmail 그대로 사용해도 무방)

### 3단계 — 애드센스 사이트 추가 → 승인 후 광고 활성화
1. `adsense.google.com` → **사이트** → 새 사이트 추가 → 도메인 입력
2. 소유권 확인: **ads.txt 스니펫 방식** — 사이트 루트에 `ads.txt`가 이미 배치되어 있음(`google.com, pub-8891008381559704, DIRECT, f08c47fec0942fa0`). (대안: AdSense 코드 스니펫을 `<head>`에 넣기 → `build_site.py`의 `adsense_head_comment()` 주석 해제)
3. **검토 요청** (보통 며칠~2주) — 대기 중에는 광고 코드가 활성화되지 않은 현재 상태 유지
4. 승인 후:
   - `build_site.py`에서 `adsense_head_comment()`의 주석을 해제(페이지당 1회 로드)하고, 각 `ad_slot("이름")`의 `data-ad-slot="0000000000"`을 애드센스에서 만든 **광고 단위 ID**로 교체 → `python3 build_site.py && python3 verify_site.py` → 커밋(배포 자동)
   - `verify_site.py` V6은 "승인 전에는 활성 스크립트 0건"을 검사하므로, 활성화 후에는 이 검사 기준을 바꿔서 사용
5. 정책 체크: 개인정보처리방침(쿠키·제3자 광고)·이용약관·소개·연락처 ✅ / `ads.txt` ✅ / 콘텐츠 공공데이터 출처 표시 ✅ / 자동 생성 페이지지만 시설·요금·계산기 등 고유 정보 포함

---

## 7. 검증 결과 (2026-12-27)

**① 정적 검증 `verify_site.py` — 14/14 통과** (`verify/verify-report.json`)

| 검사 | 결과 |
| --- | --- |
| V1 파일 인벤토리 | HTML **18,827** / 기대 18,827 (상세 18,573·시군구 231·시도 16·고정 7) · 전체 18,834파일 **228.6MB** (HTML 평균 12.2KB) |
| V2 필수 메타 | title·description·canonical·viewport 누락 0 · h1≠1 0 · lang=ko 100% |
| V3 깨진 링크 | 내부 링크 **435,899개**(고유 43,629) 검사 → **깨짐 0** · 외부 링크 144,574개 스킴 정상 |
| V4 canonical | 불일치 0 (site-url + 페이지 경로) |
| V5 JSON-LD | 파싱 실패 0 · 상세 ParkingFacility 18,573/18,573 · BreadcrumbList 누락 0 |
| V6 애드센스 자리 | 게시자 ID 주석 누락 0 · **주석 밖 활성 스크립트 0** · ads.txt 정확 · robots.txt Sitemap OK |
| V7 약관 문구 | 소개·이용약관·개인정보처리방침 필수 문구 모두 포함 |
| V8 민감정보 | 검사 파일 18,838개 → API 키 원문 0 · 64자리 hex 0 · `serviceKey` 0 · 개인 휴대폰 0 · 타 프로젝트 문자열 0 |
| V9 sitemap | 18,826 URL · 파일 없는 URL 0 · 색인 대상 페이지 누락 0 (404만 noindex) |
| V10 검색 색인 | 18,573건 = 주차장 수 · 없는 slug 0 · 2.22MB |
| V11 자산 | CSS 9.2KB(미디어쿼리) · JS 6.2KB 괄호 균형 OK |
| V12 제목 | 평균 43.9자 · 최대 76자 · **중복 0** |
| V13 용량 | 228.6MB (parking 209.2 · region 14.5 · root 2.7 · data 2.2) — 최대 페이지 `region/jeju/jeju-si` 0.94MB(1,544곳) |

**② 렌더·동작 검증 `render_check.py` (Playwright Chromium) — 30/30 통과** (`verify/render-report.json`)

- 홈 데스크톱 1280 / 모바일 390 가로 넘침 없음 · 홈 검색 "강서구 화곡" 22건 · 없는 검색어 안내 · 결과 링크 정상
- 시군구(대구 북구 283곳) 필터: 무료 176 / 노외 98 / 24시간 200 / 검색어 필터 · 모바일 390·태블릿 768 넘침 없음
- 상세: h1, 카카오맵·네이버지도·길찾기 링크 3개, **요금 계산기 60분→4,800원·5분→400원**, 활성 애드센스 요소 0, 모바일 360 넘침 없음
- 무료 주차장 상세, 지역 인덱스·시도·무료·소개·약관·개인정보·404 로드 · 헤더 검색 → 홈 검색 이동("역삼" 5건) · **콘솔 오류 0**

**③ 자동화 워크플로** — YAML 문법 점검 통과, 로컬에서 `fetch_data.py → build_site.py → verify_site.py` 동일 순서 실행 성공 (실제 GitHub 푸시·배포는 하지 않음 — 승인 후 1단계에서 진행)

---

## 8. 변경하고 싶을 때 (설정 지점)

| 무엇 | 어디 |
| --- | --- |
| 사이트 이름·슬로건·기본 URL | `build_site.py` 상단 `SITE_NAME` / `SITE_TAGLINE` / `DEFAULT_SITE_URL` 또는 `--site-url` / `SITE_URL` 변수 |
| 애드센스 게시자 ID | `build_site.py` `ADSENSE_CLIENT` · `ADSENSE_PUB` (현재 `ca-pub-8891008381559704`) |
| 문의 이메일 · 사업자 정보 | `build_site.py` `CONTACT_EMAIL` / `BIZ_NAME` / `BIZ_CEO` / `BIZ_REG_NO` |
| 사이트 소개·약관·방침 문구 | `build_site.py` `build_static_pages()` 안 문자열 |
| 디자인 | `assets/style.css` (CSS 변수 `:root`) |
| 시도 이름·순서 | `fetch_data.py` `SIDO_TABLE` |

---

## 9. 주의 · 한계 · 다음 단계

1. **원본 갱신 주기**: 전국주차장정보표준데이터는 반기 갱신(지자체 등록분은 매월 초 병합). 사이트는 매일 04:00 재수집·재빌드되지만, 데이터 자체의 기준일은 2026-04-08~2026-11-20입니다(변경 시 자동 반영).
2. **실시간 빈자리 없음**: 표준데이터에는 주차장 시설 정보만 있고 실시간 잔여면수는 없습니다. 상세 페이지·소개 FAQ에 명시.
3. **주소 표기 통합**: 2026-07-01 전남광주통합특별시 출범에 따라 원본의 `광주광역시`·`전라남도` 표기를 통합특별시로 합쳤습니다(소개 페이지에 고지). 원본에 오타가 있는 7건은 기관명으로 보정.
4. **중복 관리번호**: 같은 관리번호로 이름만 다른 행 1,126건은 정보가 많은 1건만 남겼습니다(18,573곳).
5. **큰 시군구 페이지**: 제주시(1,544곳, 0.94MB) 등 일부 페이지가 큽니다 — 필요하면 200곳 단위 페이지 분할로 최적화 가능.
6. **개인정보 노출 점검**: 사이트에는 사업자명·대표자명·사업자등록번호·문의 이메일(`lbhab123@gmail.com`)이 공개됩니다. 개인 휴대폰·주소는 넣지 않았습니다. 문의 이메일을 바꾸고 싶으면 `CONTACT_EMAIL`만 수정하면 됩니다.
7. **다음 단계(사용자 결정 필요)**:
   - ① GitHub Pages **무료 선공개 승인** → 저장소 생성·첫 배포 (0원)
   - ② 도메인 구매 여부·도메인명 결정 (약 1.7만 원/년, 사용자 결제)
   - ③ 애드센스 **사이트 추가·검토 요청** (선공개 후 도메인 또는 기본 URL로)
   - 이후: Search Console·서치어드바이저 등록, AdSense 승인 후 광고 슬롯 활성화

---

## 10. 폴더 구조

```
work/biz-automation/14-public-data-web/
├── README.md                       ← 이 문서
├── api-verification-2026-12-27.md  ← 후보 3종 호출 테스트 · 선정 근거 · 활용신청·승인 결과
├── fetch_data.py                   ← 수집·정규화 → data/items.json
├── build_site.py                   ← 정적 SEO 사이트 빌드 → dist/
├── verify_site.py                  ← 정적 검증 14항목 → verify/verify-report.json
├── render_check.py                 ← Playwright 렌더·동작 검증 30항목 → verify/render-report.json
├── github_actions_daily.yml        ← 매일 04:00 KST 워크플로 초안 (.github/workflows/daily.yml 로 복사)
├── .gitignore
├── assets/  style.css · app.js
├── data/    items.json             ← 18,573곳 + 메타 (15.9MB)
├── dist/    (빌드 산출물, 228.6MB · git 제외)
└── verify/  verify-report.json · render-report.json · screenshots/ (9장)
```
