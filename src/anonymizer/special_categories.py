"""Deterministic recognizers for GDPR "special categories" of data.

Covers Art. 9 GDPR (health, religion, political opinions, trade-union membership,
racial/ethnic origin, sex life / sexual orientation, genetic and biometric data) and
Art. 10 (criminal convictions and offences).

The rules are intentionally deterministic: curated Italian/English lexicons plus a few
contextual patterns ("soffre di X", "iscritto alla CGIL"). No ML is involved, so the
same input always yields the same output and every rule can be audited.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from anonymizer.models import EntityMatch
from anonymizer.recognizers import BaseRecognizer

_WORD = r"[A-Za-zÀ-ÖØ-öø-ÿ'’\-]"


@dataclass(frozen=True, slots=True)
class SpecialRule:
    entity_type: str
    name: str
    pattern: str
    score: float
    group: int = 0  # capture group holding the span to redact (0 = whole match)


def _rules() -> list[SpecialRule]:
    return [
        # ---- Art. 9: salute -------------------------------------------------------------
        SpecialRule(
            "SALUTE",
            "health_lexicon",
            r"\b(?:diabet\w+|tumor[ei]|cancro|neoplasi\w+|leucemi\w+|linfom\w+|metastasi|"
            r"hiv|aids|sieropositiv\w+|epatite\s+[abc]|depressione|disturbo\s+(?:d['’]ansia|bipolare|ossessivo\w*)|"
            r"schizofreni\w+|bipolar\w+|autismo|autistic\w+|adhd|epilessi\w+|sclerosi\s+(?:multipla|laterale)|"
            r"parkinson|alzheimer|demenza|cardiopati\w+|infarto|ictus|anoressi\w+|bulimi\w+|"
            r"chemioterapi\w+|radioterapi\w+|dialisi|trapianto\s+di\s+\w+|psicofarmac\w+|antidepressiv\w+|"
            r"gravidanza|incinta|aborto|cartella\s+clinica|certificato\s+medico|diagnosi|"
            r"invalidit[àa]|disabilit[àa]|legge\s+104|"
            r"cancer|diabetes|depression|pregnan(?:t|cy)|medical\s+record|chemotherapy)\b",
            0.75,
        ),
        SpecialRule(
            "SALUTE",
            "health_context",
            rf"\b(?:soffr\w+|affett[oa]|malat[oa]|diagnosticat[oa]|curat[oa]|in\s+cura)\s+(?:di|da|per|con)\s+"
            rf"((?:un[ao]?\s+)?{_WORD}+(?:\s+{_WORD}+){{0,2}})",
            0.8,
            group=1,
        ),
        # ---- Art. 9: religione ----------------------------------------------------------
        SpecialRule(
            "RELIGIONE",
            "religion_lexicon",
            r"\b(?:cattolic\w+|musulman\w+|islam\w*|ebre[oai]|ebraic\w+|buddhist\w+|induist\w+|sikh|"
            r"protestant\w+|evangelic\w+|ortodoss[oai]|valdese|testimon\w+\s+di\s+geova|"
            r"ate[oa]|agnostic\w+|convinzioni\s+religiose|fede\s+religiosa|credo\s+religioso|"
            r"muslim|jewish|christian|buddhist|hindu|atheist)\b",
            0.75,
        ),
        # ---- Art. 9: opinioni politiche -------------------------------------------------
        SpecialRule(
            "OPINIONE_POLITICA",
            "politics_lexicon",
            r"\b(?:comunist\w+|fascist\w+|socialist\w+|anarchic\w+|leghist\w+|"
            r"partito\s+democratico|movimento\s+5\s+stelle|m5s|fratelli\s+d['’]italia|forza\s+italia|lega\s+nord|"
            r"rifondazione\s+comunista|opinioni\s+politiche|orientamento\s+politico|convinzioni\s+politiche)\b",
            0.75,
        ),
        SpecialRule(
            "OPINIONE_POLITICA",
            "politics_context",
            rf"\b(?:iscritt[oa]|tesserat[oa]|militante|simpatizzante|elettore|elettrice)\s+"
            rf"(?:al|alla|del|della|di|per)\s+(?!(?:cgil|cisl|uil|ugl|usb|cobas|fiom|sindacat)\b)"
            rf"((?:partito\s+)?(?-i:[A-ZÀ-ÖØ-Ý]{_WORD}*|[A-Z0-9]{{2,}})"
            rf"(?:\s+(?-i:[A-ZÀ-ÖØ-Ý]{_WORD}*|[A-Z0-9]{{2,}})){{0,3}})",
            0.8,
            group=1,
        ),
        # ---- Art. 9: appartenenza sindacale ---------------------------------------------
        SpecialRule(
            "SINDACATO",
            "union_lexicon",
            r"\b(?:cgil|cisl|uil|ugl|usb|cobas|fiom|fim[\s-]?cisl|uilm|"
            r"sindacat\w+|rappresentante\s+sindacale|delegato\s+sindacale|rsu|iscrizione\s+al\s+sindacato|"
            r"trade\s+union|union\s+member\w*)\b",
            0.75,
        ),
        # ---- Art. 9: origine razziale o etnica ------------------------------------------
        SpecialRule(
            "ORIGINE_ETNICA",
            "ethnic_context",
            rf"\b(?:di\s+(?:etnia|razza)\s+{_WORD}+|origine\s+(?:etnic[ao]|razzial[ei]|africana|asiatica|rom|"
            rf"sinti|ebraica|araba|slava|ispanica|romanì)|origini\s+(?:africane|asiatiche|rom|ebraiche|arabe|slave|"
            rf"ispaniche|etniche)|etnia\s+{_WORD}+|racial\s+origin|ethnic\s+origin)\b",
            0.78,
        ),
        # ---- Art. 9: vita sessuale / orientamento sessuale ------------------------------
        SpecialRule(
            "ORIENTAMENTO_SESSUALE",
            "sexual_lexicon",
            r"\b(?:omosessual\w+|eterosessual\w+|bisessual\w+|transessual\w+|transgender|gay|lesbic\w+|queer|"
            r"lgbt\w*|orientamento\s+sessuale|vita\s+sessuale|identit[àa]\s+di\s+genere|sexual\s+orientation)\b",
            0.75,
        ),
        # ---- Art. 9: dati genetici e biometrici -----------------------------------------
        SpecialRule(
            "GENETICO_BIOMETRICO",
            "genetic_biometric_lexicon",
            r"\b(?:dati\s+(?:genetic\w+|biometric\w+)|profilo\s+genetico|test\s+(?:del\s+)?dna|dna|"
            r"mutazione\s+brca\d?|impront[ae]\s+digital\w+|riconoscimento\s+(?:facciale|vocale)|"
            r"scansione\s+(?:dell['’]\s*)?(?:iride|retina)|biometric\s+data|genetic\s+data|fingerprint)\b",
            0.75,
        ),
        # ---- Art. 10: condanne penali e reati -------------------------------------------
        SpecialRule(
            "GIUDIZIARIO",
            "criminal_lexicon",
            r"\b(?:condannat\w+|condanna|pregiudicat\w+|casellario\s+giudiziale|carichi\s+pendenti|"
            r"precedenti\s+penali|indagat[oa]|imputat[oa]|arrestat[oa]|patteggiamento|"
            r"reato\s+di\s+\w+|sentenza\s+(?:penale|di\s+condanna)|criminal\s+record|convicted|"
            r"sentenced)\b",
            0.75,
        ),
    ]


class SpecialCategoryRecognizer(BaseRecognizer):
    """One recognizer, many deterministic rules; each rule emits its own entity type."""

    name = "special_categories"
    entity_type = "SPECIAL"

    def __init__(self, rules: list[SpecialRule] | None = None) -> None:
        self._compiled = [
            (rule, re.compile(rule.pattern, re.IGNORECASE)) for rule in (rules or _rules())
        ]

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        for rule, compiled in self._compiled:
            for found in compiled.finditer(text):
                start, end = found.span(rule.group)
                if start < 0 or end <= start:
                    continue
                matches.append(
                    EntityMatch(
                        entity_type=rule.entity_type,
                        start=start,
                        end=end,
                        text=text[start:end],
                        score=rule.score,
                        recognizer=f"{self.name}:{rule.name}",
                        location=location,
                    )
                )
        return matches


SPECIAL_ENTITY_TYPES = (
    "SALUTE",
    "RELIGIONE",
    "OPINIONE_POLITICA",
    "SINDACATO",
    "ORIGINE_ETNICA",
    "ORIENTAMENTO_SESSUALE",
    "GENETICO_BIOMETRICO",
    "GIUDIZIARIO",
)
