# ui.py
# 2026-12-29  Jonghyun Park w/ Claude
# v1.2 (2026-12-29): 화면 스타일, 화면 톤 4가지, 테마 유지
"""화면 공통 부품: 스타일, 화면 톤, 머리말, 숫자 타일."""
from __future__ import annotations

import html

import streamlit as st

VERSION = "v1.2"

# 색: 라이트, 다크 어느 테마에서도 맞도록 반투명 + 글자색 상속 (테마를 바꿔도 다시 그릴 필요 없음)
NEUTRAL = {"INK": "inherit", "SIGNAL": "#6366F1", "DONE": "#22A355", "WARN": "#D98A0B", "ERR": "#E5484D",
           "MUTED": "#8B93A1", "LINE": "rgba(128,128,128,0.22)", "CARD": "rgba(128,128,128,0.04)",
           "SUB": "rgba(128,128,128,0.08)", "CODE": "inherit", "GUIDE": "light-dark(#B45309, #FBBF24)",
           "WARN_BG": "rgba(217,138,11,0.14)", "SIG_BG": "rgba(99,102,241,0.14)", "ERR_BG": "rgba(229,72,77,0.14)",
           "DONE_BG": "rgba(34,163,85,0.14)"}


# 화면 톤 4가지 (사이드바). '시스템' 은 오른쪽 위 ⋮ > Settings 테마 그대로, 나머지는 배경, 글자색을 덮어씀
TONE_COLORS = {
    "라이트": {"scheme": "light", "bg": "#FFFFFF", "side": "#F6F7F9", "ink": "#1F2328", "sub": "#6B7280", "field": "#FFFFFF", "line": "#D8DCE2"},
    "다크": {"scheme": "dark", "bg": "#0F1115", "side": "#161A21", "ink": "#E6E8EB", "sub": "#9AA3AF", "field": "#1E232B", "line": "#2E3440"},
    "그레이": {"scheme": "dark", "bg": "#3A3F47", "side": "#33373E", "ink": "#E4E6EA", "sub": "#AEB4BE", "field": "#464B54", "line": "#555B65"},
}
TONES = ["시스템", "라이트", "다크", "그레이"]


# 표(데이터 그리드)는 캔버스 그림이라 CSS 배경색이 안 먹는다 → 실제 테마와 화면 톤의 밝기가 다르면 색을 반전해서 맞춤
#   (실제 테마, 화면 톤) → 반전 비율
GRID_INVERT = {("light", "다크"): 0.92, ("light", "그레이"): 0.76, ("dark", "라이트"): 1.0}


def grid_css(tone: str) -> str:
    """화면 톤과 실제 테마가 다를 때 표 색을 맞추는 CSS (같으면 빈 문자열)."""
    ratio = GRID_INVERT.get((getattr(getattr(st.context, "theme", None), "type", None) or "light", tone))
    if not ratio:
        return ""
    return f"""
<style>
[data-testid="stDataFrameResizable"] {{ filter: invert({ratio}) hue-rotate(180deg); }}
</style>
"""


