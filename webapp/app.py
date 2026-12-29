# app.py
# 2026-12-29  Jonghyun Park w/ Claude
# v1.1 (2026-12-29): 웹 화면 추가 (시작하기, 추출, 번역, 결과 보기, 제품명 관리)
"""GSC Toolkit 웹 화면. 폴더 위의 run_web.bat(윈도우) / run_web.command(맥) / run_web.py 로 실행한다.

화면은 입력 CSV 를 고치고 기존 스크립트를 그대로 실행한다. 명령줄과 결과가 같다.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd
import streamlit as st

# ════════ 설정 ════════
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import gsc_extract  # noqa: E402
import gsc_login  # noqa: E402

HOME_DIR = Path(os.environ.get("GSC_WEB_HOME", Path.home() / ".gsc-toolkit"))   # 화면에서 올린 키 파일과 토큰을 두는 곳 (폴더 밖이라 커밋되지 않음)
SETTINGS_FILE = ROOT / "webapp" / "local_settings.json"
JOBS_DIR = ROOT / "webapp" / "_jobs"
OUTPUT_DIR = ROOT / "output"
SITES_CSV = ROOT / "sites_input.csv"
TERMS_CSV = ROOT / "protected_terms.csv"
EXAMPLE_CSV = ROOT / "examples" / "example_translated.csv"
MAX_ROWS = 1000
API_LINK = "https://console.cloud.google.com/apis/library/searchconsole.googleapis.com"
CLIENT_LINK = "https://console.cloud.google.com/auth/clients"
SITE_COLUMNS = ["site_code", "site_url", "run", "start_date", "end_date", "dimensions", "filters"]
METHODS = {"english": "영어", "product_only": "제품명", "translated": "번역함", "check": "확인 필요", "failed": "번역 못 함", "skipped": "대상 아님"}


# ─── 인증 파일 위치 ───  경로만 저장한다 (내용은 저장하지 않음)
def auth_paths() -> dict[str, Path]:
    saved = {}
    if SETTINGS_FILE.exists():
        try:
            saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except ValueError:
            pass

    def pick(key: str, constant: str, name: str) -> Path:
        if saved.get(key):
            return Path(saved[key])
        return Path(constant) if Path(constant).is_file() else HOME_DIR / name

    return {"client": pick("client", gsc_login.CLIENT_JSON_PATH, "client_secret.json"),
            "token": pick("token", gsc_extract.TOKEN_JSON_PATH, "gsc_token.json")}


def logged_in() -> bool:
    return auth_paths()["token"].is_file()


# ─── 실행 ───
def run_tool(script: str, args: list[str]) -> tuple[int, str]:
    """로그를 파일로 받는다. 도중에 화면이 새로고침돼도 스크립트는 끝까지 실행된다."""
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    log = JOBS_DIR / f"{Path(script).stem}_{datetime.now():%y%m%d_%H%M%S_%f}.log"
    paths = auth_paths()
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", "GSC_CLIENT_JSON": str(paths["client"]), "GSC_TOKEN_JSON": str(paths["token"])}
    with log.open("wb") as f:
        process = subprocess.Popen([sys.executable, str(ROOT / script), *args], cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT)
    box = st.empty()
    with st.spinner("실행 중입니다"):
        while process.poll() is None:
            box.code(log.read_text(encoding="utf-8", errors="replace")[-4000:] or "...", language=None)
            time.sleep(0.4)
    box.empty()
    return process.returncode, log.read_text(encoding="utf-8", errors="replace")


def show(key: str, partial: str = "오류가 있거나 일부가 실패했습니다") -> None:
    if key not in st.session_state:
        return
    code, text = st.session_state[key]
    if code == 0:
        st.success("끝났습니다", icon=":material/check_circle:")
    else:
        st.warning(partial, icon=":material/warning:")
    st.code(text.strip() or "(출력 없음)", language=None)


def go(page: str) -> None:
    st.session_state["page"] = page


# ─── 표 ───
def read_text_table(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def save_table(path: Path, table: pd.DataFrame) -> None:
    table = table.fillna("").astype(str)
    table = table[table.apply(lambda r: any(v.strip() for v in r), axis=1)]
    path.write_bytes(table.to_csv(index=False, lineterminator="\n").encode("utf-8-sig"))


def make_site_code(url: str) -> str:
    """https://www.example.com/fr/ -> fr, sc-domain:example.kr -> example_kr"""
    if url.startswith("sc-domain:"):
        return re.sub(r"\W+", "_", url.removeprefix("sc-domain:")).lower()
    part = urlparse(url)
    return re.sub(r"\W+", "_", part.path.strip("/") or part.netloc.removeprefix("www.")).lower()


