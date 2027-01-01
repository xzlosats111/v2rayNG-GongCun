#!/usr/bin/env python3
"""Apply the GongCun fork patch onto a pristine upstream v2rayNG checkout.

Run this in CI (see .github/workflows/build-gongcun.yml) before building, and
re-run it after every manual upstream sync. It is idempotent: running it twice
is a no-op the second time. Every anchor is asserted, so if upstream changes
the patched code the script fails loudly instead of silently producing an APK
with the original package name.

Compatibility strategy
----------------------
Only the Android *applicationId* changes (com.v2ray.ang ->
com.v2ray.ang.gongcun). The Gradle ``namespace`` and every Kotlin package stay
com.v2ray.ang, because:

* all Kotlin ``package``/``import`` statements and R-class references are
  generated from the namespace, not the applicationId;
* the HEV JNI library binds to com.v2ray.ang.service.TProxyService via
  -DPKGNAME=com/v2ray/ang/service in compile-hevtun.sh, matching the Kotlin
  package, so native code needs no change;
* Utils.isXray() checks BuildConfig.APPLICATION_ID.startsWith("com.v2ray.ang"),
  which the new id still satisfies;
* everything that must follow the installed package already derives it from
  BuildConfig.APPLICATION_ID / ${applicationId} (AppConfig.ANG_PACKAGE,
  broadcast actions, FileProvider authority, widget actions, ...).

The remaining hardcoded spots are patched below: shortcuts.xml targetPackage,
the launcher label, the activity-result extra keys in ProfileEditorResult,
and the built-in upstream update checker (it would download the *original*
package and clash with this fork at install time).
"""

import re
import sys
from pathlib import Path

NEW_ID = "com.v2ray.ang.gongcun"
FDROID_ID = NEW_ID + ".fdroid"
APP_LABEL = "v2rayNG-GongCun"
ORIGINAL_ID = "com.v2ray.ang"

ROOT = Path(__file__).resolve().parent.parent
DRY_RUN = "--dry-run" in sys.argv

changes = []
final_texts = {}


def fail(msg: str) -> None:
    print(f"::error::apply-gongcun-patch: {msg}", file=sys.stderr)
    sys.exit(1)


def patch_file(rel: str, transform, required: bool = True) -> None:
    path = ROOT / rel
    if not path.exists():
        if required:
            fail(f"{rel} not found; upstream layout changed, review the patch anchors")
        print(f"warning: {rel} missing, skipping")
        return
    original = path.read_text(encoding="utf-8")
    new = transform(original, rel)
    if new != original:
        changes.append(rel)
        if not DRY_RUN:
            path.write_text(new, encoding="utf-8")
    print(f"{'would patch' if DRY_RUN else 'patched' if new != original else 'ok      '} {rel}")


def sub_once(pattern: str, repl: str, text: str, rel: str, what: str) -> str:
    new, n = re.subn(pattern, repl, text, count=1)
    if n != 1:
        fail(f"{rel}: anchor for {what} not found (substitutions={n}); "
             "upstream changed this code, update scripts/apply-gongcun-patch.py")
    return new


# --- 1. applicationId in build.gradle.kts -----------------------------------
def patch_gradle(text: str, rel: str) -> str:
    text = sub_once(
        r'applicationId\s*=\s*"com\.v2ray\.ang(\.gongcun)?"',
        f'applicationId = "{NEW_ID}"',
        text, rel, "applicationId")
    if f'namespace = "{ORIGINAL_ID}"' not in text:
        fail(f"{rel}: namespace line changed unexpectedly; the Kotlin package "
             "must stay com.v2ray.ang (see module docstring)")
    return text


patch_file("V2rayNG/app/build.gradle.kts", patch_gradle)

# --- 2. Static shortcut targetPackage ----------------------------------------
def patch_shortcuts(old: str, new_id: str):
    def _patch(text: str, rel: str) -> str:
        needle = f'android:targetPackage="{old}"'
        if needle not in text and f'android:targetPackage="{new_id}"' not in text:
            fail(f"{rel}: no targetPackage=\"{old}\" found; upstream changed shortcuts.xml")
        # targetClass intentionally stays com.v2ray.ang.* (Kotlin package unchanged).
        return text.replace(needle, f'android:targetPackage="{new_id}"')
    return _patch


patch_file("V2rayNG/app/src/main/res/xml/shortcuts.xml",
           patch_shortcuts(ORIGINAL_ID, NEW_ID))
patch_file("V2rayNG/app/src/fdroid/res/xml/shortcuts.xml",
           patch_shortcuts(ORIGINAL_ID + ".fdroid", FDROID_ID))

