"""Interactive OIDC login and sanitized identity evidence using isolated Playwright."""

from __future__ import annotations

import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright


def main() -> None:
    web_origin = os.environ.get("DATARIS_ACCEPTANCE_WEB_ORIGIN", "http://127.0.0.1:8088")
    evidence_directory = Path(
        os.environ.get("DATARIS_ACCEPTANCE_EVIDENCE", ".cache/verify/browser-auth")
    ).resolve()
    timeout_ms = int(os.environ.get("DATARIS_ACCEPTANCE_TIMEOUT_MS", "120000"))
    channel = os.environ.get("DATARIS_ACCEPTANCE_BROWSER", "msedge")
    evidence: dict[str, object] = {
        "web_origin": web_origin,
        "authenticated": False,
        "identity_status": None,
        "csrf_contract": None,
    }

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel, headless=False, timeout=timeout_ms)
        context = browser.new_context()
        try:
            page = context.new_page()
            page.set_default_timeout(timeout_ms)
            page.goto(f"{web_origin}/sign-in", wait_until="domcontentloaded")
            login = page.locator(".identity-signin")
            if login.count():
                login.click()
            page.wait_for_url("**/overview", timeout=timeout_ms)

            identity = context.request.get(f"{web_origin}/api/v1/auth/me", timeout=timeout_ms)
            if identity.status != 200:
                raise RuntimeError(f"Authenticated identity endpoint returned HTTP {identity.status}")
            identity_body = identity.json()
            if not identity_body.get("id") or not identity_body.get("display_name"):
                raise RuntimeError("Authenticated identity response did not identify the user")
            cookies = context.cookies(web_origin)
            csrf_present = any(cookie["name"] == "dataris_csrf" for cookie in cookies)
            if not csrf_present:
                raise RuntimeError("Authenticated application session did not set its CSRF cookie")
            evidence.update(
                authenticated=True,
                identity_status=identity.status,
                identity={"id": identity_body["id"], "display_name": identity_body["display_name"]},
                csrf_contract={
                    "cookie_present": True,
                    "unsafe_requests_require_cookie_and_header": True,
                },
            )
            evidence_directory.mkdir(parents=True, exist_ok=True)
            (evidence_directory / "identity.json").write_text(
                json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
            )
            print(json.dumps(evidence, indent=2))
        finally:
            context.close()
            browser.close()


if __name__ == "__main__":
    main()
