#!/bin/bash
# Builds dist/Local Redactor.app — a double-clickable Mac app that needs nothing
# pre-installed on the target machine. Run this on a Mac with uv available.
set -euo pipefail

SRC="$(cd "$(dirname "$0")" && pwd)"
APP="$SRC/dist/Local Redactor.app"
C="$APP/Contents"

UV_BIN="${UV_BIN:-$(command -v uv || true)}"
[ -x "$UV_BIN" ] || {
  echo "uv not found. Install it with:  curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
  exit 1
}

rm -rf "$APP"
mkdir -p "$C/MacOS" "$C/Resources/payload"

cp "$SRC/mac/Info.plist" "$C/Info.plist"
cp "$SRC/mac/launch.sh"  "$C/MacOS/LocalRedactor"
chmod +x "$C/MacOS/LocalRedactor"

# The app itself, minus anything machine-specific.
rsync -a --exclude '__pycache__' --exclude '.DS_Store' \
  "$SRC/app.py" "$SRC/launcher.py" "$SRC/requirements.txt" \
  "$SRC/engine" "$SRC/handlers" "$SRC/.streamlit" \
  "$C/Resources/payload/"

# uv fetches Python and the dependencies on first launch, so the user never
# installs anything themselves.
cp "$UV_BIN" "$C/Resources/uv"

cp /System/Library/CoreServices/CoreTypes.bundle/Contents/Resources/LockedIcon.icns \
   "$C/Resources/icon.icns"

# Ad-hoc signature: not Apple-notarised (that needs a paid developer account),
# but enough that macOS runs it once the user approves it the first time.
codesign --force --deep --sign - "$APP" >/dev/null 2>&1 \
  || echo "note: ad-hoc signing failed — the app still runs, expect a Gatekeeper prompt"
xattr -cr "$APP" 2>/dev/null || true

# Zip for handing to someone else. ditto is the one that keeps the +x bit and
# the bundle structure intact.
( cd "$SRC/dist" && rm -f "Local Redactor.zip" \
  && ditto -c -k --sequesterRsrc --keepParent "Local Redactor.app" "Local Redactor.zip" )

echo "Built:  $APP"
echo "Ship:   $SRC/dist/Local Redactor.zip  ($(du -sh "$SRC/dist/Local Redactor.zip" | cut -f1))"
