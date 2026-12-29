# webapp_spec.py
# 2026-12-29  Jonghyun Park w/ Claude
"""웹 화면 점검. 실행: python spec/webapp_spec.py

임시 폴더의 사본에서 실행한다. 실제 입력 파일과 토큰을 건드리지 않고, 구글에 요청을 보내지 않는다.
"""
import csv
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from streamlit.testing.v1 import AppTest
from streamlit.util import calc_hash

SOURCE = Path(__file__).resolve().parent.parent
ROOT = Path(tempfile.mkdtemp()) / "gsc"
shutil.copytree(SOURCE, ROOT, ignore=shutil.ignore_patterns(".git", "output", "_jobs", "local_settings.json", "translate_cache.csv", "__pycache__", "docs"))
os.environ.update(GSC_WEB_HOME=str(ROOT / "home"), GSC_TOKEN_JSON=str(ROOT / "none.json"), GSC_CLIENT_JSON=str(ROOT / "none2.json"))
APP = ROOT / "webapp" / "app.py"
(ROOT / "protected_terms.csv").write_text("term,english,kind\nacme,,brand\n포토캠,photocam,local\n", encoding="utf-8-sig")
(ROOT / "output").mkdir()
UNION = ROOT / "output" / "_union_gsc_260101_000000.csv"
UNION.write_text("Date,Query,Clicks,Impressions,CTR,Position,Site,Month,Query Trans\n2026-01-01,포토캠 가격,5,10,0.5,1,KR,2026-01,\n2026-01-02,포토캠 가격,5,30,0.1,3,KR,2026-01,\n2026-01-01,acme,7,10,0.7,1,FR,2026-01,\n", encoding="utf-8-sig")


URLS = {"Home": "", "사용 설명": "guide", "추출": "extract", "번역": "translate", "결과 보기": "results", "제품명 관리": "terms"}


def open_page(name: str) -> AppTest:
    at = AppTest.from_file(str(APP), default_timeout=60)
    at._page_hash = calc_hash(URLS[name])   # AppTest.switch_page 는 함수로 만든 화면을 열지 못한다
    at.run()
    assert not at.exception, at.exception
    return at


def button(at, key):
    return next(b for b in at.button if b.key == key or b.label == key)


def spec_pages_open_without_login():
    for name in URLS:
        assert open_page(name).title[0].value == name


def spec_first_visit_starts_at_guide_and_example_button_works():
    at = AppTest.from_file(str(APP), default_timeout=60).run()
    assert at.title[0].value == "Home" and button(at, "login").disabled
    button(at, "예시로 둘러보기").click().run()
    assert not at.exception and at.title[0].value == "결과 보기"


def spec_extract_blocked_without_login():
    assert button(open_page("추출"), "extract").disabled


def spec_dates_merged_with_weighted_position():
    row = open_page("결과 보기").dataframe[0].value.set_index("Query").loc["포토캠 가격"]
    assert row["Clicks"] == 10 and row["Impressions"] == 40 and abs(row["Position"] - 2.5) < 1e-9


def spec_translate_preview_sends_nothing():
    at = open_page("번역")
    button(at, "preview").click().run()
    assert not at.exception and any("새로 번역할 검색어 1개" in i.value for i in at.info), [c.value for c in at.code]
    assert not (ROOT / "translate_cache.csv").exists()


def spec_add_term_from_results():
    at = open_page("결과 보기")
    at.text_input[1].set_value("새이름")
    at.text_input[2].set_value("newname")
    button(at, "추가").click().run()
    with (ROOT / "protected_terms.csv").open(encoding="utf-8-sig") as f:
        assert {r["term"]: r["english"] for r in csv.DictReader(f)}["새이름"] == "newname"


def spec_stale_cache_dropped_when_term_added():
    sys.path.insert(0, str(ROOT))
    import gsc_translate as g
    sent = []
    g.call_google = lambda lang, lines: sent.append(lines) or ["photocam price" for _ in lines]
    g.CACHE_CSV.write_text("lang,text,english,method\nko,photocam 가격,camera price,translated\n", encoding="utf-8-sig")
    sys.argv = ["x", "--input", str(UNION)]
    assert g.main() == 0 and sent == [["photocam 가격"]]
    sent.clear()
    assert g.main() == 0 and not sent
    with UNION.with_name(UNION.stem + "_translated.csv").open(encoding="utf-8-sig") as f:
        assert next(csv.DictReader(f))["Query Trans"] == "photocam price"


def spec_tone_applied_saved_and_restored():
    at = open_page("추출")
    assert at.sidebar.radio[0].value == "시스템" and not any("#3A3F47" in m.value for m in at.markdown)
    at.sidebar.radio[0].set_value("그레이").run()
    assert not at.exception and any("#3A3F47" in m.value for m in at.markdown)
    saved = ROOT / "webapp" / "local_settings.json"
    assert json.loads(saved.read_text(encoding="utf-8")) == {"tone": "그레이"}
    assert open_page("Home").sidebar.radio[0].value == "그레이"
    saved.unlink()


def spec_home_shows_status_when_logged_in():
    token = ROOT / "home" / "gsc_token.json"
    token.parent.mkdir(exist_ok=True)
    token.write_text("{}")
    try:
        at = open_page("Home")
        assert any("연결됨" in m.value for m in at.markdown) and any("추출할 사이트" in m.value for m in at.markdown)
    finally:
        token.unlink()


def spec_merge_sites():
    os.chdir(ROOT)
    text = APP.read_text(encoding="utf-8").split("PAGES = {")[0]
    scope = {"__file__": str(APP), "__name__": "app"}
    exec(compile(text, str(APP), "exec"), scope)
    table = scope["read_text_table"](ROOT / "sites_input.csv").head(0)
    out = scope["merge_sites"](table, ["https://www.shop.test/fr/", "https://www.shop.test/", "sc-domain:shop.test", "https://m.shop.test/fr/"])
    assert list(out["site_code"]) == ["fr", "shop_test", "shop_test_2", "fr_2"] and set(out["run"]) == {"X"}


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    failed = 0
    for name, fn in [(n, f) for n, f in globals().items() if n.startswith("spec_")]:
        try:
            fn()
            print("OK  ", name)
        except Exception as e:
            failed += 1
            print("FAIL", name, type(e).__name__, str(e)[:500])
    shutil.rmtree(ROOT.parent, ignore_errors=True)
    sys.exit(bool(failed))
