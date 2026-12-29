# gsc_login.py
# 2026-12-29  Jonghyun Park w/ Claude
# v1.1 (2026-12-29): 인증 파일 경로를 환경변수(GSC_CLIENT_JSON, GSC_TOKEN_JSON)로도 지정
"""구글 로그인을 한 번 해서 GSC 조회 전용 토큰 json 을 만든다. 토큰이 만료됐을 때만 다시 실행한다.

  python gsc_login.py            # 토큰이 이미 있으면 멈춤
  python gsc_login.py --force    # 새로 로그인해서 교체
"""
import argparse
import json
import os
import sys
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

# ════ 사용자가 바꿔야 하는 부분 ════
# OAuth 클라이언트 json (데스크톱 앱) / 저장할 토큰 json - 각자 환경에 맞게 변경
CLIENT_JSON_PATH = os.environ.get("GSC_CLIENT_JSON", r"C:\path\to\your\client_secret.json")
TOKEN_JSON_PATH = os.environ.get("GSC_TOKEN_JSON", r"C:\path\to\your\gsc_token.json")
LOGIN_TIMEOUT = 540

# ════ 내부 사용 ════
SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]


def main() -> None:
    parser = argparse.ArgumentParser(description="GSC 조회 전용 로그인")
    parser.add_argument("--force", action="store_true", help="기존 토큰을 새 로그인으로 교체")
    args = parser.parse_args()
    token_path = Path(TOKEN_JSON_PATH)
    if not Path(CLIENT_JSON_PATH).is_file():
        raise SystemExit(f"[오류] OAuth 클라이언트 json 이 없습니다: {CLIENT_JSON_PATH}")
    if token_path.exists() and not args.force:
        raise SystemExit(f"토큰이 이미 있습니다: {token_path}\n다시 로그인하려면 --force")
    flow = InstalledAppFlow.from_client_secrets_file(CLIENT_JSON_PATH, SCOPES)
    creds = flow.run_local_server(port=0, timeout_seconds=LOGIN_TIMEOUT, access_type="offline", prompt="consent")
    if not creds.refresh_token:
        raise SystemExit("[오류] refresh token 을 받지 못했습니다. 다시 실행하세요")
    token_path.parent.mkdir(parents=True, exist_ok=True)
    token_path.write_text(json.dumps({
        "type": "authorized_user", "client_id": creds.client_id,
        "client_secret": creds.client_secret, "refresh_token": creds.refresh_token,
    }, indent=2), encoding="utf-8")
    print(f"저장: {token_path}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
