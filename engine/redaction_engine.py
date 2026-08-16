"""
Local, offline NER + regex redaction engine for Indian legal documents.
Nothing in this module makes a network call. All processing happens on-device.
"""

import json
import re
import secrets
from datetime import datetime, timezone

from presidio_analyzer import AnalyzerEngine, Pattern, PatternRecognizer
from presidio_analyzer.nlp_engine import NlpEngineProvider

# ---------------------------------------------------------------------------
# spaCy model selection: prefer larger models if installed, fall back gracefully.
# ---------------------------------------------------------------------------
_MODEL_PREFERENCE = ["en_core_web_lg", "en_core_web_md", "en_core_web_sm"]


def _pick_installed_model():
    import spacy.util

    for name in _MODEL_PREFERENCE:
        if spacy.util.is_package(name):
            return name
    raise RuntimeError(
        "No spaCy English model found. Run:\n"
        "  python -m spacy download en_core_web_lg\n"
        "(or en_core_web_sm for a lighter/faster download)"
    )


def _build_analyzer():
    model_name = _pick_installed_model()
    nlp_config = {
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": "en", "model_name": model_name}],
    }
    provider = NlpEngineProvider(nlp_configuration=nlp_config)
    nlp_engine = provider.create_engine()
    analyzer = AnalyzerEngine(nlp_engine=nlp_engine, supported_languages=["en"])
    _register_indian_recognizers(analyzer)
    return analyzer, model_name