# --- 3. Launcher label --------------------------------------------------------
def patch_strings(text: str, rel: str) -> str:
    def repl(m: re.Match) -> str:
        return f"{m.group(1)}{APP_LABEL}{m.group(3)}"
    new, n = re.subn(
        r'(<string name="app_name"[^>]*>)([^<]*)(</string>)', repl, text, count=1)
    if n != 1:
        # Some locales omit app_name and fall back to values/strings.xml.
        print(f"warning: {rel}: no app_name, falls back to default locale")
        return text
    return new


for strings in sorted((ROOT / "V2rayNG/app/src/main/res").glob("values*/strings.xml")):
    patch_file(str(strings.relative_to(ROOT)), patch_strings)

# --- 4. ProfileEditorResult intent-extra keys ---------------------------------
def patch_profile_result(text: str, rel: str) -> str:
    pattern = (r'const val (EXTRA_\w+)\s*=\s*\n\s*"' + re.escape(ORIGINAL_ID) +
               r'\.extra\.([A-Z_]+)"')
    text, n = re.subn(
        pattern,
        r'val \1 =\n        "${AppConfig.ANG_PACKAGE}.extra.\2"',
        text)
    if n != 3 and "AppConfig.ANG_PACKAGE" not in text:
        fail(f"{rel}: expected 3 EXTRA_* constants, found {n}; upstream changed this file")
    if "import com.v2ray.ang.AppConfig" not in text:
        text = text.replace("import android.content.Intent\n",
                            "import android.content.Intent\nimport com.v2ray.ang.AppConfig\n", 1)
    return text


patch_file("V2rayNG/app/src/main/java/com/v2ray/ang/ui/mobile/server/ProfileEditorResult.kt",
           patch_profile_result)

# --- 5. Disable the built-in upstream update checker --------------------------
MARKER = "GongCun fork: upstream updater disabled"

def patch_updater(text: str, rel: str) -> str:
    if MARKER in text:
        return text
    if "import com.v2ray.ang.BuildConfig" not in text:
        fail(f"{rel}: BuildConfig import not found; upstream changed this file")
    anchor = (r'(suspend fun checkForUpdate\(includePreRelease: Boolean = false\)'
              r': CheckUpdateResult = withContext\(Dispatchers\.IO\) \{)')
    # NOT an unconditional return: that would make the rest of the body
    # unreachable, and Kotlin then drops the null-check smart cast on
    # `latestRelease`, failing compilation (observed in CI run 53167332169).
    # A runtime package-id guard keeps the following code reachable.
    repl = (r'\1\n        // ' + MARKER + r': upstream releases target the original '
            r'package id and must never be offered here.\n'
            r'        if (BuildConfig.APPLICATION_ID == "' + NEW_ID + r'") {\n'
            r'            return@withContext CheckUpdateResult(hasUpdate = false)\n'
            r'        }')
    return sub_once(anchor, repl, text, rel, "checkForUpdate")


patch_file("V2rayNG/app/src/main/java/com/v2ray/ang/handler/UpdateCheckerManager.kt",
           patch_updater)

# --- 6. (best effort) Build only arm64-v8a native libs in CI ------------------
def patch_hevtun(text: str, rel: str) -> str:
    new, n = re.subn(r'ABIS="[^"]*"', 'ABIS="arm64-v8a"', text, count=1)
    if n != 1:
        print(f"warning: {rel}: ABIS line not found, HEV will build all ABIs (slower only)")
        return text
    return new


patch_file("compile-hevtun.sh", patch_hevtun, required=False)

# --- Verification --------------------------------------------------------------
def verify(rel: str, must_contain: str, must_not_contain: str = "") -> None:
    text = final_texts.get(rel) or (ROOT / rel).read_text(encoding="utf-8")
    if must_contain not in text:
        fail(f"verify: {rel} should contain {must_contain!r}")
    if must_not_contain and must_not_contain in text:
        fail(f"verify: {rel} still contains {must_not_contain!r}")


verify("V2rayNG/app/build.gradle.kts", f'applicationId = "{NEW_ID}"')
verify("V2rayNG/app/build.gradle.kts", f'namespace = "{ORIGINAL_ID}"')
verify("V2rayNG/app/src/main/res/xml/shortcuts.xml",
       f'android:targetPackage="{NEW_ID}"', f'android:targetPackage="{ORIGINAL_ID}"')
verify("V2rayNG/app/src/main/java/com/v2ray/ang/ui/mobile/server/ProfileEditorResult.kt",
       "AppConfig.ANG_PACKAGE", f'"{ORIGINAL_ID}.extra.')
verify("V2rayNG/app/src/main/java/com/v2ray/ang/handler/UpdateCheckerManager.kt", MARKER)
# JNI contract: the native lib binds by Kotlin class name, so PKGNAME must NOT change.
verify("compile-hevtun.sh", "-DPKGNAME=com/v2ray/ang/service")

print()
print(f"GongCun patch {'(dry-run) ' if DRY_RUN else ''}done. "
      f"applicationId={NEW_ID} label={APP_LABEL} changed={changes or 'none (already patched)'}")