def merge_sites(table: pd.DataFrame, urls: list[str]) -> pd.DataFrame:
    """이미 있는 줄은 그대로 두고 없는 site 만 추가한다. 예시(example) 줄은 뺀다."""
    table = table[~table["site_url"].str.contains(r"example\.", regex=True)]
    codes, have, new = set(table["site_code"]), set(table["site_url"]), []
    for url in urls:
        if url in have:
            continue
        base = code = make_site_code(url)
        n = 2
        while code in codes:
            code, n = f"{base}_{n}", n + 1
        codes.add(code)
        new.append({**dict.fromkeys(SITE_COLUMNS, ""), "site_code": code, "site_url": url, "run": "X"})
    return pd.concat([table, pd.DataFrame(new, columns=SITE_COLUMNS)], ignore_index=True)


@st.cache_data(show_spinner="파일을 읽는 중입니다", max_entries=3)
def load_result(path: str, _mtime: float) -> pd.DataFrame:
    """site 와 검색어별로 합친다. 평균 순위는 노출수 가중평균."""
    wanted = {"Query", "Clicks", "Impressions", "Position", "Site", "Query Trans", "lang", "translate_method"}
    raw = pd.read_csv(path, encoding="utf-8-sig", usecols=lambda c: c in wanted, keep_default_na=False)
    for c in ("Query Trans", "lang", "translate_method"):
        if c not in raw:
            raw[c] = ""
    for c in ("Clicks", "Impressions", "Position"):
        raw[c] = pd.to_numeric(raw[c], errors="coerce").fillna(0)
    raw["weight"] = raw["Position"] * raw["Impressions"]
    out = raw.groupby(["Site", "Query"], as_index=False, sort=False).agg(
        {"Clicks": "sum", "Impressions": "sum", "weight": "sum", "Query Trans": "first", "lang": "first", "translate_method": "first"})
    out["CTR"] = out["Clicks"] / out["Impressions"].where(out["Impressions"] > 0)
    out["Position"] = out["weight"] / out["Impressions"].where(out["Impressions"] > 0)
    return out.drop(columns="weight").sort_values("Clicks", ascending=False, ignore_index=True)


def result_files(translated: bool | None = None) -> list[Path]:
    files = [p for p in OUTPUT_DIR.glob("_union_gsc_*.csv") if translated is None or p.stem.endswith("_translated") == translated]
    return sorted(files, key=lambda p: p.stat().st_mtime, reverse=True)


