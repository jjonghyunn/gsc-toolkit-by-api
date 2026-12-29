# gsc_translate.py
# 2026-12-29  Jonghyun Park w/ Claude
# v1.1 (2026-12-29): 제품명을 새로 추가하면 그 이름이 틀리게 번역된 예전 캐시를 버리고 다시 번역
"""gsc_extract.py 결과의 Query 를 영어로 번역해 Query Trans 를 채운다.

순서: 제품명, SKU 를 떼어냄 -> 남은 말로 언어 감지 -> 영어거나 제품명뿐이면 번역 안 함 -> 나머지만 번역 -> 제품명이 남아 있는지 검사

  python gsc_translate.py                      # output 의 최신 union
  python gsc_translate.py --top 3000           # site 별 클릭 상위 3000개 검색어까지 (기본 1000)
  python gsc_translate.py --input 파일.csv --dry-run   # 감지 결과만 확인 (외부로 보내지 않음)
"""
import argparse
import csv
import json
import random
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from lingua import Language, LanguageDetectorBuilder

# ════ 사용자가 바꿔야 하는 부분 ════
# ─── 입력 / 출력 ───
HERE = Path(__file__).resolve().parent
OUTPUT_DIR = HERE / "output"
TERMS_CSV = HERE / "protected_terms.csv"      # 번역하지 않을 제품명, 시리즈명 (한 줄 추가하면 바로 반영)
CACHE_CSV = HERE / "translate_cache.csv"      # 한 번 번역한 검색어는 다시 보내지 않음

# ─── 숫자나 등급이 붙는 시리즈명 (소문자 정규식, 앞뒤 단어 경계는 자동) ───
SERIES_PATTERN = r"[ab]\d{1,2} ?(?:pro|max|mini)"

# ─── site 별로 나올 수 있는 언어 (영어는 항상 포함) ───
SITE_LANGS = {
    "ae_ar": ["ar"], "be": ["nl", "fr"], "be_fr": ["fr", "nl"], "br": ["pt"], "ca": ["fr"], "ca_fr": ["fr"],
    "de": ["de"], "es": ["es"], "fr": ["fr"], "it": ["it"], "mx": ["es"], "nl": ["nl"], "no": ["no"], "pt": ["pt"],
    "se": ["sv"], "tr": ["tr"], "us": ["es"], "global": ["es", "fr", "de", "it", "pt", "tr", "nl", "pl"],
}
ENGLISH_MIN = 0.90          # 영어일 확률이 이 값 이상일 때만 번역 생략 (애매하면 번역)
ENGLISH_MIN_EN_SITE = 0.35  # 영어권 site (ca, us) 는 반대로 웬만하면 영어로 봄
ENGLISH_SITES = {"ca", "us"}

# ─── 번역 호출 ───
DEFAULT_TOP = 1000          # site 별 클릭 상위 N개 검색어만 번역 (0 = 전부, 무료 번역은 막힐 수 있음)
MAX_REQ_PER_SEC = 1         # 초당 2회로 약 110회 호출했을 때 막힌 적 있음 (2026-12-29)
WORKERS = 3
BATCH_LINES, BATCH_CHARS = 100, 3500
RETRY_MAX = 5
TIMEOUT = 20

# ════ 내부 사용 ════
GTX_URL = "https://translate.googleapis.com/translate_a/single"
LINGUA = {"ar": Language.ARABIC, "nl": Language.DUTCH, "fr": Language.FRENCH, "pt": Language.PORTUGUESE, "de": Language.GERMAN,
          "es": Language.SPANISH, "it": Language.ITALIAN, "no": Language.BOKMAL, "sv": Language.SWEDISH, "tr": Language.TURKISH, "pl": Language.POLISH}
SCRIPTS = [("ko", r"[\uac00-\ud7a3\u3131-\u318e]"), ("ja", r"[\u3040-\u30ff]"), ("zh-CN", r"[\u4e00-\u9fff]"), ("ar", r"[\u0600-\u06ff]"),
           ("ru", r"[\u0400-\u04ff]"), ("th", r"[\u0e00-\u0e7f]"), ("iw", r"[\u0590-\u05ff]"), ("el", r"[\u0370-\u03ff]"), ("hi", r"[\u0900-\u097f]"),
           ("vi", r"[đơưạảấầẩẫậắằẳẵặẹẻẽếềểễệỉịọỏốồổỗộớờởỡợụủứừửữựỳỵỷỹ]")]
