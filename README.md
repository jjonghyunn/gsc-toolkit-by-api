# gsc-toolkit-by-api  
<sub>2026-12-29  Jonghyun Park w/ Claude</sub>  

![결과 화면](docs/results.png)

구글 검색에서 내 사이트가 **어떤 검색어로** 노출되고 클릭됐는지 여러 사이트를 한 번에 모으고, 외국어 검색어는 영어로 번역합니다. 코드를 몰라도 브라우저 화면에서 쓸 수 있습니다. (화면의 데이터는 가상입니다)

## 바로 시작하기

1. [Python](https://www.python.org/downloads/) 3.10 이상을 설치합니다. 윈도우는 설치 첫 화면에서 **Add python.exe to PATH** 를 체크하세요.
2. 이 페이지 위쪽의 **Code → Download ZIP** 으로 받아 압축을 풉니다.
3. **`run_web.bat`** 을 더블클릭합니다 (맥은 `run_web.command`). 처음에는 필요한 것을 설치하느라 몇 분 걸립니다. 맥에서 열 수 없다고 나오면 파일을 오른쪽 클릭한 뒤 **열기** 를 누르세요.
4. 브라우저가 열리면 **예시로 둘러보기** 를 눌러 보세요. 로그인 없이 바로 볼 수 있습니다.

내 사이트를 연결할 때는 **Home** 의 안내를 순서대로 따라 하면 됩니다. 구글 로그인은 처음 한 번이고, 조회 권한만 씁니다.

![Home 화면](docs/start.png)

쓰는 순서와 막혔을 때 해결 방법은 왼쪽 메뉴의 **사용 설명** 에 있습니다.

![사용 설명 화면](docs/guide.png)

| 화면 | 하는 일 |
|---|---|
| Home | 예시 보기, 구글 연결, 최근 추출과 번역 상태 |
| 사용 설명 | 처음 시작, 매번 하는 일, 메뉴별 하는 일, 막혔을 때 |
| 추출 | 사이트에 체크하고 기간을 골라 가져오기 |
| 번역 | 영어와 제품명은 두고 나머지만 영어로 |
| 결과 보기 | 검색, 사이트별 보기, CSV 내려받기 |
| 제품명 관리 | 번역하지 않을 이름 목록 |

화면 색은 왼쪽 **화면 톤** 에서 시스템, 라이트, 다크, 그레이 중에 고릅니다. 고른 톤은 이 PC 에 저장됩니다.

화면은 내 컴퓨터에서만 열립니다. 올린 열쇠 파일과 로그인 정보는 사용자 폴더의 `.gsc-toolkit` 에만 저장됩니다.

---

아래는 명령줄로 쓰는 방법입니다.

## 특징

- **여러 site 동시 추출**: 25,000행씩 빈 결과가 나올 때까지 이어받고, site 하나가 실패해도 나머지는 계속
- **필요한 것만 번역**: 영어거나 제품명뿐인 검색어는 번역하지 않음
- **제품명 보호**: 제품명, 시리즈명, SKU 는 바뀌지 않게 하고 번역 결과에 남았는지 검사

## 구조

```
.
├── run_web.bat / .command / .py   # 웹 화면 실행 (윈도우 / 맥 / 공통)
├── webapp/app.py         # 웹 화면
├── webapp/ui.py          # 화면 스타일, 화면 톤
├── examples/             # 가상 예시 결과
├── spec/webapp_spec.py   # 웹 화면 점검
├── gsc_login.py          # 구글 로그인 (조회 전용 토큰 생성)
├── gsc_extract.py        # 여러 site 동시 추출
├── gsc_translate.py      # 언어 감지 후 영어 번역
├── sites_input.csv       # 추출할 site 목록 (예시)
├── protected_terms.csv   # 번역하지 않을 이름 목록 (예시)
└── requirements.txt
```

## 준비 (명령줄)

1. Google Cloud 프로젝트에서 **Google Search Console API** 를 사용 설정한다.
2. OAuth 클라이언트 ID 를 **데스크톱 앱** 으로 만들고 json 을 받는다. 동의 화면이 테스트 상태면 로그인할 계정을 테스트 사용자로 등록한다 (이 상태의 토큰은 7일 뒤 만료).
3. 스크립트 상단의 `CLIENT_JSON_PATH`, `TOKEN_JSON_PATH` 를 자기 경로로 바꾸거나, 환경변수 `GSC_CLIENT_JSON`, `GSC_TOKEN_JSON` 으로 지정한다.
4. 설치하고 로그인한다.

```bash
pip install -r requirements.txt
python gsc_login.py             # 처음 한 번. 토큰 만료 시 --force
python gsc_extract.py --list    # 접근 가능한 site 확인
```

## 1. 추출: `gsc_extract.py`

```bash
python gsc_extract.py                      # run=O 전체
python gsc_extract.py --site fr de --start 2026-01-01 --end 2026-01-07
python gsc_extract.py --by-date            # 날짜별
```

`sites_input.csv` 한 줄 = site 1개.

| 열 | 내용 |
|---|---|
| `site_code`, `site_url` | URL 은 `--list` 로 나온 값 그대로 |
| `run` | `O` 만 추출 |
| `start_date`, `end_date` | 비우면 확정된 마지막 날짜까지 7일 |
| `dimensions` | 비우면 `query`. 여러 개는 `query\|device` 처럼. 가능: query, page, country, device, date, searchAppearance |
| `filters` | `query contains phone; device equals MOBILE` (모두 AND) |

결과는 `output/` 에 site 별 CSV, `_union_gsc_<시각>.csv`, `_summary_<시각>.csv` 로 저장된다.

- **coverage** = 추출된 검색어의 클릭 합 / 전체 클릭. 나머지는 개인정보 보호나 일별 상한으로 API 가 주지 않는 검색어다. `query` 필터를 걸면 전체 클릭에서도 그 검색어가 빠지므로 비중으로 쓰지 않는다.
- 검색어는 하루 단위로 상한이 있어, 기간이 길수록 더 많이 나온다.
- 평균 순위를 합칠 때는 노출수로 가중평균한다.
- `date` 차원이 없으면 `Date` 열은 시작일이다. 실제 기간은 `start_date`, `end_date` 열을 본다.

## 2. 번역: `gsc_translate.py`

```bash
python gsc_translate.py --dry-run          # 감지 결과만 확인 (외부로 보내지 않음)
python gsc_translate.py                    # 최신 union, site 별 클릭 상위 1,000개
python gsc_translate.py --top 3000
```

1. 제품명, 시리즈명, SKU 를 떼어낸다 (`protected_terms.csv`, `SERIES_PATTERN`, 모델명 규칙).
2. 남은 말로 언어를 감지한다. 한글, 한자, 아랍 문자 등은 글자로, 나머지는 site 별 후보 언어(`SITE_LANGS`)와 영어 중에서 고른다.
3. 영어거나 제품명뿐이면 번역하지 않는다. 애매하면 번역한다.
4. 제품명은 영문명으로 바꾼 뒤 번역하고 (`포토캠` → `photocam`), 결과에 남아 있는지 검사한다.

| `translate_method` | 뜻 |
|---|---|
| `english` / `product_only` | 번역하지 않음 |
| `translated` | 번역했고 제품명 유지 확인 |
| `check` | 제품명이 바뀌었을 수 있음, 눈으로 확인 |
| `failed` | 번역 못 함 (빈칸). 다시 실행하면 이어서 번역 |
| `skipped` | `--top` 밖이라 대상 아님 |

`protected_terms.csv` 의 `english` 를 비우면 그대로 두고, 적으면 그 이름으로 바꾼다. 번역한 검색어는 `translate_cache.csv` 에 남아 다시 보내지 않는다. 단, 새로 추가한 이름이 틀리게 번역돼 있던 검색어는 다시 번역한다.

## 주의

- 번역은 키가 필요 없는 구글 번역의 비공식 주소를 쓴다. 검색어가 구글로 전송되고, 많이 보내면 한동안 막힌다 (HTTP 302, 429). 시간을 두고 다시 실행하면 이어진다. 대량 번역은 공식 번역 API 를 권한다.
- 후보에 없는 언어의 검색어는 잘못 감지될 수 있다. `SITE_LANGS` 에 추가한다.
- 토큰과 클라이언트 json 은 커밋하지 않는다.

결과의 앞 11열은 [gsc-keyword-mapping](https://github.com/jjonghyunn/gsc-keyword-mapping) 의 입력 형식과 같아, 이어서 키워드별 분류에 쓸 수 있다.

## 라이선스

MIT