# ─── 화면 ───
def page_start() -> None:
    st.title("시작하기")
    st.write("구글 검색에서 내 사이트가 **어떤 검색어로** 노출되고 클릭됐는지 모아 보고, 외국어 검색어는 영어로 번역합니다.")
    with st.container(border=True):
        st.subheader("먼저 구경하기")
        st.write("로그인 없이 가상의 예시 데이터로 결과 화면을 볼 수 있습니다.")
        st.button("예시로 둘러보기", icon=":material/visibility:", on_click=go, args=("결과 보기",))

    paths = auth_paths()
    st.subheader("내 사이트 연결하기")
    st.caption("처음 한 번만 하면 됩니다. 조회 권한만 쓰므로 Search Console 설정은 바뀌지 않습니다.")
    with st.container(border=True):
        st.markdown("**1. 구글에서 API 켜기**")
        st.write("구글 클라우드에 로그인하고 프로젝트를 고른 뒤(없으면 새로 만들기) **사용**을 누릅니다. 이미 켜져 있으면 넘어가세요.")
        st.link_button("Search Console API 열기", API_LINK, icon=":material/open_in_new:")
    with st.container(border=True):
        st.markdown("**2. 열쇠 파일(JSON) 받기**")
        st.write("**클라이언트 만들기**를 누르고 애플리케이션 유형을 **데스크톱 앱**으로 고릅니다. 만든 뒤 나오는 **JSON 다운로드**로 받은 파일을 아래에 올리세요.")
        st.link_button("클라이언트 만들기 열기", CLIENT_LINK, icon=":material/open_in_new:")
        upload = st.file_uploader("받은 JSON 파일", type="json")
        if upload is not None:
            try:
                ok = "client_id" in json.loads(upload.getvalue())["installed"]
            except (ValueError, KeyError, TypeError):
                ok = False
            if not ok:
                st.error("데스크톱 앱용 클라이언트 JSON 이 아닙니다. 애플리케이션 유형을 '데스크톱 앱' 으로 만들었는지 확인하세요.")
            else:
                target = HOME_DIR / "client_secret.json"
                if not target.exists() or target.read_bytes() != upload.getvalue():
                    HOME_DIR.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(upload.getvalue())
                SETTINGS_FILE.write_text(json.dumps({"client": str(target), "token": str(HOME_DIR / "gsc_token.json")}, indent=2), encoding="utf-8")
                paths = auth_paths()
        if paths["client"].is_file():
            st.success("열쇠 파일이 준비됐습니다", icon=":material/check_circle:")
    with st.container(border=True):
        st.markdown("**3. 구글 로그인**")
        st.write("새 탭이 열리면 Search Console 을 쓰는 계정으로 로그인하고 허용을 누릅니다. '확인되지 않은 앱' 은 직접 만든 앱이라 나오는 안내이니 **고급 → 이동**을 누르세요.")
        done = paths["token"].is_file()
        if st.button("다시 로그인" if done else "구글로 로그인", type="secondary" if done else "primary", disabled=not paths["client"].is_file(), key="login"):
            st.session_state["login_result"] = run_tool("gsc_login.py", ["--force"] if done else [])
            st.rerun()
        if "login_result" in st.session_state and st.session_state["login_result"][0]:
            show("login_result", "로그인하지 못했습니다. '액세스 차단됨' 이 나왔다면 구글 클라우드의 대상 메뉴에서 이 계정을 테스트 사용자로 추가하세요")
        if done:
            st.success("로그인돼 있습니다", icon=":material/check_circle:")
            st.button("추출하러 가기", type="primary", icon=":material/arrow_forward:", on_click=go, args=("추출",))


def page_extract() -> None:
    state = st.session_state
    st.title("추출")
    st.caption("추출할 사이트에 체크하고 기간을 고르세요. 여러 사이트를 동시에 가져옵니다.")
    if not logged_in():
        st.warning("먼저 '시작하기' 에서 구글 로그인을 하세요.", icon=":material/login:")
    if "sites" not in state:
        state["sites"], state["sites_version"] = read_text_table(SITES_CSV), 0
    if st.button("내 사이트 목록 가져오기", icon=":material/sync:", disabled=not logged_in(), help="이미 있는 줄은 그대로 두고 없는 사이트만 추가합니다."):
        code, text = run_tool("gsc_extract.py", ["--list"])
        urls = [line.split("\t", 1)[1] for line in text.splitlines() if "\t" in line]
        if code == 0 and urls:
            state["sites"] = merge_sites(state["sites"], urls)
            state["sites_version"] += 1
            save_table(SITES_CSV, state["sites"])
            st.toast(f"사이트 {len(urls)}개 확인")
        else:
            st.error(text.strip() or "접근할 수 있는 사이트가 없습니다. 로그인한 계정을 확인하세요.")
    advanced = st.toggle("고급 설정 보기", help="사이트마다 기간, 차원, 필터를 따로 정합니다.")
    base = state["sites"].copy()
    base["run"] = base["run"].str.upper().eq("O")
    edited = st.data_editor(
        base, hide_index=True, num_rows="dynamic", height=320, key=f"sites_{state['sites_version']}",
        column_order=["run", *[c for c in SITE_COLUMNS if c != "run"]] if advanced else ["run", "site_code", "site_url"],
        column_config={
            "run": st.column_config.CheckboxColumn("추출", default=False, width="small"),
            "site_code": st.column_config.TextColumn("이름", width="small"), "site_url": st.column_config.TextColumn("사이트", width="large"),
            "start_date": "시작일", "end_date": "종료일",
            "dimensions": st.column_config.TextColumn("차원", help="비우면 query. 예: query|device"),
            "filters": st.column_config.TextColumn("필터", help="예: query contains phone; device equals MOBILE"),
        })
    left, right = st.columns([1.2, 2])
    period = left.radio("기간", ["최근 7일", "직접 고르기"] + (["표에 적은 기간"] if advanced else []), horizontal=True)
    args, dates_ok = [], True
    if period == "직접 고르기":
        last = date.today() - timedelta(3)
        picked = right.date_input("시작일과 종료일", (last - timedelta(6), last), max_value=date.today())
        dates_ok = isinstance(picked, tuple) and len(picked) == 2
        if dates_ok:
            args = ["--start", str(picked[0]), "--end", str(picked[1])]
    if st.checkbox("날짜별로 나눠 받기", help="추이를 볼 수 있지만 행이 많이 늘어납니다."):
        args.append("--by-date")
    chosen = int(edited["run"].fillna(False).sum())
    if st.button(f"{chosen}개 사이트 추출", type="primary", disabled=not (chosen and logged_in() and dates_ok), key="extract"):
        table = edited.copy()
        table["run"] = table["run"].fillna(False).map({True: "O", False: "X"})
        save_table(SITES_CSV, table)
        if period == "최근 7일":     # 표에 남아 있는 기간은 무시한다
            table[["start_date", "end_date"]] = ""
        JOBS_DIR.mkdir(parents=True, exist_ok=True)
        run_input = JOBS_DIR / "sites_run.csv"
        save_table(run_input, table)
        state["extract_result"] = run_tool("gsc_extract.py", ["--input", str(run_input), *args])
    show("extract_result", "일부 사이트가 실패했습니다. 성공한 사이트는 저장됐습니다")
    if "extract_result" in state:
        a, b, _ = st.columns([1, 1, 3])
        a.button("결과 보기", icon=":material/table_view:", on_click=go, args=("결과 보기",))
        b.button("영어로 번역하기", icon=":material/translate:", on_click=go, args=("번역",))