CJK = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7a3]")
# SKU, 모델명: 글자로 시작하고 숫자가 섞인 토큰 (ab12, ab-c345d) 또는 12ab34c 형태
SKU = r"(?<![\w])(?:[a-z]+[-/]?\d[a-z0-9]*(?:[-/][a-z0-9]+)*|[a-z]{2,}-[a-z]*\d[a-z0-9-]*|\d{2,}[a-z]+\d[a-z0-9]*)(?![\w])"
NEUTRAL = set("tv pc app ai usb wifi hdmi led lcd pdf vs sm pro plus max mini lite fe 5g 4g 4k 8k gb tb hz inch com www http https".split())


class Blocked(Exception):
    pass


def squash(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.lower())


def load_terms() -> tuple[re.Pattern, dict[str, str]]:
    with TERMS_CSV.open(encoding="utf-8-sig", newline="") as f:
        names = {r["term"].strip().lower(): (r["english"].strip() or r["term"].strip()).lower() for r in csv.DictReader(f) if r["term"].strip()}
    ordered = sorted(names, key=len, reverse=True)
    words = "|".join(re.escape(t) for t in ordered if not CJK.search(t))
    cjk = "|".join(re.escape(t) for t in ordered if CJK.search(t))
    # 검색어를 소문자로 바꿔 비교하므로 re.I 는 쓰지 않는다 (수십 배 느려짐)
    return re.compile("|".join(x for x in (rf"(?<!\w)(?:{SERIES_PATTERN})(?!\w)" if SERIES_PATTERN else "", rf"(?<!\w)(?:{words})(?!\w)" if words else "", cjk, SKU) if x)), names


def protect(query: str, pattern: re.Pattern, names: dict[str, str]) -> tuple[str, list[str], str]:
    """(제품명을 영문명으로 바꾼 검색어, 제품명 목록, 제품명을 뺀 나머지)"""
    query = query.lower()
    found: list[str] = []
    texts, rests, pos, pad = [], [], 0, " " if CJK.search(query) else ""
    for m in pattern.finditer(query):
        name = names.get(m[0], m[0])
        found.append(name)
        texts += [query[pos:m.start()], pad, name, pad]
        rests += [query[pos:m.start()], " "]
        pos = m.end()
    text = " ".join("".join([*texts, query[pos:]]).split())
    rest = " ".join(w for w in re.findall(r"[^\W\d_]+(?:['’][^\W\d_]+)*", "".join([*rests, query[pos:]])) if w not in NEUTRAL and len(w) > 1 or CJK.search(w))
    return text, found, rest


class Detector:
    def __init__(self) -> None:
        self.built: dict[str, object] = {}

    def __call__(self, site: str, rest: str) -> str:
        """언어 코드. en = 번역 불필요, product = 제품명과 숫자뿐"""
        if not rest:
            return "product"
        for lang, rx in SCRIPTS:
            if re.search(rx, rest):
                return lang
        site = site.lower().removesuffix("_business")
        langs = [x for x in SITE_LANGS.get(site, []) if x != "ar"]
        if not langs:
            return "en"
        if site not in self.built:
            self.built[site] = LanguageDetectorBuilder.from_languages(Language.ENGLISH, *(LINGUA[x] for x in langs)).build()
        conf = {c.language: c.value for c in self.built[site].compute_language_confidence_values(rest)}
        if conf.get(Language.ENGLISH, 0) >= (ENGLISH_MIN_EN_SITE if site in ENGLISH_SITES else ENGLISH_MIN):
            return "en"
        return max(langs, key=lambda x: conf.get(LINGUA[x], 0))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):  # 캡차 페이지로 넘어가지 않고 오류로 받는다
        return None


_opener = urllib.request.build_opener(_NoRedirect())
_rate_lock, _last = threading.Lock(), [0.0]