# ---------------------------------------------------------------------------
# Custom recognizers for identifiers common in Indian legal / KYC documents.
# Presidio's built-ins don't cover these out of the box.
# ---------------------------------------------------------------------------
def _register_indian_recognizers(analyzer: AnalyzerEngine):
    recognizers = [
        PatternRecognizer(
            supported_entity="IN_PAN",
            name="in_pan_recognizer",
            patterns=[Pattern(name="pan", regex=r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", score=0.85)],
            context=["pan", "permanent account number"],
        ),
        PatternRecognizer(
            supported_entity="IN_AADHAAR",
            name="in_aadhaar_recognizer",
            patterns=[
                Pattern(name="aadhaar_spaced", regex=r"\b\d{4}\s\d{4}\s\d{4}\b", score=0.75),
                Pattern(name="aadhaar_plain", regex=r"\b\d{12}\b", score=0.4),
            ],
            context=["aadhaar", "aadhar", "uidai"],
        ),
        PatternRecognizer(
            supported_entity="IN_GSTIN",
            name="in_gstin_recognizer",
            patterns=[
                Pattern(
                    name="gstin",
                    regex=r"\b\d{2}[A-Z]{5}\d{4}[A-Z]\d[Z][A-Z0-9]\b",
                    score=0.9,
                )
            ],
            context=["gst", "gstin"],
        ),
        PatternRecognizer(
            supported_entity="IN_CNR",
            name="in_cnr_recognizer",
            patterns=[
                # eCourts CNR format: 2 state letters + 2-digit court code + 16 digits
                Pattern(name="cnr", regex=r"\b[A-Z]{2}[A-Z0-9]{2}\d{16}\b", score=0.8)
            ],
            context=["cnr", "case number record"],
        ),
        PatternRecognizer(
            supported_entity="IN_CASE_NO",
            name="in_case_no_recognizer",
            patterns=[
                # e.g. "CS(OS) 123/2024", "Crl.M.C. 4521/2023", "W.P.(C) 9981/2022"
                Pattern(
                    name="case_no",
                    regex=r"\b[A-Za-z.\(\)]{2,15}\s?\d{1,6}\s?/\s?\d{4}\b",
                    score=0.55,
                )
            ],
            context=["case no", "petition no", "suit no", "wp", "crl"],
        ),
        PatternRecognizer(
            supported_entity="IN_IFSC",
            name="in_ifsc_recognizer",
            patterns=[Pattern(name="ifsc", regex=r"\b[A-Z]{4}0[A-Z0-9]{6}\b", score=0.85)],
            context=["ifsc", "bank"],
        ),
        PatternRecognizer(
            supported_entity="IN_PHONE",
            name="in_phone_recognizer",
            patterns=[
                Pattern(
                    name="in_mobile",
                    regex=r"\b(?:\+?91[\-\s]?)?[6-9]\d{9}\b",
                    score=0.6,
                )
            ],
            context=["phone", "mobile", "contact", "call"],
        ),
        PatternRecognizer(
            supported_entity="IN_PINCODE",
            name="in_pincode_recognizer",
            patterns=[Pattern(name="pincode", regex=r"\b\d{6}\b", score=0.3)],
            context=["pin", "pincode", "postal"],
        ),
    ]
    for r in recognizers:
        analyzer.registry.add_recognizer(r)


# Entities we actively redact. PERSON/ORG/LOCATION come from spaCy NER via Presidio's
# default recognizers; the rest are the custom ones above + Presidio's built-in
# EMAIL_ADDRESS / DATE_TIME / PHONE_NUMBER.
DEFAULT_ENTITIES = [
    "PERSON",
    "ORGANIZATION",
    "LOCATION",
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "IN_PAN",
    "IN_AADHAAR",
    "IN_GSTIN",
    "IN_CNR",
    "IN_CASE_NO",
    "IN_IFSC",
    "IN_PHONE",
]

# Entities that are noisy/low-precision if turned on by default (e.g. bare 6-digit
# pincodes collide with lots of numbers). Off by default; user can opt in.
OPTIONAL_ENTITIES = ["IN_PINCODE", "DATE_TIME"]

# Structured regex identifiers are far more reliable than generic NER (PERSON/ORG/
# LOCATION) on the same span, so they win conflicts. Higher number = wins.
_ENTITY_PRIORITY = {
    "IN_PAN": 3,
    "IN_AADHAAR": 3,
    "IN_GSTIN": 3,
    "IN_CNR": 3,
    "IN_CASE_NO": 3,
    "IN_IFSC": 3,
    "IN_PHONE": 3,
    "IN_PINCODE": 1,
    "EMAIL_ADDRESS": 3,
    "PHONE_NUMBER": 2,
    "PERSON": 1,
    "ORGANIZATION": 1,
    "LOCATION": 1,
    "DATE_TIME": 1,
}


def _resolve_overlaps(results):
    """Presidio returns raw hits from every recognizer, including overlapping spans
    across different entity types (e.g. a regex ID recognizer and spaCy NER both
    firing on the same characters). Greedily keep the highest-priority, then
    highest-score, then longest span; drop anything that overlaps a kept span.
    """
    ranked = sorted(
        results,
        key=lambda r: (
            -_ENTITY_PRIORITY.get(r.entity_type, 0),
            -r.score,
            -(r.end - r.start),
        ),
    )
    kept = []
    occupied = []
    for r in ranked:
        if any(not (r.end <= s or r.start >= e) for (s, e) in occupied):
            continue
        kept.append(r)
        occupied.append((r.start, r.end))
    return kept


class Redactor:
    """Stateful redactor: holds one entity<->token map per session/document set,
    so the same entity gets the same token everywhere it appears, and callers
    can restore later using the exported key.
    """

    def __init__(self, include_optional: bool = False):
        self.analyzer, self.model_name = _build_analyzer()
        self.entities = DEFAULT_ENTITIES + (OPTIONAL_ENTITIES if include_optional else [])
        self.value_to_token = {}
        self.token_to_value = {}
        self._counters = {}

    # -- token bookkeeping ---------------------------------------------------
    def _token_for(self, entity_type: str, value: str) -> str:
        norm = value.strip()
        cache_key = (entity_type, norm.lower())
        if cache_key in self.value_to_token:
            return self.value_to_token[cache_key]
        self._counters[entity_type] = self._counters.get(entity_type, 0) + 1
        token = f"<<{entity_type}_{self._counters[entity_type]}>>"
        self.value_to_token[cache_key] = token
        self.token_to_value[token] = norm
        return token

    # -- core text redaction --------------------------------------------------
    def redact_text(self, text: str) -> str:
        if not text:
            return text
        results = self.analyzer.analyze(text=text, entities=self.entities, language="en")
        results = _resolve_overlaps(results)
        # sort by start desc so earlier replacements don't shift later spans
        results = sorted(results, key=lambda r: r.start, reverse=True)
        out = text
        for r in results:
            original = text[r.start : r.end]
            token = self._token_for(r.entity_type, original)
            out = out[: r.start] + token + out[r.end :]
        return out

    def restore_text(self, text: str) -> str:
        if not text:
            return text
        # Longest tokens first to avoid partial-overlap issues (unlikely but cheap safety)
        for token in sorted(self.token_to_value, key=len, reverse=True):
            text = text.replace(token, self.token_to_value[token])
        return text

    # -- key file (LOCAL ONLY — never upload this) ---------------------------
    def export_key(self) -> str:
        payload = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "tool": "local-legal-redactor",
            "model": self.model_name,
            "key_id": secrets.token_hex(4),
            "token_to_value": self.token_to_value,
        }
        return json.dumps(payload, indent=2, ensure_ascii=False)

    @classmethod
    def from_key_json(cls, key_json: str) -> "Redactor":
        data = json.loads(key_json)
        inst = cls.__new__(cls)  # skip __init__ (no need to reload the analyzer to restore)
        inst.analyzer = None
        inst.model_name = data.get("model")
        inst.entities = DEFAULT_ENTITIES
        inst.token_to_value = data["token_to_value"]
        inst.value_to_token = {}
        inst._counters = {}
        return inst