def page_translate() -> None:
    state = st.session_state
    st.title("번역")
    st.caption("영어 검색어와 제품명은 그대로 두고, 나머지만 영어로 번역합니다.")
    files = result_files(translated=False)
    if not files:
        st.info("번역할 결과가 없습니다. 먼저 추출하세요.")
        return
    path = st.selectbox("파일", files, format_func=lambda p: p.name)
    top = st.number_input("사이트마다 클릭 상위 몇 개까지 번역할까요?", 100, 50000, 1000, 100, help="무료 번역은 많이 보내면 한동안 막힙니다. 1,000개 정도가 알맞습니다.")
    args, token = ["--input", str(path), "--top", str(top)], (path.name, top)
    a, b, _ = st.columns([1.2, 1, 3])
    if a.button("미리보기", help="어떤 검색어를 번역할지만 확인합니다. 외부로 보내지 않습니다.", key="preview"):
        state["translate_result"], state["translate_ready"] = run_tool("gsc_translate.py", [*args, "--dry-run"]), token
    if b.button("번역", type="primary", key="translate"):
        state["translate_result"], state["translate_ready"] = run_tool("gsc_translate.py", args), None
    if state.get("translate_ready") == token and state["translate_result"][0] == 0:
        m = re.search(r"새로 번역 ([\d,]+)", state["translate_result"][1])
        count = int(m[1].replace(",", "")) if m else 0
        st.info(f"새로 번역할 검색어 {count:,}개, 구글 번역 호출 약 {-(-count // 100):,}회입니다." + (" 100회를 넘으면 중간에 막힐 수 있습니다." if count > 10000 else ""))
    show("translate_result", "번역하지 못한 검색어가 있습니다. 한두 시간 뒤 다시 누르면 남은 것만 이어서 번역합니다")
    if "translate_result" in state and state.get("translate_ready") is None:
        st.button("결과 보기", icon=":material/table_view:", on_click=go, args=("결과 보기",))
    st.caption("번역할 때 검색어가 구글 번역으로 전송됩니다.")


