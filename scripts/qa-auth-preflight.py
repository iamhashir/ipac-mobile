#!/usr/bin/env python3
"""Verify the exact CI credentials against the mobile app's real auth backend.

No APK/build needed. No credentials, auth response bodies, URLs containing user
data, bearer tokens, account IDs or exceptions are printed.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

def fail(message):
    print("::error::" + message)
    raise SystemExit(1)

def http(method, route, key, token=None, body=None):
    headers = {"apikey": key, "Accept": "application/json"}
    if token or key.startswith("eyJ"):
        headers["Authorization"] = "Bearer " + (token or key)
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(
        BASE + route, headers=headers, method=method,
        data=json.dumps(body).encode("utf-8") if body is not None else None,
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            data = response.read()
            return response.status, json.loads(data) if data else None
    except urllib.error.HTTPError as e:
        # Extract only an explicit allowlisted error classification.
        try:
            payload = json.loads(e.read(8192))
            code = payload.get("error_code") or payload.get("code")
        except Exception:
            code = None
        return e.code, code if code in {
            "invalid_credentials", "email_not_confirmed", "user_banned",
            "over_request_rate_limit",
        } else None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        fail("Auth preflight could not reach or decode the IPAC backend.")

def main():
    global BASE
    username = re.sub(r"\s", "", os.environ.pop("IPAC_QA_USERNAME", "").lower())
    password = os.environ.pop("IPAC_QA_PASSWORD", "")
    if not username or not password:
        fail("IPAC_QA_USERNAME or IPAC_QA_PASSWORD is empty.")
    try:
        extra = json.loads(Path("app.json").read_text())["expo"]["extra"]
        BASE = extra["supabaseUrl"].rstrip("/")
        key = extra["supabasePublishableKey"]
    except (OSError, ValueError, KeyError, TypeError):
        fail("The mobile Supabase configuration could not be read.")
    if not re.fullmatch(r"https://[a-z0-9]+\.supabase\.co", BASE) or not key:
        fail("The mobile Supabase configuration is invalid.")
    # Mirror the real LoginScreen / auth.signInWithUsername normalization.
    email = username
    if "@" not in username:
        status, result = http(
            "POST", "/rest/v1/rpc/get_user_email_by_username", key,
            body={"lookup_username": username},
        )
        if status != 200 or not isinstance(result, str) or "@" not in result:
            fail("Auth preflight: QA username did not resolve to an account.")
        email = result
        print("PASS: QA username resolved.")
    status, result = http(
        "POST", "/auth/v1/token?grant_type=password", key,
        body={"email": email, "password": password},
    )
    if status != 200 or not isinstance(result, dict):
        if result == "invalid_credentials":
            fail("Auth preflight: Supabase rejected the stored CI credentials (invalid_credentials). Check the QA account password and encrypted GitHub secrets before rebuilding.")
        if result in ("email_not_confirmed", "user_banned", "over_request_rate_limit"):
            fail("Auth preflight: Supabase blocked login (" + result + ").")
        fail("Auth preflight: password authentication returned HTTP " + str(status) + ".")
    token = result.get("access_token")
    user_id = result.get("user", {}).get("id")
    if not isinstance(token, str) or not isinstance(user_id, str):
        fail("Auth preflight: missing authenticated session.")
    try:
        print("PASS: Supabase accepted the CI credentials.")
        route = "/rest/v1/profiles?" + urllib.parse.urlencode({
            "select": "roles(name)", "id": "eq." + user_id,
        })
        status, result = http("GET", route, key, token)
        if status != 200 or not isinstance(result, list) or len(result) != 1:
            fail("Auth preflight: authenticated profile is not readable.")
        role = result[0].get("roles")
        if not isinstance(role, dict) or role.get("name") != "packer":
            fail("Auth preflight: the account does not have the Packer role.")
        print("PASS: authenticated profile has the Packer role.")
    finally:
        # Revoke only this diagnostic session, not any other device's session.
        status, _ = http("POST", "/auth/v1/logout?scope=local", key, token)
        if status not in (200, 204):
            fail("Auth preflight: could not close the diagnostic session.")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        fail("Auth preflight: unexpected error (details intentionally suppressed).")
