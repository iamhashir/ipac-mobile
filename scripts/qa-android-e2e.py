#!/usr/bin/env python3
"""Device-driven Packer catalog QA. Never print credentials or customer UI dumps."""
import os
import re
import shlex
import subprocess
import time
import xml.etree.ElementTree as ET

PACKAGE = "com.ipacoperationsapp.app.qa"
DUMP = "/sdcard/ipac-qa.xml"
USERNAME = re.sub(r"\s", "", os.environ.pop("IPAC_QA_USERNAME", "").lower())
PASSWORD = os.environ.pop("IPAC_QA_PASSWORD", "")
stage = "configuration"

def shell(cmd, timeout=15):
    # Do not include the executed command in error messages: it may contain a secret.
    try:
        p = subprocess.run(["adb", "shell", cmd], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=timeout)
        return p.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False

def nodes():
    try:
        if not shell("uiautomator dump --compressed " + DUMP, 15):
            return []
        p = subprocess.run(["adb", "exec-out", "cat", DUMP], capture_output=True, timeout=10)
        return list(ET.fromstring(p.stdout).iter("node"))
    except (OSError, subprocess.TimeoutExpired, ET.ParseError):
        return []

def label(node):
    return " ".join(s for s in (node.get("text", ""), node.get("content-desc", "")) if s).strip()

def find(ns, value, exact=True):
    for n in ns:
        t = label(n)
        if (exact and any(v == value for v in (t, n.get("text", ""), n.get("content-desc", "")))) or (not exact and value.lower() in t.lower()):
            return n
    return None

def wait_for(predicate, seconds=90):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        ns = nodes()
        if ns and predicate(ns):
            return ns
        time.sleep(2)
    raise RuntimeError("UI state not reached")

def tap(node):
    if node is None:
        raise RuntimeError("UI control not found")
    b = re.findall(r"\d+", node.get("bounds", ""))
    if len(b) != 4:
        raise RuntimeError("Invalid control bounds")
    x1, y1, x2, y2 = map(int, b)
    if x2 <= x1 or y2 <= y1 or not shell(f"input tap {(x1+x2)//2} {(y1+y2)//2}"):
        raise RuntimeError("Tap failed")

def edit_fields(ns):
    return [n for n in ns if n.get("class") == "android.widget.EditText"]

def type_text(text):
    if not shell("input text " + shlex.quote(text.replace(" ", "%s")), timeout=20):
        raise RuntimeError("Text input failed")

def hide_keyboard():
    try:
        p = subprocess.run(["adb", "exec-out", "dumpsys", "input_method"], capture_output=True, timeout=8)
        state = p.stdout.decode("utf-8", errors="ignore")
        if re.search(r"(?:mInputShown|mIsInputViewShown|mShowRequested)=true\b", state):
            shell("input keyevent 4")
    except (OSError, subprocess.TimeoutExpired):
        pass

def marker(ns, prefix):
    for n in ns:
        for value in (n.get("text", ""), n.get("content-desc", "")):
            if value.startswith(prefix):
                return value[len(prefix):]
    raise RuntimeError("QA marker not found")

def search_catalog(query, previous, fixture):
    before = wait_for(lambda ns: edit_fields(ns) and find(ns, "Item Catalog") is not None)
    tap(edit_fields(before)[0])
    if previous:
        # Move the cursor to the end, then clear the previous search.
        shell("input keyevent 123")
        shell("input keyevent " + " ".join(["67"] * (len(previous) + 2)))
    type_text(query)
    hide_keyboard()  # never close the modal if the hardware keyboard is already hidden
    def has_result(ns):
        texts = " ".join(label(n) for n in ns)
        pattern = r"Item\s*#:\s*" + re.escape(fixture["item"]) + r"(?![A-Za-z0-9])"
        return (
            "Loading catalog..." not in texts
            and "Showing 1 catalog items" in texts
            and re.search(pattern, texts, re.IGNORECASE) is not None
            and "Storage:" in texts and "Packed:" in texts
            and re.search(r"Rem:\s*" + re.escape(fixture["remaining"]) + r"\s*/", texts) is not None
        )
    wait_for(has_result, 90)