def tone_css(c: dict) -> str:
    return f"""
<style>
[data-testid="stApp"], [data-testid="stHeader"] {{ background: {c['bg']} !important; color: {c['ink']} !important; color-scheme: {c['scheme']}; }}
[data-testid="stSidebar"] {{ background: {c['side']} !important; color-scheme: {c['scheme']}; }}
[data-testid="stSidebar"] *, [data-testid="stApp"] p, [data-testid="stApp"] li, [data-testid="stApp"] label,
[data-testid="stApp"] h1, [data-testid="stApp"] h2, [data-testid="stApp"] h3,
[data-testid="stApp"] span:not([class^="dsl-"]), [data-testid="stMarkdownContainer"] {{ color: {c['ink']}; }}
[data-testid="stApp"] input, [data-testid="stApp"] textarea, [data-baseweb="select"] > div,
[data-testid="stApp"] [data-baseweb="input"] {{ background: {c['field']} !important; color: {c['ink']} !important;
    border-color: {c['line']} !important; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * {{ color: {c['sub']} !important; }}
[data-testid="stFileUploaderDropzone"], button[data-testid^="stBaseButton-secondary"], button[data-testid^="stBaseButton-minimal"],
[data-testid="stNumberInputContainer"] button, [data-testid="stTextInputRootElement"], [data-testid="stNumberInputContainer"], [data-testid="stDateInputField"],
[data-testid="stTimeInputTimeDisplay"], [data-testid="stElementToolbarButtonContainer"], [data-testid="stApp"] pre,
[data-testid="stSelectbox"] [role="group"], [data-testid="stMultiSelect"] [role="group"],
[data-baseweb="popover"] > div, [data-baseweb="popover"] ul, [role="listbox"], :has(> [role="listbox"]),
[data-testid="stTooltipContent"] {{ background: {c['field']} !important; color: {c['ink']} !important;
    border-color: {c['line']} !important; }}
[data-testid="stFileUploaderDropzone"] *, [data-baseweb="popover"] *, [role="listbox"] *, [data-testid="stTooltipIcon"] * {{ color: {c['ink']} !important; }}
[data-testid="stApp"] input::placeholder, [data-testid="stApp"] textarea::placeholder {{ color: {c['sub']} !important; opacity: 1; }}
[data-testid="stSelectbox"] svg, [data-testid="stMultiSelect"] svg, [data-testid="stSelectbox"] button, [data-testid="stMultiSelect"] button {{
    color: {c['sub']} !important; }}
code {{ background: {c['field']} !important; color: {c['ink']} !important; }}
[data-testid="stPopoverButton"], [data-testid="stPopoverButton"] * {{ background-color: {c['field']} !important; color: {c['ink']} !important; border-color: {c['line']} !important; }}
[data-testid="stPopoverBody"] {{ background: {c['side']} !important; border: 1px solid {c['line']} !important; color-scheme: {c['scheme']}; }}
[data-testid="stPopoverBody"] button:disabled {{ opacity: .4; }}
[data-testid="stPopoverBody"] input::placeholder, [data-testid="stPopoverBody"] input:disabled {{ -webkit-text-fill-color: {c['sub']} !important; opacity: 1; }}
[data-testid="stPopoverBody"] *:not([data-testid="stCaptionContainer"] *) {{ color: {c['ink']} !important; }}
[data-testid="stExpander"] details, [data-testid="stForm"] {{ border-color: {c['line']} !important; }}
/* 단추 묶음(세그 DSL 펼침 단계 등), 꺼진 토글, 안 고른 라디오가 톤과 상관없이 흰색으로 남던 것 */
[data-testid="stButtonGroup"] button {{ background: {c['field']} !important; }}
[data-testid="stButtonGroup"] button:not([aria-checked="true"]):not([aria-pressed="true"]) {{ color: {c['ink']} !important; border-color: {c['line']} !important; }}
[data-testid="stButtonGroup"] button:not([aria-checked="true"]):not([aria-pressed="true"]) * {{ color: {c['ink']} !important; }}
[data-testid="stCheckbox"] label:has(input[role="switch"]:not(:checked)) > div:first-of-type {{ background: {c['line']} !important; }}
[data-testid="stRadioOption"]:has(input:not(:checked)) > div > div:first-child {{ background: {c['field']} !important; border-color: {c['line']} !important; }}
/* 링크 버튼, 상자 테두리, 구분선, 안 고른 체크박스, ? 아이콘, 버전 표시 */
[data-testid^="stBaseLinkButton-secondary"] {{ background: {c['field']} !important; border-color: {c['line']} !important; }}
[data-testid="stVerticalBlock"], [data-testid="stApp"] hr, [data-testid="stSidebar"] hr, button:disabled {{ border-color: {c['line']} !important; }}
[data-testid="stSidebarNavSeparator"], [data-testid="stTabs"] [role="tablist"] {{ border-color: {c['line']} !important; }}
[data-testid="stCheckbox"] label:has(input:not([role="switch"]):not(:checked)) > div:first-of-type {{ background: {c['field']} !important; border-color: {c['line']} !important; }}
[data-testid="stTooltipIcon"] svg {{ stroke: {c['sub']} !important; color: {c['sub']} !important; }}
[data-testid="stCaptionContainer"] {{ opacity: 1 !important; }}
section[data-testid="stSidebar"] {{ color: {c['ink']} !important; }}
/* 강조 버튼 글자는 어느 톤에서도 흰색 */
button[data-testid^="stBaseButton-primary"]:not(:disabled) * {{ color: #FFFFFF !important; }}
</style>
"""