def page_results() -> None:
    st.title("결과 보기")
    files = [*result_files(), EXAMPLE_CSV]
    path = st.selectbox("파일", files, format_func=lambda p: "예시 데이터 (가상)" if p == EXAMPLE_CSV else p.name + ("  (번역 포함)" if p.stem.endswith("_translated") else ""))
    data = load_result(str(path), path.stat().st_mtime)
    a, b, c = st.columns([1.3, 1.3, 1])
    sites = a.multiselect("사이트", sorted(data["Site"].unique()), placeholder="전체")
    word = b.text_input("검색어 찾기", placeholder="원문이나 영어로 검색")
    present = [m for m in METHODS if m in set(data["translate_method"])]
    method = c.selectbox("번역 상태", ["전체", *present], format_func=lambda m: METHODS.get(m, m))
    view = data
    if sites:
        view = view[view["Site"].isin(sites)]
    if word.strip():
        w = word.strip()
        view = view[view["Query"].astype(str).str.contains(w, case=False, regex=False) | view["Query Trans"].astype(str).str.contains(w, case=False, regex=False)]
    if method != "전체":
        view = view[view["translate_method"] == method]
    clicks, shown = view["Clicks"].sum(), view["Impressions"].sum()
    for box, label, value in zip(st.columns(4), ("클릭", "노출", "CTR", "검색어"),
                                 (f"{clicks:,.0f}", f"{shown:,.0f}", f"{clicks / shown:.1%}" if shown else "-", f"{len(view):,}")):
        box.metric(label, value, border=True)
    table = view.head(MAX_ROWS).assign(translate_method=lambda d: d["translate_method"].map(METHODS).fillna(""), CTR=lambda d: d["CTR"] * 100)
    st.dataframe(
        table, hide_index=True, height=460, column_order=["Site", "Query", "Query Trans", "Clicks", "Impressions", "CTR", "Position", "translate_method"],
        column_config={
            "Site": st.column_config.TextColumn("사이트", width="small"), "Query": st.column_config.TextColumn("검색어 (원문)", width="medium"),
            "Query Trans": st.column_config.TextColumn("영어", width="medium"),
            "Clicks": st.column_config.ProgressColumn("클릭", format="localized", min_value=0, max_value=float(max(view["Clicks"].max() if len(view) else 1, 1))),
            "Impressions": st.column_config.NumberColumn("노출", format="localized"), "CTR": st.column_config.NumberColumn("CTR", format="%.1f%%"),
            "Position": st.column_config.NumberColumn("평균 순위", format="%.1f"), "translate_method": "번역 상태",
        })
    if len(view) > MAX_ROWS:
        st.caption(f"클릭 상위 {MAX_ROWS:,}개만 표시합니다. 전체는 내려받아 보세요.")
    st.download_button("지금 조건으로 CSV 내려받기", lambda: view.to_csv(index=False).encode("utf-8-sig"), file_name=f"{path.stem}_filtered.csv", icon=":material/download:")
    with st.expander("이름이 잘못 번역됐나요?"):
        with st.form("add_term", clear_on_submit=True, border=False):
            x, y = st.columns(2)
            term = x.text_input("번역하지 않을 이름", placeholder="예: 포토캠")
            english = y.text_input("영어로 쓸 이름 (그대로 두려면 비우기)", placeholder="예: photocam")
            if st.form_submit_button("추가") and term.strip():
                terms = read_text_table(TERMS_CSV)
                terms = terms[terms["term"].str.lower() != term.strip().lower()]
                save_table(TERMS_CSV, pd.concat([terms, pd.DataFrame([{"term": term.strip(), "english": english.strip(), "kind": "user"}])], ignore_index=True))
                st.session_state.pop("terms", None)
                st.success("추가했습니다. '번역' 에서 다시 실행하면 반영됩니다.")


def page_terms() -> None:
    state = st.session_state
    st.title("제품명 관리")
    st.caption("여기 적은 이름은 번역하지 않습니다. 영어 이름을 적으면 그 이름으로 바꿉니다.")
    if "terms" not in state:
        state["terms"], state["terms_version"] = read_text_table(TERMS_CSV), state.get("terms_version", 0) + 1
    edited = st.data_editor(state["terms"], hide_index=True, num_rows="dynamic", height=460, key=f"terms_{state['terms_version']}",
                            column_config={"term": "번역하지 않을 이름", "english": "영어 이름", "kind": "분류"})
    if st.button("저장", type="primary"):
        save_table(TERMS_CSV, edited)
        st.success("저장했습니다. '번역' 에서 다시 실행하면 반영됩니다.")


PAGES = {"시작하기": page_start, "추출": page_extract, "번역": page_translate, "결과 보기": page_results, "제품명 관리": page_terms}

st.set_page_config(page_title="GSC Toolkit", page_icon=":material/travel_explore:", layout="wide")
if "page" not in st.session_state:
    st.session_state["page"] = "추출" if logged_in() else "시작하기"
with st.sidebar:
    st.header("GSC Toolkit")
    page = st.radio("화면", list(PAGES), label_visibility="collapsed", key="page")
    st.divider()
    st.caption("로그인됨" if logged_in() else "로그인 전")
PAGES[page]()
