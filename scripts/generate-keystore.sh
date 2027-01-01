#!/bin/bash
# Generate the fixed GongCun signing keystore ONCE on your own machine.
# (Requires a JDK: `keytool` must be on PATH.)
#
# Usage:  bash scripts/generate-keystore.sh [output.jks]
#
# Then create these four repository secrets (Settings > Secrets and variables
# > Actions) so every CI build signs with this same key and can overwrite the
# installed app:
#   APP_KEYSTORE_BASE64    base64 of the .jks file (command printed below)
#   APP_KEYSTORE_PASSWORD  gongcun-store
#   APP_KEYSTORE_ALIAS     gongcun
#   APP_KEY_PASSWORD       gongcun-store  (PKCS12: same as the store password)
#
# NEVER regenerate or lose this keystore: a different signature cannot
# overwrite-install; you would have to uninstall the app (losing its data)
# and install fresh. Keep at least two backups offline. The keystore itself
# is git-ignored (*.jks) and must never be committed.
set -euo pipefail

OUT="${1:-gongcun.jks}"
if [ -e "$OUT" ]; then
  echo "error: $OUT already exists; refusing to overwrite an existing signing key" >&2
  exit 1
fi

# PKCS12 requires the key password to equal the store password (keytool would
# otherwise store the key under the store password and the signer could not
# unlock it with the distinct key password).
keytool -genkeypair -keystore "$OUT" \
  -alias gongcun -keyalg RSA -keysize 2048 -validity 10000 \
  -storepass gongcun-store -keypass gongcun-store \
  -dname "CN=v2rayNG-GongCun, O=GongCun, C=US" -storetype PKCS12

echo
echo "Created $OUT"
echo "Passwords: store=gongcun-store key=gongcun-store alias=gongcun"
echo
echo "Linux/macOS secret value:"
echo "  base64 -w0 $OUT"
echo "Windows PowerShell secret value:"
echo "  [Convert]::ToBase64String([IO.File]::ReadAllBytes('$OUT'))"