try:
    if not USERNAME or not PASSWORD:
        raise RuntimeError("Missing QA repository secrets")
    stage = "Packer login form"
    ns = wait_for(lambda n: len(edit_fields(n)) >= 2 and find(n, "Sign In") is not None)
    stage = "Packer username input"
    tap(edit_fields(ns)[0])
    type_text(USERNAME)
    ns = wait_for(lambda n: len(edit_fields(n)) >= 2)
    if edit_fields(ns)[0].get("text", "") != USERNAME:
        raise RuntimeError("Username input mismatch")
    stage = "Packer password input"
    tap(edit_fields(ns)[1])
    type_text(PASSWORD)
    # Do not capture or upload screenshots/XML/logcat containing inputs.
    hide_keyboard()
    ns = wait_for(lambda n: find(n, "Sign In") is not None and len(edit_fields(n)) >= 2)
    typed_password = edit_fields(ns)[1].get("text", "")
    # Android normally exposes password text as bullets rather than plaintext.
    # Inspect only in memory; never print or upload the actual UI dump.
    if typed_password and typed_password != PASSWORD and not (
        len(typed_password) == len(PASSWORD) and (
            all(c in "•●*" for c in typed_password) or
            (typed_password[-1] == PASSWORD[-1] and all(c in "•●*" for c in typed_password[:-1]))
        )
    ):
        raise RuntimeError("Password input mismatch")
    stage = "Packer sign-in request and dashboard navigation"
    tap(find(ns, "Sign In"))
    known_errors = ("Invalid login credentials", "Invalid username or password",
                    "Please enter both username and password", "Authentication failed",
                    "An unexpected error occurred")
    ns = wait_for(lambda n: find(n, "Files to be processed") is not None or
                  any(find(n, e, exact=False) is not None for e in known_errors), 120)
    if find(ns, "Files to be processed") is None:
        stage = "Packer sign-in rejected by application"
        raise RuntimeError("Login rejected")
    print("PASS: authenticated packer dashboard opened.")

    stage = "warehouse QA catalog and QR decode"
    if not shell("am start -W -a android.intent.action.VIEW -d " +
                 shlex.quote("ipac-operations-app-qa://qa-catalog") + " -p " + PACKAGE, 30):
        raise RuntimeError("QA route could not be opened")
    ns = wait_for(lambda n: find(n, "QA_RESULT=PASS") is not None
                  or find(n, "QA_FAIL=", exact=False) is not None, 150)
    if find(ns, "QA_RESULT=PASS") is None:
        raise RuntimeError("Warehouse checks failed")
    fixture = {
        "item": marker(ns, "QA_ITEM="),
        "bin": marker(ns, "QA_BIN="),
        "description": marker(ns, "QA_DESCRIPTION="),
        "remaining": marker(ns, "QA_REMAINING="),
    }
    print("PASS: order source allocations, QR payload parser, item/bin lookup and description API.")

    for mode in ("Standard", "Regular"):
        stage = mode + " catalog UI"
        ns = wait_for(lambda n: find(n, "QA Open " + mode + " Catalog") is not None)
        tap(find(ns, "QA Open " + mode + " Catalog"))
        prev = ""
        for kind in ("item", "description", "bin"):
            stage = mode + " catalog " + kind + " search"
            search_catalog(fixture[kind], prev, fixture)
            prev = fixture[kind]
            print("PASS: " + mode + " catalog " + kind + " search and quantity/storage rendering.")
        shell("input keyevent 4")
        wait_for(lambda n: find(n, "QA_RESULT=PASS") is not None, 45)

    print("PASS: signed-in read-only warehouse mobile QA completed.")
except Exception:
    print("::error::QA failed during " + stage + ". Sensitive UI state and credentials were not logged.")
    raise SystemExit(1)
finally:
    # Clear only the isolated QA application's local session, never the production app.
    shell("rm -f " + DUMP + " /sdcard/ipac-qa-login.xml")
    shell("pm clear " + PACKAGE)
