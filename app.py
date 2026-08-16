"""
Local Legal Redactor — runs entirely on your machine. No file, text, or entity
ever leaves this browser tab / your local Python process. There is no network
call anywhere in the redaction or restoration path.
"""

import io
import json

import streamlit as st

from engine.redaction_engine import Redactor
from handlers.file_handlers import (
    process_csv,
    process_docx,
    process_pdf,
    process_txt,
    process_xlsx,
)

st.set_page_config(page_title="Local Legal Redactor", page_icon="🔒", layout="centered")

st.title("🔒 Local Legal Redactor")
st.caption(
    "Everything below runs on **your** machine. Nothing is uploaded anywhere. "
    "Close this tab and the redactor's memory of your document is gone unless "
    "you download the key file."
)

tab_redact, tab_restore, tab_about = st.tabs(["Redact", "Restore", "How this works"])

EXT_HANDLERS_TEXT_BASED = {"txt", "csv", "xlsx"}
EXT_HANDLERS_STRUCTURED = {"docx", "pdf"}


def get_ext(filename: str) -> str:
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


# ---------------------------------------------------------------------------
# REDACT TAB
# ---------------------------------------------------------------------------
with tab_redact:
    st.subheader("1. Give it something to redact")
    include_optional = st.checkbox(
        "Also flag pincodes / generic dates (noisier — more false positives)",
        value=False,
    )

    mode = st.radio("Input type", ["Paste text", "Upload file"], horizontal=True)

    pasted_text = None
    uploaded_file = None
    if mode == "Paste text":
        pasted_text = st.text_area("Paste text here", height=220)
    else:
        uploaded_file = st.file_uploader(
            "Upload a document", type=["docx", "pdf", "txt", "csv", "xlsx"]
        )

    if st.button("Redact", type="primary", use_container_width=True):
        with st.spinner("Loading local NER model and scanning for sensitive data..."):
            redactor = Redactor(include_optional=include_optional)

            if mode == "Paste text":
                if not pasted_text or not pasted_text.strip():
                    st.warning("Paste some text first.")
                    st.stop()
                redacted = redactor.redact_text(pasted_text)
                st.session_state["last_redacted_text"] = redacted
                st.session_state["last_key"] = redactor.export_key()
                st.session_state["last_output_bytes"] = None

            else:
                if uploaded_file is None:
                    st.warning("Upload a file first.")
                    st.stop()
                ext = get_ext(uploaded_file.name)
                raw = uploaded_file.read()

                if ext == "docx":
                    out_bytes = process_docx(raw, redactor.redact_text)
                elif ext == "pdf":
                    out_bytes = process_pdf(raw, redactor)
                elif ext == "txt":
                    out_bytes = process_txt(raw, redactor.redact_text)
                elif ext == "csv":
                    out_bytes = process_csv(raw, redactor.redact_text)
                elif ext == "xlsx":
                    out_bytes = process_xlsx(raw, redactor.redact_text)
                else:
                    st.error(f"Unsupported file type: {ext}")
                    st.stop()

                st.session_state["last_output_bytes"] = out_bytes
                st.session_state["last_output_name"] = f"redacted_{uploaded_file.name}"
                st.session_state["last_output_ext"] = ext
                st.session_state["last_key"] = redactor.export_key()
                st.session_state["last_redacted_text"] = None

        n_entities = len(json.loads(st.session_state["last_key"])["token_to_value"])
        st.success(f"Done. {n_entities} distinct entities redacted.")

    if st.session_state.get("last_redacted_text") is not None:
        st.subheader("2. Redacted output")
        st.text_area("Copy this — safe to paste into any AI tool", st.session_state["last_redacted_text"], height=220)

    if st.session_state.get("last_output_bytes") is not None:
        st.subheader("2. Download redacted file")
        st.download_button(
            "⬇️ Download redacted document",
            data=st.session_state["last_output_bytes"],
            file_name=st.session_state["last_output_name"],
            use_container_width=True,
        )

    if st.session_state.get("last_key") is not None:
        st.subheader("3. Save your local key")
        st.warning(
            "⚠️ This key file maps tokens back to real names/identifiers. "
            "Keep it local. Never attach it to the same email/chat as the redacted "
            "document, and never upload it anywhere."
        )
        st.download_button(
            "⬇️ Download key file (keep this private)",
            data=st.session_state["last_key"],
            file_name="redaction_key.json",
            mime="application/json",
            use_container_width=True,
        )