def build_css(p: dict) -> str:
    return f"""
<style>
@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/variable/pretendardvariable-dynamic-subset.min.css');
html, body, [class*="css"], [data-testid="stAppViewContainer"], [data-testid="stSidebar"],
.stMarkdown, .stButton button, .stTabs, input, textarea, select, label, p, h1, h2, h3, h4, li, td, th {{
  font-family: 'Pretendard Variable', Pretendard, -apple-system, 'Malgun Gothic', sans-serif !important;
}}
.block-container {{ padding-top: 3.2rem; max-width: 1200px; }}
h1 {{ font-weight: 700; letter-spacing: -0.025em; font-size: 1.4rem !important; color: {p['INK']}; }}
h2, h3 {{ font-weight: 650; letter-spacing: -0.015em; color: {p['INK']}; }}
h2 {{ font-size: 1.15rem !important; }} h3 {{ font-size: 1.0rem !important; }}
code, pre {{ font-size: 0.82rem !important; }}

/* 사용설명 메뉴: 글자, 아이콘 색만 다르게. 테두리, 음영은 선택된 메뉴처럼 보여서 쓰지 않음 */
[data-testid="stSidebar"] a[href$="/guide"] * {{ color: {p['GUIDE']} !important; font-weight: 700 !important; }}
/* 사용설명 첫 줄: 설정 → 실행 → 확인 */
.gsc-flow {{ display: flex; align-items: center; gap: 12px; margin: .2rem 0 .7rem; }}
.gsc-flow .box {{ flex: 1; display: flex; flex-direction: column; gap: 3px; padding: 18px 20px; border-radius: 20px;
  background: {p['SUB']}; }}
.gsc-flow .box small {{ font-size: .74rem; font-weight: 600; color: {p['SIGNAL']}; }}
.gsc-flow .box b {{ font-size: 1.15rem; font-weight: 700; letter-spacing: -0.02em; }}
.gsc-flow .box span {{ font-size: .86rem; opacity: .7; }}
.gsc-flow .arr {{ opacity: .4; font-size: 1.1rem; }}
.gsc-flow-note {{ font-size: .88rem; opacity: .75; margin-bottom: 1rem; }}
@media (max-width: 700px) {{ .gsc-flow {{ flex-direction: column; align-items: stretch; }} .gsc-flow .arr {{ display: none; }} }}

/* 카드형 컨테이너 (st.container(border=True), expander, form) */
[data-testid="stVerticalBlockBorderWrapper"]:has(> div > [data-testid="stVerticalBlock"]) {{
  border-radius: 20px; }}
[data-testid="stForm"], [data-testid="stExpander"] details {{
  border: 1px solid {p['LINE']} !important; border-radius: 20px !important; background: {p['CARD']};
  box-shadow: 0 1px 2px rgba(16,24,40,.04); }}
.stTabs [data-baseweb="tab-list"] {{ gap: 4px; border-bottom: 1px solid {p['LINE']}; }}
.stTabs [data-baseweb="tab"] {{ padding: 8px 14px; border-radius: 16px 16px 0 0; font-weight: 550; }}
.stButton > button, .stFormSubmitButton > button {{ border-radius: 16px; font-weight: 600; padding: 0.45rem 1.1rem; }}
.stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"] {{
  box-shadow: 0 1px 2px rgba(79,70,229,.25); }}
[data-testid="stSidebar"] {{ border-right: 1px solid {p['LINE']}; }}
[data-testid="stCaptionContainer"] {{ color: {p['MUTED']}; }}

/* 안내, 코드, 파일 올리기, 목록 창 모서리 (입력 칸, 버튼은 config.toml 의 baseRadius) */
[data-testid="stAlertContainer"], [data-testid="stCode"] pre, [data-testid="stFileUploaderDropzone"],
[data-testid="stDataFrameResizable"], [data-baseweb="popover"] > div {{ border-radius: 16px !important; }}

/* 체크박스는 모서리를 키우면 라디오 버튼처럼 보여서 작게 유지 */
label:has(> span > input[type="checkbox"]:not([role="switch"])) > div:not([data-testid]) {{ border-radius: 3px !important; }}

/* 페이지 머리 */
.gsc-eyebrow {{ font-size: .78rem; font-weight: 600; letter-spacing: .06em; color: {p['SIGNAL']};
              text-transform: uppercase; line-height: 1.6; padding-top: 2px; margin-bottom: 0; }}

/* 숫자 타일 */
.gsc-tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 12px; margin: 0.2rem 0 1.4rem; }}
.gsc-tile {{ background: {p['CARD']}; border: 1px solid {p['LINE']}; border-radius: 20px; padding: 14px 16px;
           box-shadow: 0 1px 2px rgba(16,24,40,.04); }}
.gsc-tile .k {{ font-size: .8rem; color: {p['MUTED']}; font-weight: 500; }}
.gsc-tile .v {{ font-size: 1.2rem; font-weight: 700; color: {p['INK']}; letter-spacing: -0.02em; margin-top: 2px; }}
.gsc-tile .s {{ font-size: .78rem; color: {p['MUTED']}; margin-top: 2px; }}

/* 번호 붙은 단계 목록 */
.gsc-steps {{ counter-reset: s; list-style: none; padding: 0; margin: 0.4rem 0 1rem; }}
.gsc-steps li {{ counter-increment: s; position: relative; padding: 10px 12px 10px 46px; border: 1px solid {p['LINE']};
               border-radius: 18px; margin-bottom: 8px; background: {p['CARD']}; }}
.gsc-steps li::before {{ content: counter(s); position: absolute; left: 12px; top: 10px; width: 24px; height: 24px;
               border-radius: 50%; background: {p['SIG_BG']}; color: {p['SIGNAL']}; font-weight: 700; font-size: .8rem;
               display: flex; align-items: center; justify-content: center; }}
.gsc-steps li.off {{ opacity: .45; }}
.gsc-steps li b {{ color: {p['INK']}; }}
.gsc-steps li span {{ display: block; color: {p['MUTED']}; font-size: .82rem; margin-top: 2px; }}
</style>
"""