def call_google(lang: str, lines: list[str]) -> list[str]:
    body = urllib.parse.urlencode({"client": "gtx", "sl": lang, "tl": "en", "dt": "t", "q": "\n".join(lines)}).encode()
    for attempt in range(RETRY_MAX):
        with _rate_lock:
            time.sleep(max(0.0, _last[0] + 1 / MAX_REQ_PER_SEC - time.time()))
            _last[0] = time.time()
        try:
            req = urllib.request.Request(GTX_URL, data=body, headers={"User-Agent": "Mozilla/5.0"})
            with _opener.open(req, timeout=TIMEOUT) as r:
                data = json.loads(r.read().decode("utf-8"))
            return "".join(s[0] for s in (data[0] or []) if s and s[0]).split("\n")
        except urllib.error.HTTPError as e:
            blocked = e.code in (302, 303, 429)
            if attempt == RETRY_MAX - 1:
                raise Blocked(f"HTTP {e.code}") from None if blocked else e
            time.sleep(min(3 * 2 ** attempt, 60) + random.random() if blocked else 1 + attempt)
        except (OSError, ValueError):
            if attempt == RETRY_MAX - 1:
                raise
            time.sleep(1 + attempt)
    raise AssertionError


def translate_lines(lang: str, lines: list[str]) -> list[str]:
    out = call_google(lang, lines)
    if len(out) != len(lines):          # 줄 수가 어긋나면 짝이 밀리므로 반으로 나눠 다시
        if len(lines) == 1:
            return [" ".join(out)]
        mid = len(lines) // 2
        return translate_lines(lang, lines[:mid]) + translate_lines(lang, lines[mid:])
    return [" ".join(x.lower().split()) for x in out]


def kept(names: list[str], text: str) -> bool:
    flat = squash(text)
    return all(squash(n) in flat for n in names)


def translate_batch(lang: str, items: list[tuple[str, list[str]]]) -> list[tuple[str, str]]:
    """[(번역 결과, translated / check)]. 제품명이 바뀌었으면 기호로 가려서 한 번 더 번역한다."""
    out = translate_lines(lang, [t for t, _ in items])
    result = [(o, "translated" if kept(n, o) else "check") for o, (_, n) in zip(out, items)]
    redo = [i for i, r in enumerate(result) if r[1] == "check"]
    if redo:
        masked = []
        for i in redo:
            text, names = items[i]
            for k, n in enumerate(sorted(set(names), key=len, reverse=True)):
                text = re.sub(rf"(?<!\w){re.escape(n)}(?!\w)", f"XQ{k}X", text)
            masked.append(text)
        for i, o in zip(redo, translate_lines(lang, masked)):
            for k, n in enumerate(sorted(set(items[i][1]), key=len, reverse=True)):
                o = re.sub(rf"xq\s?{k}\s?x", n, o)
            if kept(items[i][1], o) and not re.search(r"xq\s?\d", o):
                result[i] = (o, "translated")
    return result


def batches(items: list[tuple[str, list[str]]]):
    cur, size = [], 0
    for it in items:
        if cur and (len(cur) >= BATCH_LINES or size + len(it[0]) > BATCH_CHARS):
            yield cur
            cur, size = [], 0
        cur.append(it)
        size += len(it[0]) + 1
    if cur:
        yield cur


