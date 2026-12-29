# gsc_extract.py
# 2026-12-29  Jonghyun Park w/ Claude
# v1.1 (2026-12-29): 토큰 경로를 환경변수(GSC_TOKEN_JSON)로도 지정
"""sites_input.csv 에서 run=O 인 site 를 동시에 추출해 site 별 CSV, union CSV, 요약 CSV 로 저장한다. (읽기 전용)

  python gsc_extract.py --list                                   # 접근 가능한 site 목록
  python gsc_extract.py                                          # run=O 전체
  python gsc_extract.py --site fr de --start 2026-01-01 --end 2026-01-07
  python gsc_extract.py --by-date                                # 날짜별 (검색어를 더 많이 받음)
"""
import argparse
import csv
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from requests.exceptions import RequestException

# ════ 사용자가 바꿔야 하는 부분 ════
# ─── 인증 ───  gsc_login.py 가 만든 토큰 json
TOKEN_JSON_PATH = os.environ.get("GSC_TOKEN_JSON", r"C:\path\to\your\gsc_token.json")

# ─── 입력 / 출력 ───
SITES_CSV = Path(__file__).resolve().parent / "sites_input.csv"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"

# ─── 추출 ───
SITE_WORKERS = 6               # 동시에 추출할 site 수
SEARCH_TYPE = "web"            # web / image / video / news / discover / googleNews
DEFAULT_DIMENSIONS = "query"   # sites_input 의 dimensions 가 비었을 때. 여러 개는 | 로 연결
DEFAULT_DAYS = 7               # 기간이 비었을 때: 확정된 마지막 날짜부터 거꾸로 며칠
SPLIT_DAYS = 7                 # date 차원이 있으면 이 일수씩 나눠 호출 (조회 부하 한도 대비)

# ════ 내부 사용 ════
API = "https://www.googleapis.com/webmasters/v3/sites"
SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]
PAGE_ROWS = 25_000             # API 최대
MAX_TRIES, TIMEOUT = 5, 120
DIMENSIONS = {"query", "page", "country", "device", "date", "searchAppearance"}
FILTER_OPS = {"equals", "notEquals", "contains", "notContains", "includingRegex", "excludingRegex"}
# 앞 11 열은 GSC division 매핑 도구 입력 형식과 같다 (I열 = Query Trans, J/K열 = division)
HEADER = ["Date", "Query", "Clicks", "Impressions", "CTR", "Position", "Site", "Month", "Query Trans",
          "division", "division_local_lang", "page", "country", "device", "searchAppearance", "start_date", "end_date"]
SUMMARY_HEADER = ["site", "status", "start_date", "end_date", "dimensions", "rows", "clicks", "total_clicks", "coverage", "message", "file"]
_local = threading.local()


def session() -> AuthorizedSession:
    if not hasattr(_local, "session"):
        if not Path(TOKEN_JSON_PATH).exists():
            raise SystemExit(f"[오류] 토큰이 없습니다. gsc_login.py 를 먼저 실행하세요: {TOKEN_JSON_PATH}")
        _local.session = AuthorizedSession(Credentials.from_authorized_user_file(TOKEN_JSON_PATH, SCOPES))
    return _local.session


def call(method: str, url: str, body: dict | None = None) -> dict:
    for attempt in range(1, MAX_TRIES + 1):
        try:
            r = session().request(method, url, json=body, timeout=TIMEOUT)
        except RefreshError as e:
            raise RuntimeError(f"토큰 만료 또는 취소: gsc_login.py --force 로 다시 로그인하세요 ({e.args[0]})") from None
        except RequestException as e:
            if attempt == MAX_TRIES:
                raise RuntimeError(f"연결 오류: {type(e).__name__}") from None
        else:
            if r.ok:
                return r.json()
            quota = r.status_code == 429 or (r.status_code == 403 and re.search(r"quota|rateLimit", r.text, re.I))
            if not (quota or r.status_code >= 500) or attempt == MAX_TRIES:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
        time.sleep(min(5 * 2 ** (attempt - 1), 60))
    raise AssertionError


