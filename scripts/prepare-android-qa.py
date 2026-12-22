#!/usr/bin/env python3
"""Prepare only the disposable CI checkout for an isolated Android QA APK.

The production Android namespace, release workflow and source app config are
unchanged in git. Refuse to proceed if the expected inputs have drifted.
"""
import json
import shutil
from pathlib import Path

PROD_PACKAGE = "com.ipacoperationsapp.app"
QA_PACKAGE = PROD_PACKAGE + ".qa"
PROD_SCHEME = "ipac-operations-app"
QA_SCHEME = PROD_SCHEME + "-qa"

def replace_once(path, before, after):
    path = Path(path)
    content = path.read_text(encoding="utf-8")
    if content.count(before) != 1:
        raise RuntimeError("Unexpected Android QA input: " + str(path))
    path.write_text(content.replace(before, after, 1), encoding="utf-8")

def main():
    gradle = "android/app/build.gradle"
    # Keep the Kotlin namespace/MainActivity class unchanged.
    replace_once(gradle, "applicationId '" + PROD_PACKAGE + "'", "applicationId '" + QA_PACKAGE + "'")

    manifest = "android/app/src/main/AndroidManifest.xml"
    replace_once(manifest, 'android:scheme="' + PROD_SCHEME + '"', 'android:scheme="' + QA_SCHEME + '"')
    replace_once(manifest, 'android:scheme="exp+' + PROD_SCHEME + '"', 'android:scheme="exp+' + QA_SCHEME + '"')
    replace_once(manifest, 'android:allowBackup="true"', 'android:allowBackup="false"')
    replace_once("android/app/src/main/res/values/strings.xml",
                 '<string name="app_name">IPAC</string>', '<string name="app_name">IPAC QA</string>')

    config_path = Path("app.json")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    expo = config["expo"]
    if expo["android"]["package"] != PROD_PACKAGE or expo["scheme"] != PROD_SCHEME:
        raise RuntimeError("Unexpected Expo Android QA configuration")
    expo["android"]["package"] = QA_PACKAGE
    expo["name"] = "IPAC QA"
    expo["scheme"] = QA_SCHEME
    config_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")

    route = Path("app/(packer)/qa-catalog.tsx")
    if route.exists():
        raise RuntimeError("QA route already exists in the checkout")
    shutil.copyfile("scripts/qa/warehouse-catalog-screen.tsx.template", route)
    print("PASS: isolated Android QA configuration prepared; production app ID untouched in git.")

if __name__ == "__main__":
    main()