def main() -> int:
    parser = argparse.ArgumentParser(description="GSC 검색어 영어 번역")
    parser.add_argument("--input", type=Path, help="기본: output 의 최신 _union_gsc_*.csv")
    parser.add_argument("--top", type=int, default=DEFAULT_TOP, help="site 별 클릭 상위 N개 검색어만 (0 = 전부)")
    parser.add_argument("--dry-run", action="store_true", help="언어 감지 결과만 출력")
    args = parser.parse_args()
    src = args.input or max((p for p in OUTPUT_DIR.glob("_union_gsc_*.csv") if not p.stem.endswith("_translated")), key=lambda p: p.name, default=None)
    if not src or not src.exists():
        raise SystemExit("[오류] 번역할 파일이 없습니다. gsc_extract.py 를 먼저 실행하세요")
    print(f"입력: {src}")
    with src.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        header, rows = list(reader.fieldnames or []), list(reader)

    clicks: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        clicks[r["Site"]][r["Query"]] += float(r["Clicks"] or 0)
    pattern, names = load_terms()
    detect = Detector()
    plan: dict[tuple[str, str], tuple[str, str, list[str]]] = {}
    for site, counter in clicks.items():
        for q, _ in counter.most_common(args.top or None):
            if q:
                text, found, rest = protect(q, pattern, names)
                plan[site, q] = (detect(site, rest), text, found)

    cache: dict[tuple[str, str], tuple[str, str]] = {}
    if CACHE_CSV.exists():
        with CACHE_CSV.open(encoding="utf-8-sig", newline="") as f:
            cache = {(r["lang"], r["text"]): (r["english"], r["method"]) for r in csv.DictReader(f)}
    todo: dict[str, dict[str, list[str]]] = defaultdict(dict)
    for lang, text, found in plan.values():
        if lang in ("en", "product"):
            continue
        old = cache.get((lang, text))
        if not old or (old[1] == "translated" and not kept(found, old[0])):   # 제품명을 새로 추가했으면 예전 번역을 버림
            cache.pop((lang, text), None)
            todo[lang][text] = found
    langs = Counter(p[0] for p in plan.values())
    n_todo = sum(map(len, todo.values()))
    print(f"검색어 {len(plan):,}개: 영어 {langs['en']:,}, 제품명뿐 {langs['product']:,}, 번역 대상 {len(plan) - langs['en'] - langs['product']:,} (새로 번역 {n_todo:,})")
    print("언어: " + ", ".join(f"{k} {v:,}" for k, v in langs.most_common()))
    if args.dry_run:
        rnd = random.Random(0)
        for lang in langs:
            for (site, q), p in rnd.sample([x for x in plan.items() if x[1][0] == lang], min(6, langs[lang])):
                print(f"  {lang:8} {site:7} {q}  =>  {p[1]}")
        return 0

    jobs = [(lang, b) for lang, items in todo.items() for b in batches(list(items.items()))]
    error, done, t0 = "", 0, time.time()
    new_file = not CACHE_CSV.exists()
    with CACHE_CSV.open("a", encoding="utf-8-sig" if new_file else "utf-8", newline="") as f, ThreadPoolExecutor(WORKERS) as pool:
        w = csv.writer(f)
        if new_file:
            w.writerow(["lang", "text", "english", "method"])
        futures = {pool.submit(translate_batch, *j): j for j in jobs}
        for fut in as_completed(futures):
            if fut.cancelled():
                continue
            lang, items = futures[fut]
            try:
                for (text, _), res in zip(items, fut.result()):
                    if res[0]:
                        cache[lang, text] = res
                        w.writerow([lang, text, *res])
                f.flush()
            except Blocked as e:
                error = f"구글이 호출을 막았습니다 ({e}). 시간을 두고 다시 실행하면 이어서 번역합니다"
                for x in futures:
                    x.cancel()
            except Exception as e:
                error = f"일부 묶음 실패: {type(e).__name__}: {e}. 다시 실행하면 실패한 것만 번역합니다"
            done += 1
            if done % 50 == 0:
                print(f"  {done}/{len(jobs)} 묶음, {time.time() - t0:.0f}초", flush=True)

    out_header = header + [c for c in ("lang", "translate_method") if c not in header]
    methods: Counter = Counter()
    final: dict[tuple[str, str], tuple[str, str, str]] = {}
    for key, (lang, text, _) in plan.items():
        if lang in ("en", "product"):
            final[key] = (text, lang, "english" if lang == "en" else "product_only")
        else:
            eng, method = cache.get((lang, text), ("", "failed"))
            final[key] = (eng, lang, method)
        methods[final[key][2]] += 1
    dst = src.with_name(src.stem + "_translated.csv")
    with dst.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, out_header)
        w.writeheader()
        for r in rows:
            r["Query Trans"], r["lang"], r["translate_method"] = final.get((r["Site"], r["Query"]), ("", "", "skipped"))
            w.writerow(r)
    print(f"저장: {dst}\n결과: " + ", ".join(f"{k} {v:,}" for k, v in methods.most_common()) + f", {time.time() - t0:.0f}초")
    if error:
        print(f"[주의] {error}")
    return 1 if error else 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
