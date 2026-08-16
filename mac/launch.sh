#!/bin/bash
# Entry point inside Local Redactor.app. Sets up a private Python environment on
# first launch, then hands over to launcher.py.
#
# Everything writable lives in ~/Library/Application Support/LocalRedactor so the
# .app itself stays read-only and can sit in /Applications untouched.

RES="$(cd "$(dirname "$0")/../Resources" && pwd)"
SUPPORT="$HOME/Library/Application Support/LocalRedactor"
LOG="$HOME/Library/Logs/LocalRedactor.log"
VENV="$SUPPORT/venv"
STAMP="$SUPPORT/.installed"
REQ="$RES/payload/requirements.txt"

mkdir -p "$SUPPORT" "$(dirname "$LOG")"
exec >>"$LOG" 2>&1
echo "=== launch $(date) ==="

die() {  # show a real dialog, because there is no terminal to print to
  osascript -e "display alert \"Local Legal Redactor\" message \"$1\" as critical" >/dev/null 2>&1
  exit 1
}

# uv manages Python and the dependencies. The bundled copy is arm64 (Apple
# silicon); an Intel Mac fetches its own on first launch.
UV="$RES/uv"
if ! "$UV" --version >/dev/null 2>&1; then
  UV="$SUPPORT/uv/uv"
  if [ ! -x "$UV" ]; then
    curl -LsSf https://astral.sh/uv/install.sh \
      | env UV_INSTALL_DIR="$SUPPORT/uv" UV_NO_MODIFY_PATH=1 sh \
      || die "Could not download the setup tool. Check your internet connection and open the app again."
  fi
fi

# Rebuild the environment whenever requirements.txt changes; otherwise skip
# straight to launching.
REQ_HASH="$(shasum -a 256 "$REQ" | cut -d' ' -f1)"
if [ "$(cat "$STAMP" 2>/dev/null)" != "$REQ_HASH" ]; then
  osascript -e 'display dialog "Setting up the redactor.

This happens only once. It downloads about 1 GB, so give it 5–15 minutes on a normal connection.

The app window opens by itself when it is ready — you can leave this and do something else." buttons {"OK"} default button "OK" with title "One-time setup" with icon note giving up after 25' >/dev/null 2>&1 &

  "$UV" venv --python 3.12 "$VENV" \
    || die "Could not set up Python on this Mac. See ~/Library/Logs/LocalRedactor.log."
  "$UV" pip install --python "$VENV/bin/python" -r "$REQ" \
    || die "Setup could not finish downloading. Check your internet connection and open the app again."
  echo "$REQ_HASH" > "$STAMP"
fi

# Lets the window use the app's own icon and name rather than "python".
export REDACTOR_ICNS="$RES/icon.icns"

# Keep Python's bytecode cache out of the .app. Writing .pyc files inside the
# bundle invalidates its code signature, which turns the normal "unidentified
# developer" prompt into "the app is damaged" on anyone else's Mac.
export PYTHONPYCACHEPREFIX="$SUPPORT/pycache"

exec "$VENV/bin/python" "$RES/payload/launcher.py"