def page_header(title: str, sub: str = "", eyebrow: str = ""):
    """페이지 제목 + 설명 (공통 머리)."""
    if eyebrow:
        st.markdown(f'<div class="gsc-eyebrow">{html.escape(eyebrow)}</div>', unsafe_allow_html=True)
    st.title(title)
    if sub:
        st.caption(sub)


def tiles(items: list[tuple[str, str, str]]):
    """숫자 타일 한 줄. items: [(라벨, 값, 보조문구)]"""
    cells = "".join(f'<div class="gsc-tile"><div class="k">{html.escape(k)}</div><div class="v">{v}</div>'
                    f'<div class="s">{s}</div></div>' for k, v, s in items)
    st.markdown(f'<div class="gsc-tiles">{cells}</div>', unsafe_allow_html=True)


def flow(items: list[tuple[str, str, str]], note: str = ""):
    """가로 흐름. items: [(작은 글씨, 이름, 설명)]"""
    boxes = '<span class="arr">→</span>'.join(
        f'<div class="box"><small>{html.escape(a)}</small><b>{html.escape(b)}</b><span>{html.escape(c)}</span></div>' for a, b, c in items)
    st.markdown(f'<div class="gsc-flow">{boxes}</div>' + (f'<p class="gsc-flow-note">{html.escape(note)}</p>' if note else ""), unsafe_allow_html=True)


