# gsc-toolkit-by-api  
<sub>2026-12-29  Jonghyun Park w/ Claude</sub>  

Google Search Console API 로 여러 site 의 검색 실적을 동시에 추출하고, 로컬어 검색어를 언어 감지 후 영어로 번역하는 파이썬 도구.

- **여러 site 동시 추출**: 25,000행씩 빈 결과가 나올 때까지 이어받고, site 하나가 실패해도 나머지는 계속
- **필요한 것만 번역**: 영어거나 제품명뿐인 검색어는 번역하지 않음
- **제품명 보호**: 제품명, 시리즈명, SKU 는 바뀌지 않게 하고 번역 결과에 남았는지 검사

## 구조

```
.
├── gsc_login.py          # 구글 로그인 (조회 전용 토큰 생성)
├── gsc_extract.py        # 여러 site 동시 추출
├── gsc_translate.py      # 언어 감지 후 영어 번역
├── sites_input.csv       # 추출할 site 목록 (예시)
├── protected_terms.csv   # 번역하지 않을 이름 목록 (예시)
└── requirements.txt
```

## 준비

1. Google Cloud 프로젝트에서 **Google Search Console API** 를 사용 설정한다.
2. OAuth 클라이언트 ID 를 **데스크톱 앱** 으로 만들고 json 을 받는다. 동의 화면이 테스트 상태면 로그인할 계정을 테스트 사용자로 등록한다 (이 상태의 토큰은 7일 뒤 만료).
3. 스크립트 상단의 `CLIENT_JSON_PATH`, `TOKEN_JSON_PATH` 를 자기 경로로 바꾼다.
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

`protected_terms.csv` 의 `english` 를 비우면 그대로 두고, 적으면 그 이름으로 바꾼다. 번역한 검색어는 `translate_cache.csv` 에 남아 다시 보내지 않는다.

## 주의

- 번역은 키가 필요 없는 구글 번역의 비공식 주소를 쓴다. 검색어가 구글로 전송되고, 많이 보내면 한동안 막힌다 (HTTP 302, 429). 시간을 두고 다시 실행하면 이어진다. 대량 번역은 공식 번역 API 를 권한다.
- 후보에 없는 언어의 검색어는 잘못 감지될 수 있다. `SITE_LANGS` 에 추가한다.
- 토큰과 클라이언트 json 은 커밋하지 않는다.

결과의 앞 11열은 [gsc-keyword-mapping](https://github.com/jjonghyunn/gsc-keyword-mapping) 의 입력 형식과 같아, 이어서 키워드별 분류에 쓸 수 있다.

## 라이선스

MIT
