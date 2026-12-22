#!/usr/bin/env bash
set -euo pipefail
apk="${1:?Path to the QA APK is required}"
package="com.ipacoperationsapp.app.qa"

adb wait-for-device
adb install -r "$apk"
adb shell pm path "$package" | grep -q '^package:'
adb shell am start -W -n "$package/com.ipacoperationsapp.app.MainActivity"

# Fresh installation only. No credentials, packer sessions or production
# writes are used in this smoke test. Wait for the real login form to render.
for attempt in $(seq 1 18); do
  if adb shell pidof "$package" >/dev/null 2>&1 &&
     timeout 12 adb shell uiautomator dump /sdcard/ipac-qa-login.xml >/dev/null 2>&1; then
    if adb exec-out cat /sdcard/ipac-qa-login.xml | python3 -c '
import sys, xml.etree.ElementTree as ET
try:
    nodes = ET.parse(sys.stdin).getroot().iter("node")
    values = " ".join((n.get("text", "") + " " + n.get("content-desc", "")) for n in nodes).lower()
    sys.exit(0 if "username" in values and "password" in values and "sign in" in values else 1)
except ET.ParseError:
    sys.exit(1)
'; then
      echo "PASS: APK installed, app running, username/password/sign-in controls rendered."
      exit 0
    fi
  fi
  sleep 5
done
echo "::error::IPAC login form did not appear on the emulator."
exit 1