# Streamlit 은 ⋮ 메뉴의 테마(System, Light, Dark)를 '처음 연 화면 주소'별로 따로 저장한다.
# Home 에서 Dark 를 고르고 다른 화면에서 새로고침하면 그 주소엔 값이 없어 System 으로 돌아가므로,
# 바뀐 값을 모든 화면 주소에 같이 적어 둔다.
THEME_SYNC_JS = """<script>
(function () {
  const ls = window.localStorage, P = "stActiveTheme-", V = "-v2", SNAP = "gsc-theme-snap", VAL = "gsc-theme-val";
  function themeKeys() {
    const o = {};
    for (let i = 0; i < ls.length; i++) { const k = ls.key(i); if (k && k.startsWith(P) && k.endsWith(V)) o[k] = ls.getItem(k); }
    return o;
  }
  function paths() {                          // 메뉴에 보이는 화면 + 지금 화면
    const s = new Set(["/", location.pathname]);
    document.querySelectorAll('[data-testid="stSidebarNav"] a[href]').forEach(a => { try { s.add(new URL(a.href).pathname); } catch (e) {} });
    return [...s];
  }
  function sync() {
    const cur = themeKeys(); const raw = ls.getItem(SNAP);
    let val = null;
    if (raw === null) {                       // 처음: 값이 하나뿐이면 그 값, 아니면 Home 주소 값
      const vals = [...new Set(Object.values(cur))];
      val = vals.length === 1 ? vals[0] : (cur[P + "/" + V] ?? null);
    } else {
      let snap = {}; try { snap = JSON.parse(raw); } catch (e) {}
      for (const k in cur) if (cur[k] !== snap[k]) val = cur[k];
    }
    if (val !== null) ls.setItem(VAL, val);
    const want = ls.getItem(VAL);             // 마지막으로 고른 값. '더 보기'로 숨은 화면도 열면 1초 안에 채운다
    if (want !== null) for (const p of paths()) if (ls.getItem(P + p + V) !== want) ls.setItem(P + p + V, want);
    ls.setItem(SNAP, JSON.stringify(themeKeys()));
  }
  if (window.__gscThemeSync) clearInterval(window.__gscThemeSync);
  window.__gscThemeSync = setInterval(sync, 1000); sync();
})();
</script>"""


def apply_style(tone: str):
    """공통 스타일 + 고른 화면 톤. 화면마다 맨 먼저 부른다."""
    st.markdown(build_css(NEUTRAL), unsafe_allow_html=True)
    if tone in TONE_COLORS:
        st.markdown(tone_css(TONE_COLORS[tone]) + grid_css(tone), unsafe_allow_html=True)
    with st.sidebar:
        st.html(THEME_SYNC_JS, unsafe_allow_javascript=True)


def footer():
    """사이드바 왼쪽 아래 버전. 메뉴를 스크롤해도 겹치지 않고, 접으면 같이 숨는다."""
    st.markdown(f"""<style>
section[data-testid="stSidebar"]::after {{ content: "GSC Toolkit | Web UI {VERSION}"; position: absolute; left: 0; right: 0; bottom: 0;
  padding: .3rem 1rem .4rem; font-size: 9px; line-height: 1; color: color-mix(in srgb, currentColor 50%, transparent); background: inherit;
  pointer-events: none; z-index: 5; }}
</style>""", unsafe_allow_html=True)
