# Local Legal Redactor

A drag-and-drop tool that redacts names, organizations, and Indian legal/KYC
identifiers (PAN, Aadhaar, GSTIN, CNR, case numbers, IFSC, phone numbers) from
a document — **entirely on your own computer**. Nothing is uploaded to any
server. There is no network call anywhere in the redaction or restoration
code path (check `engine/redaction_engine.py` and `handlers/file_handlers.py`
yourself — no `requests`, no API client).

Run this **before** pasting a document into ChatGPT, Claude, or any other AI
tool. Get back the tokenized text/file, use that with the AI tool, then use
the "Restore" tab here (with your local key file) to swap the tokens back to
real names in the final draft.

---

**[⬇ Download for Mac](https://github.com/Brahm-sareen/local-legal-redactor/releases/latest)** — 20 MB, macOS 11 or later. No Python, no terminal.

## Install on a Mac — no terminal, ever

1. Double-click **`Local Redactor.zip`** to unzip it.
2. Drag **Local Redactor** into your **Applications** folder.
3. Double-click it.

**The first time only**, macOS will refuse to open it and say it's from an
unidentified developer. That's because this app isn't signed with a paid Apple
developer account — not because anything is wrong with it. To allow it: open
**System Settings → Privacy & Security**, scroll down until you see *Local
Redactor* named there, and click **Open Anyway**. You do this once, never again.

It then sets itself up: it downloads its own copy of Python, the language model
and everything else it needs — about **1 GB, so allow 5–15 minutes** on a normal
connection. A dialog appears to tell you it has started, and the app window
opens by itself when it's ready. **Every launch after that is instant**, and
works with your WiFi and data turned off entirely.

To quit, close the window like any other Mac app.

> **On the one download:** that first-run setup is the only time this app touches
> the internet, and all it fetches is the software itself, from the public Python
> package index. No document, name or key file is ever sent anywhere, at any
> point — before, during or after setup. Once installed, you can turn networking
> off permanently and it keeps working.

### Where it puts things

| What | Where |
|---|---|
| The app | `/Applications/Local Redactor.app` |
| Its private Python environment | `~/Library/Application Support/LocalRedactor` |
| Log, if something goes wrong | `~/Library/Logs/LocalRedactor.log` |

Deleting those three removes it completely.

---

## Running it from source instead (developers)

You need Python 3.10+. From inside this folder:

```bash
python3 -m venv venv
source venv/bin/activate        # Mac/Linux
venv\Scripts\activate           # Windows

pip install -r requirements.txt  # includes the en_core_web_lg NER model
streamlit run app.py
```

That opens a browser tab at `http://localhost:8501` — a URL that only exists on
your machine. `Ctrl+C` in the terminal stops it.

For the native window instead of a browser tab, run `python launcher.py`.

## Handing it to someone else

Send them `dist/Local Redactor.zip` (about 20 MB). How you send it decides how
much friction they hit:

| Route | What they experience |
|---|---|
| **USB stick / handed over in person** | No Gatekeeper prompt at all — files that never came from the internet aren't quarantined. Best for a training room. |
| **Google Drive / WeTransfer link** | Normal path: one-time "Open Anyway" in System Settings. |
| **AirDrop** | Same as a download — still quarantined, still one-time approval. |
| **Email attachment** | Works under 25 MB, but some mail providers strip archives containing programs. Prefer a link. |

The app is ad-hoc signed, not Apple-notarised, so on a machine it was downloaded
to macOS will refuse the first launch and point at System Settings → Privacy &
Security → **Open Anyway**. That is one click, once, per person. Paying for an
Apple Developer account ($99/year) and notarising the build is the only way to
remove that step.

Do not add files inside `Local Redactor.app` after building — anything written
into the bundle invalidates its signature, and macOS then reports the app as
*damaged* rather than merely unverified.

## Building the Mac app

On a Mac with [uv](https://docs.astral.sh/uv/) installed:

```bash
./build_mac_app.sh
```

This produces `dist/Local Redactor.app` and a ~20 MB `dist/Local Redactor.zip`
to hand out. The bundled `uv` binary is Apple-silicon; on an Intel Mac the app
downloads the matching one on first launch. Nothing else is required on the
target machine — no Python, no Homebrew, no terminal.

---

## How to use it

1. **Redact tab** — paste text or upload a `.docx` / `.pdf` / `.txt` / `.csv` /
   `.xlsx` file. Click Redact. You get back a tokenized version
   (`<<PERSON_1>>`, `<<IN_PAN_1>>`, etc.) plus a **key file**
   (`redaction_key.json`).
2. Use the tokenized text/file with any AI tool as normal.
3. **Restore tab** — upload the key file plus the AI's output. Get back the
   real names/numbers in place of the tokens.

**Treat the key file like a password.** It is the only thing that can reverse
the redaction. Keep it local. Never attach it to the same email/chat as the
redacted document, and never upload it anywhere — including to the very AI
tool you're using the redacted document with.

---

## Known limitations (read before relying on this for a live matter)

- **Context-dependent references aren't caught.** "The whistleblower," "the
  opposing counsel's client" — a regex/NER model has no way to know these are
  sensitive. Always eyeball the redacted output before sending it anywhere.
- **PDF text that wraps across a line break** may not be caught, since the PDF
  search is literal-substring based.
- **PDF restore can render smaller text** if the real value is longer than its
  token (a PyMuPDF font-fit quirk) — content is always correct, only sizing is
  affected. For anything you'll need to restore later, prefer redacting the
  `.docx` or plain-text version of a document rather than the PDF.
- **DOCX formatting**: if a single name/entity is split across differently
  formatted runs within one paragraph (e.g. half-bolded), the replacement
  token collapses to the first run's formatting. Rare in practice, but flag
  such documents for a manual once-over.
- This is a **v1 tool** — false positives (over-redaction) are the safe
  failure mode and will happen sometimes (e.g. flagging "PAN" itself when the
  small language model is used). False negatives are the dangerous failure
  mode — for anything genuinely high-stakes, a human should still review the
  redacted output before it leaves your machine.

## Project structure

```
app.py                       — Streamlit UI (Redact / Restore / About tabs)
engine/redaction_engine.py   — Presidio setup, Indian identifier recognizers,
                                overlap resolution, tokenization, key export/import
handlers/file_handlers.py    — format-specific redact/restore for docx, pdf,
                                csv, xlsx, txt
launcher.py                  — desktop shell: runs Streamlit on a loopback port
                                and shows it in a native window
.streamlit/config.toml       — loopback-only binding, telemetry off
requirements.txt             — deps including the pinned en_core_web_lg model
build_mac_app.sh             — builds dist/Local Redactor.app + .zip
mac/launch.sh                — what the .app runs: first-launch setup, then launcher.py
mac/Info.plist               — bundle metadata (name, icon, identifier)
```