# ---------------------------------------------------------------------------
# RESTORE TAB
# ---------------------------------------------------------------------------
with tab_restore:
    st.subheader("1. Load your key file")
    key_file = st.file_uploader("Upload the key file from your earlier redaction", type=["json"])

    st.subheader("2. Give it the tokenized text or file to restore")
    restore_mode = st.radio(
        "Input type", ["Paste text", "Upload file"], horizontal=True, key="restore_mode"
    )
    restore_text_input = None
    restore_file = None
    if restore_mode == "Paste text":
        restore_text_input = st.text_area(
            "Paste the AI-generated / tokenized text here", height=220, key="restore_text_area"
        )
    else:
        restore_file = st.file_uploader(
            "Upload a tokenized document", type=["docx", "pdf", "txt"], key="restore_file_uploader"
        )

    if st.button("Restore", type="primary", use_container_width=True):
        if key_file is None:
            st.warning("Upload the key file first.")
            st.stop()

        key_json = key_file.read().decode("utf-8")
        restorer = Redactor.from_key_json(key_json)

        if restore_mode == "Paste text":
            if not restore_text_input or not restore_text_input.strip():
                st.warning("Paste some text first.")
                st.stop()
            restored = restorer.restore_text(restore_text_input)
            st.subheader("3. Restored text")
            st.text_area("Restored", restored, height=220)
        else:
            if restore_file is None:
                st.warning("Upload a file first.")
                st.stop()
            ext = get_ext(restore_file.name)
            raw = restore_file.read()
            if ext == "docx":
                out_bytes = process_docx(raw, restorer.restore_text)
            elif ext == "pdf":
                out_bytes = process_pdf(raw, restorer, restoring=True)
            elif ext == "txt":
                out_bytes = process_txt(raw, restorer.restore_text)
            else:
                st.error(f"Unsupported file type for restore: {ext}")
                st.stop()
            st.subheader("3. Download restored file")
            st.download_button(
                "⬇️ Download restored document",
                data=out_bytes,
                file_name=f"restored_{restore_file.name}",
                use_container_width=True,
            )


# ---------------------------------------------------------------------------
# ABOUT TAB
# ---------------------------------------------------------------------------
with tab_about:
    st.markdown(
        """
### What this does

Runs a local NER model (spaCy) plus regex recognizers for Indian legal/KYC
identifiers (PAN, Aadhaar, GSTIN, CNR, case numbers, IFSC, phone numbers) over
your document, and replaces every sensitive value with a token like
`<<PERSON_1>>` or `<<IN_PAN_1>>`.

### Why tokens instead of blackout

A permanent blackout can't be reversed. Tokens can — once you get a draft back
from an AI tool, load your key file here and swap the tokens back to the real
names/numbers. The key file **never leaves your machine** and is the only
thing that can reverse the redaction, so treat it like a password.

### What it's good at / not good at

- **Good at:** structured identifiers (PAN, Aadhaar, GSTIN, case numbers), names,
  organizations, emails, phone numbers.
- **Weaker at:** entities described by role rather than name ("the whistleblower",
  "the opposing counsel's client") — this needs contextual judgment a regex/NER
  model doesn't have. Always eyeball the redacted output before sending it anywhere.
- **PDF limitation:** entities that wrap across a line break may not be caught,
  since text search is literal. Cross-check PDF output more carefully than docx/txt.
- **PDF restore limitation:** restored text is fit into the token's original
  bounding box, so if the real value is much longer than its token, it can render
  smaller. Content is always correct — only cosmetic sizing is affected. For
  anything you'll need to restore later, prefer redacting the **.docx** (or plain
  text) version of a document rather than a PDF.

### Nothing here calls the network

Check `handlers/file_handlers.py` and `engine/redaction_engine.py` yourself —
there is no `requests`, no API client, no network call anywhere in this app.
        """
    )