def query(url: str, start: date, end: date, dims: list[str], filters: list[dict], paged: bool = True) -> list[dict]:
    rows: list[dict] = []
    while True:
        body = {"startDate": str(start), "endDate": str(end), "dimensions": dims, "type": SEARCH_TYPE,
                "dataState": "final", "rowLimit": PAGE_ROWS, "startRow": len(rows)}
        if filters:
            body["dimensionFilterGroups"] = [{"filters": filters}]
        page = call("POST", f"{API}/{quote(url, safe='')}/searchAnalytics/query", body).get("rows", [])
        rows += page
        if not page or not paged:      # 빈 결과가 나올 때까지 받아야 끝까지 받은 것
            return rows


def parse_filters(text: str) -> list[dict]:
    """'query contains phone; device equals MOBILE' (모두 AND)"""
    out = []
    for part in filter(None, (p.strip() for p in text.split(";"))):
        m = re.match(r"(\S+)\s+(\S+)\s+(.+)", part)
        if not m or m[1] not in DIMENSIONS - {"date"} or m[2] not in FILTER_OPS:
            raise ValueError(f"filters 형식 오류: {part}")
        out.append({"dimension": m[1], "operator": m[2], "expression": m[3]})
    return out


def load_sites(args) -> list[dict]:
    with args.input.open(encoding="utf-8-sig", newline="") as f:
        rows = [{k: (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(f)]
    codes = [r["site_code"].lower() for r in rows]
    if len(set(codes)) != len(codes):
        raise SystemExit("[오류] sites_input.csv 에 같은 site_code 가 두 번 있습니다")
    if args.site:
        want = [s.lower() for s in args.site]
        if missing := set(want) - set(codes):
            raise SystemExit(f"[오류] sites_input.csv 에 없는 site: {', '.join(sorted(missing))}")
        rows = [r for r in rows if r["site_code"].lower() in want]
    else:
        rows = [r for r in rows if r["run"].upper() == "O"]
    jobs = []
    for r in rows:
        try:
            dims = [d.strip() for d in (r.get("dimensions") or DEFAULT_DIMENSIONS).split("|") if d.strip()]
            if args.by_date and "date" not in dims:
                dims.insert(0, "date")
            if bad := set(dims) - DIMENSIONS:
                raise ValueError(f"없는 차원: {', '.join(sorted(bad))}")
            start, end = args.start or r.get("start_date"), args.end or r.get("end_date")
            if bool(start) != bool(end):
                raise ValueError("start_date 와 end_date 는 둘 다 적거나 둘 다 비워야 합니다")
            start, end = (date.fromisoformat(start), date.fromisoformat(end)) if start else (None, None)
            if start and start > end:
                raise ValueError("start_date 가 end_date 보다 늦습니다")
            jobs.append({"code": r["site_code"].lower(), "url": r["site_url"], "dims": dims, "start": start, "end": end,
                         "filters": parse_filters(r.get("filters", ""))})
        except ValueError as e:
            raise SystemExit(f"[오류] {r['site_code']}: {e}") from None
    if not jobs:
        raise SystemExit("[오류] 추출할 site 가 없습니다 (run=O 확인)")
    return jobs


def extract(job: dict) -> dict:
    url, dims, filters = job["url"], job["dims"], job["filters"]
    today = date.today()
    final = [r["keys"][0] for r in query(url, today - timedelta(14), today, ["date"], [], paged=False)]
    last = date.fromisoformat(max(final)) if final else None
    start, end = job["start"], job["end"]
    if not start:
        if not last:
            raise RuntimeError("최근 14일 데이터가 없습니다. 기간을 직접 적으세요")
        start, end = last - timedelta(DEFAULT_DAYS - 1), last
    notes = [f"확정 데이터는 {last} 까지"] if last and end > last else []
    rows: list[dict] = []
    cursor, step = start, SPLIT_DAYS if "date" in dims else (end - start).days + 1
    while cursor <= end:
        stop = min(cursor + timedelta(step - 1), end)
        rows += query(url, cursor, stop, dims, filters)
        cursor = stop + timedelta(1)
    total = sum(r["clicks"] for r in query(url, start, end, [], filters, paged=False))
    out = []
    for r in rows:
        k = dict(zip(dims, r["keys"]))
        day = k.get("date", str(start))
        out.append([day, k.get("query", ""), int(r["clicks"]), int(r["impressions"]), r["ctr"], r["position"], job["code"].upper(),
                    day[:7], "", "", "", k.get("page", ""), k.get("country", ""), k.get("device", ""), k.get("searchAppearance", ""), start, end])
    return {"rows": out, "start": start, "end": end, "clicks": sum(r[2] for r in out), "total": int(total), "note": " / ".join(notes)}


def write_csv(path: Path, header: list[str], rows: list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="GSC 여러 site 동시 추출")
    parser.add_argument("--input", type=Path, default=SITES_CSV)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    parser.add_argument("--site", nargs="+", help="이 site_code 만 (run 값 무시)")
    parser.add_argument("--start", help="YYYY-MM-DD, CSV 기간 대신 사용")
    parser.add_argument("--end", help="YYYY-MM-DD, CSV 기간 대신 사용")
    parser.add_argument("--by-date", action="store_true", help="date 차원을 추가해 날짜별로 추출")
    parser.add_argument("--list", action="store_true", help="접근 가능한 site 목록만 출력")
    args = parser.parse_args()
    if args.list:
        for s in sorted(call("GET", API).get("siteEntry", []), key=lambda x: x["siteUrl"]):
            print(s["permissionLevel"], s["siteUrl"], sep="\t")
        return 0

    jobs, ts, t0 = load_sites(args), datetime.now().strftime("%y%m%d_%H%M%S"), time.time()
    results: dict[str, dict] = {}
    summary: dict[str, list] = {}
    with ThreadPoolExecutor(SITE_WORKERS) as pool:
        futures = {pool.submit(extract, j): j for j in jobs}
        for fut in as_completed(futures):
            j = futures[fut]
            code, dims = j["code"], "|".join(j["dims"])
            try:
                r = fut.result()
            except Exception as e:  # site 하나가 실패해도 나머지는 계속
                summary[code] = [code, "FAIL", j["start"] or "", j["end"] or "", dims, 0, 0, "", "", str(e), ""]
                print(f"[FAIL] {code}: {e}", flush=True)
                continue
            path = args.output_dir / f"gsc_{code}_{ts}.csv"
            write_csv(path, HEADER, r["rows"])
            results[code] = r
            cov = r["clicks"] / r["total"] if r["total"] else 0
            summary[code] = [code, "OK" if r["rows"] else "EMPTY", r["start"], r["end"], dims, len(r["rows"]), r["clicks"], r["total"], f"{cov:.4f}", r["note"], path.name]
            print(f"[{summary[code][1]}] {code} {r['start']} ~ {r['end']} {len(r['rows']):,}행, 클릭 {r['clicks']:,}/{r['total']:,} ({cov:.0%}) {r['note']}", flush=True)
    order = [j["code"] for j in jobs]
    write_csv(args.output_dir / f"_summary_{ts}.csv", SUMMARY_HEADER, [summary[c] for c in order])
    union = args.output_dir / f"_union_gsc_{ts}.csv"
    write_csv(union, HEADER, [row for c in order if c in results for row in results[c]["rows"]])
    failed = [c for c in order if summary[c][1] == "FAIL"]
    print(f"\nunion: {union}\n{len(results)}/{len(jobs)} site, {sum(len(r['rows']) for r in results.values()):,}행, {time.time() - t0:.0f}초" + (f"\n실패: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
