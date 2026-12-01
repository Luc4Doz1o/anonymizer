from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from anonymizer.config import DetectionConfig
from anonymizer.models import EntityMatch

try:
    from presidio_analyzer import Pattern, PatternRecognizer

    PRESIDIO_AVAILABLE = True
except ImportError:  # pragma: no cover
    Pattern = None
    PatternRecognizer = None
    PRESIDIO_AVAILABLE = False

try:
    import spacy
    from spacy.language import Language

    SPACY_AVAILABLE = True
except ImportError:  # pragma: no cover
    spacy = None
    Language = None
    SPACY_AVAILABLE = False


Validator = Callable[[str], bool]

CARD_CONTEXT_TERMS = (
    "carta",
    "carta di credito",
    "carta di debito",
    "credit card",
    "debit card",
    "visa",
    "mastercard",
    "maestro",
    "amex",
    "american express",
    "numero carta",
    "pan",
)

EXPIRY_CONTEXT_TERMS = CARD_CONTEXT_TERMS + (
    "scadenza",
    "data scadenza",
    "valida fino",
    "valid thru",
    "valid until",
    "expires",
    "expiry",
    "exp",
)

ACCOUNT_CONTEXT_TERMS = (
    "conto",
    "conto corrente",
    "c/c",
    "cc",
    "account",
    "account no",
    "numero conto",
    "n. conto",
)

BANK_CONTEXT_TERMS = (
    "banca",
    "bank",
    "iban",
    "bonifico",
    "payment",
    "pagamento",
    "beneficiario",
    "intestatario",
    "conto",
    "conto corrente",
)


def normalize_value(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip()).casefold()


def sha256_hex(value: str) -> str:
    import hashlib

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def compact_spaces(value: str) -> str:
    return re.sub(r"\s+", "", value)


def compact_alnum(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", value)


def has_context(
    text: str,
    start: int,
    end: int,
    terms: tuple[str, ...],
    *,
    window: int,
) -> bool:
    context = text[max(0, start - window) : min(len(text), end + window)].casefold()
    return any(term.casefold() in context for term in terms)


def luhn_checksum_is_valid(number: str) -> bool:
    digits = [int(char) for char in number]
    checksum = 0
    parity = len(digits) % 2
    for index, digit in enumerate(digits):
        if index % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0


@dataclass(slots=True, frozen=True)
class MatchCandidate:
    entity_type: str
    start: int
    end: int
    text: str
    score: float
    recognizer: str


class BaseRecognizer:
    entity_type: str
    name: str

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        raise NotImplementedError


class PersonFilterMixin:
    _allowed_titles = ("sig", "signor", "signora", "dott", "avv", "ing", "geom", "arch")
    _positive_context_pattern = re.compile(
        r"\b(?:sottoscritto|residente|nato|nata|signor(?:a)?|sig\.?ra?|dott\.?ssa?|avv\.?|ing\.?|geom\.?|arch\.?"
        r"|mi\s+chiamo|io\s+sono|sono|nome|cognome|ciao|gentile|egregio|spett\.?le|caro|cara|buongiorno|buonasera"
        r"|da\s+parte\s+di|intestat[oa]\s+a|cliente|paziente|dipendente)\b",
        re.IGNORECASE,
    )
    # A name right next to a fiscal-code-shaped token is almost certainly a person.
    _cf_shape_nearby = re.compile(r"\b[A-Z]{6}\d{2}[A-Z]\d{2}[A-Z]\d{3}[A-Z]\b")

    def __init_person_filter__(self, config: DetectionConfig | None = None) -> None:
        self.person_filter_config = config or DetectionConfig()

    def _is_plausible_person(self, value: str, full_text: str, start: int, end: int) -> bool:
        candidate = value.strip(" ,.;:()[]")
        candidate_lower = candidate.casefold()
        if len(candidate) < 5:
            return False
        if candidate_lower in self.person_filter_config.person_negative_phrases:
            return False

        parts = [part for part in re.split(r"\s+", candidate) if part]
        lowered_parts = [part.casefold().strip(".") for part in parts]
        if lowered_parts and lowered_parts[0] in self._allowed_titles:
            parts = parts[1:]
            lowered_parts = lowered_parts[1:]
        if len(parts) < 2 or len(parts) > 4:
            return False
        if any(not re.fullmatch(r"[A-ZÀ-ÖØ-Ý][a-zà-öø-ÿ'’\-]{1,30}", part) for part in parts):
            return False

        context = full_text[max(0, start - 40) : min(len(full_text), end + 40)].casefold()
        left_context = full_text[max(0, start - 32) : start]
        if self._contains_negative_context_term(context):
            if not self._has_positive_person_context(left_context):
                return False

        return True

    def _has_positive_person_context(self, text: str) -> bool:
        return bool(self._positive_context_pattern.search(text))

    def _contains_negative_context_term(self, context: str) -> bool:
        for term in self.person_filter_config.person_negative_context_terms:
            pattern = re.compile(rf"(?<!\w){re.escape(term)}(?!\w)", re.IGNORECASE)
            if pattern.search(context):
                return True
        return False

    @staticmethod
    def _is_soft_boundary(chunk: str, *, reverse: bool = False) -> bool:
        if not chunk:
            return True
        text = chunk.rstrip() if reverse else chunk.lstrip()
        if not text:
            return True
        candidate = text[-1] if reverse else text[0]
        return candidate in ",;|/\t\n\r-("

    def _is_isolated_person_candidate(self, full_text: str, start: int, end: int) -> bool:
        left_chunk = full_text[max(0, start - 4) : start]
        right_chunk = full_text[end : min(len(full_text), end + 4)]
        if not self._is_soft_boundary(left_chunk, reverse=True):
            return False
        if not self._is_soft_boundary(right_chunk):
            return False

        segment_delimiters = "\n\r\t;|,"
        segment_start = max((full_text.rfind(delimiter, 0, start) for delimiter in segment_delimiters), default=-1) + 1
        segment_end_candidates = [index for delimiter in segment_delimiters if (index := full_text.find(delimiter, end)) != -1]
        segment_end = min(segment_end_candidates, default=len(full_text))

        segment = full_text[segment_start:segment_end].strip()
        if not segment:
            return False

        before = full_text[segment_start:start].strip(" \t,;|/-")
        after = full_text[end:segment_end].strip(" \t,;|/-")
        if before or after:
            return False

        token_count = len(segment.split())
        return 2 <= token_count <= 4


class RegexRecognizer(BaseRecognizer):
    """Use Presidio's PatternRecognizer when available, else plain regex."""

    def __init__(
        self,
        entity_type: str,
        name: str,
        patterns: list[tuple[str, str, float]],
        flags: int = re.IGNORECASE,
        validator: Validator | None = None,
        classifier: Callable[[str, str], str] | None = None,
    ) -> None:
        self.entity_type = entity_type
        self.name = name
        self.patterns = patterns
        self.flags = flags
        self.validator = validator
        self.classifier = classifier
        self._compiled = [
            (pattern_name, re.compile(pattern, flags), score)
            for pattern_name, pattern, score in patterns
        ]
        self._presidio = self._build_presidio()

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        if self._presidio is not None:
            results = self._presidio.analyze(text=text, entities=[self.entity_type], nlp_artifacts=None)
            return self._map_results(
                [(result.start, result.end, float(result.score)) for result in results], text, location
            )

        matches: list[tuple[int, int, float]] = []
        for _, compiled, score in self._compiled:
            for match in compiled.finditer(text):
                matches.append((match.start(), match.end(), score))
        return self._map_results(matches, text, location)

    def _map_results(
        self, spans: list[tuple[int, int, float]], text: str, location: str
    ) -> list[EntityMatch]:
        results: list[EntityMatch] = []
        for start, end, score in spans:
            value = text[start:end]
            if self.validator and not self.validator(value):
                continue
            entity_type = self.classifier(value, text) if self.classifier else self.entity_type
            results.append(
                EntityMatch(
                    entity_type=entity_type,
                    start=start,
                    end=end,
                    text=value,
                    score=score,
                    recognizer=self.name,
                    location=location,
                )
            )
        return results

    def _build_presidio(self) -> PatternRecognizer | None:
        if not PRESIDIO_AVAILABLE:
            return None
        assert Pattern is not None and PatternRecognizer is not None
        patterns = [Pattern(name=name, regex=regex, score=score) for name, regex, score in self.patterns]
        return PatternRecognizer(supported_entity=self.entity_type, patterns=patterns, name=self.name)


class ContextualDateRecognizer(BaseRecognizer):
    entity_type = "DATA_NASCITA"
    name = "birth_date_context"
    _date_patterns = [
        re.compile(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b"),
        re.compile(
            r"\b\d{1,2}\s+(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre)\s+\d{2,4}\b",
            re.IGNORECASE,
        ),
    ]
    _context = ("nato", "nata", "nato il", "nata il", "data di nascita", "luogo e data di nascita")

    def __init__(self, context_window: int) -> None:
        self.context_window = context_window

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        lowered = text.casefold()
        for pattern in self._date_patterns:
            for match in pattern.finditer(text):
                context = lowered[max(0, match.start() - self.context_window) : match.end()]
                if any(token in context for token in self._context):
                    matches.append(
                        EntityMatch(
                            entity_type=self.entity_type,
                            start=match.start(),
                            end=match.end(),
                            text=match.group(0),
                            score=0.8,
                            recognizer=self.name,
                            location=location,
                        )
                    )
        return matches


class CapRecognizer(BaseRecognizer):
    entity_type = "CAP"
    name = "cap_context"
    _pattern = re.compile(r"\b\d{5}\b")
    _city_follow_pattern = re.compile(
        r"^\s+[A-ZÀ-ÖØ-Ý][A-Za-zÀ-ÖØ-öø-ÿ'’\-]+(?:\s+[A-ZÀ-ÖØ-Ý][A-Za-zÀ-ÖØ-öø-ÿ'’\-]+){0,3}(?=\s*(?:\([A-Z]{2}\)|-|$|,))"
    )

    def __init__(self, context_window: int) -> None:
        self.context_window = context_window

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        lowered = text.casefold()
        for match in self._pattern.finditer(text):
            window = lowered[
                max(0, match.start() - self.context_window) : min(len(text), match.end() + self.context_window)
            ]
            suffix = text[match.end() : min(len(text), match.end() + 48)]
            if any(token in window for token in ("cap", "c.a.p", "codice avviamento postale", "residente in")) or self._city_follow_pattern.match(suffix):
                matches.append(
                    EntityMatch(
                        entity_type=self.entity_type,
                        start=match.start(),
                        end=match.end(),
                        text=match.group(0),
                        score=0.65,
                        recognizer=self.name,
                        location=location,
                    )
                )
        return matches


class CityRecognizer(BaseRecognizer):
    entity_type = "CITTA"
    name = "city_context"
    _cap_prefix_pattern = re.compile(
        r"\b\d{5}\s+([A-ZÀ-ÖØ-Ý][A-Za-zÀ-ÖØ-öø-ÿ'’\-]+(?:\s+[A-ZÀ-ÖØ-Ý][A-Za-zÀ-ÖØ-öø-ÿ'’\-]+){0,3})(?=\s*(?:\([A-Z]{2}\)|-|$|,))"
    )
    _city_prefix_pattern = re.compile(
        r"\b(?:(?i:città|comune|residente\s+in))\s+di\s+([A-ZÀ-ÖØ-Ý][A-Za-zÀ-ÖØ-öø-ÿ'’\-]+(?:\s+[A-ZÀ-ÖØ-Ý][A-Za-zÀ-ÖØ-öø-ÿ'’\-]+){0,3})\b",
    )

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        for pattern in (self._cap_prefix_pattern, self._city_prefix_pattern):
            for match in pattern.finditer(text):
                value = match.group(1).strip()
                if value.casefold() in {"residenza", "domicilio", "residente"}:
                    continue
                matches.append(
                    EntityMatch(
                        entity_type=self.entity_type,
                        start=match.start(1),
                        end=match.end(1),
                        text=value,
                        score=0.72,
                        recognizer=self.name,
                        location=location,
                    )
                )
        return matches


class ProvinceRecognizer(BaseRecognizer):
    entity_type = "PROVINCIA"
    name = "province_context"
    _pattern = re.compile(
        r"\b\d{5}\s+[A-ZÀ-ÖØ-Ý][A-Za-zÀ-ÖØ-öø-ÿ'’\-]+(?:\s+[A-ZÀ-ÖØ-Ý][A-Za-zÀ-ÖØ-öø-ÿ'’\-]+){0,3}\s*\(([A-Z]{2})\)"
    )

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        for match in self._pattern.finditer(text):
            matches.append(
                EntityMatch(
                    entity_type=self.entity_type,
                    start=match.start(1),
                    end=match.end(1),
                    text=match.group(1),
                    score=0.74,
                    recognizer=self.name,
                    location=location,
                )
            )
        return matches


class CountryRecognizer(BaseRecognizer):
    entity_type = "PAESE"
    name = "country_context"
    _pattern = re.compile(
        r"(?:^|[-,]\s*)(Italia|Italy|Italian Republic|Repubblica Italiana)\b",
        re.IGNORECASE,
    )

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        for match in self._pattern.finditer(text):
            matches.append(
                EntityMatch(
                    entity_type=self.entity_type,
                    start=match.start(1),
                    end=match.end(1),
                    text=match.group(1),
                    score=0.7,
                    recognizer=self.name,
                    location=location,
                )
            )
        return matches


class HeuristicPersonRecognizer(PersonFilterMixin, BaseRecognizer):
    entity_type = "PERSONA"
    name = "person_heuristic"
    _pattern = re.compile(
        r"\b(?:sig\.ra|sig\.|signora|signor|dott\.ssa|dott\.|avv\.|ing\.|geom\.|arch\.)?\s*"
        r"([A-ZÀ-ÖØ-Ý][a-zà-öø-ÿ'’\-]{1,30}"
        r"(?:\s+[A-ZÀ-ÖØ-Ý][a-zà-öø-ÿ'’\-]{1,30}){1,3})\b"
    )

    _leading_stopwords = frozenset(
        {"ciao", "gentile", "caro", "cara", "egregio", "buongiorno", "buonasera", "sono", "nome", "cognome", "spett"}
    )

    def __init__(self, config: DetectionConfig | None = None) -> None:
        self.__init_person_filter__(config)

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        lowered = text.casefold()
        for match in self._pattern.finditer(text):
            context = lowered[max(0, match.start() - 24) : min(len(text), match.end() + 24)]
            start = match.start(1)
            end = match.end(1)
            nearby = text[max(0, start - 40) : min(len(text), end + 40)]
            if not (
                self._has_positive_person_context(context)
                or self._cf_shape_nearby.search(nearby)
                or self._is_isolated_person_candidate(text, start, end)
            ):
                continue
            value = match.group(1)
            # Capitalised greetings/labels ("Ciao Luca Rossi") are context, not part of the name.
            while True:
                head, _, rest = value.partition(" ")
                if rest and head.casefold() in self._leading_stopwords:
                    start += len(value) - len(rest)
                    value = rest.lstrip()
                    continue
                break
            if not self._is_plausible_person(value, text, start, end):
                continue
            matches.append(
                EntityMatch(
                    entity_type=self.entity_type,
                    start=start,
                    end=end,
                    text=value,
                    score=0.55,
                    recognizer=self.name,
                    location=location,
                )
            )
        return matches


class SpacyPersonRecognizer(PersonFilterMixin, BaseRecognizer):
    entity_type = "PERSONA"
    name = "person_spacy_it"

    def __init__(
        self,
        model_name: str = "it_core_news_sm",
        nlp: Language | None = None,
        config: DetectionConfig | None = None,
    ) -> None:
        self.__init_person_filter__(config)
        self.model_name = model_name
        self._nlp = nlp
        self._load_error: str | None = None
        if self._nlp is None:
            self._nlp = self._load_model(model_name)

    @property
    def is_available(self) -> bool:
        return self._nlp is not None

    @property
    def load_error(self) -> str | None:
        return self._load_error

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        if self._nlp is None:
            return []

        doc = self._nlp(text)
        matches: list[EntityMatch] = []
        for ent in getattr(doc, "ents", []):
            if ent.label_ not in {"PER", "PERSON"}:
                continue
            value = str(ent.text).strip()
            if not self._is_plausible_person(value, text, ent.start_char, ent.end_char):
                continue
            matches.append(
                EntityMatch(
                    entity_type=self.entity_type,
                    start=ent.start_char,
                    end=ent.end_char,
                    text=value,
                    score=0.85,
                    recognizer=self.name,
                    location=location,
                )
            )
        return matches

    def _load_model(self, model_name: str) -> Language | None:
        if not SPACY_AVAILABLE or spacy is None:
            self._load_error = "spaCy non installato."
            return None
        try:
            return spacy.load(model_name)
        except OSError:
            self._load_error = f"Modello spaCy italiano non disponibile: '{model_name}'."
            return None


class HeuristicAddressRecognizer(BaseRecognizer):
    entity_type = "INDIRIZZO"
    name = "address_heuristic"
    _pattern = re.compile(
        r"\b(?:via|viale|piazza|piazzale|corso|largo|vicolo|strada)\s+"
        r"[A-Z0-9][A-Za-zÀ-ÖØ-öø-ÿ'’.\-]*"
        r"(?:\s+[A-Z0-9][A-Za-zÀ-ÖØ-öø-ÿ'’.\-]*){0,5}"
        r"(?:\s*,?\s*(?:n\.?\s*)?\d{1,4}(?!\d)(?:/[A-Za-z0-9]+)?[A-Za-z]?)?",
        re.IGNORECASE,
    )

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        return [
            EntityMatch(
                entity_type=self.entity_type,
                start=match.start(),
                end=match.end(),
                text=match.group(0).strip(),
                score=0.6,
                recognizer=self.name,
                location=location,
            )
            for match in self._pattern.finditer(text)
        ]


class ContextualCodeRecognizer(BaseRecognizer):
    def __init__(
        self,
        *,
        entity_type: str,
        name: str,
        pattern: str,
        context_terms: tuple[str, ...],
        score: float,
        flags: int = re.IGNORECASE,
        context_window: int = 24,
    ) -> None:
        self.entity_type = entity_type
        self.name = name
        self._pattern = re.compile(pattern, flags)
        self._context_terms = context_terms
        self._score = score
        self._context_window = context_window

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        for match in self._pattern.finditer(text):
            if not has_context(text, match.start(), match.end(), self._context_terms, window=self._context_window):
                continue
            matches.append(
                EntityMatch(
                    entity_type=self.entity_type,
                    start=match.start(),
                    end=match.end(),
                    text=match.group(0),
                    score=self._score,
                    recognizer=self.name,
                    location=location,
                )
            )
        return matches


class CardNumberRecognizer(BaseRecognizer):
    entity_type = "CARTA"
    name = "card_number_regex"
    _pattern = re.compile(r"(?<!\w)(?:\d[ -]?){13,19}\d(?!\w)")

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        for match in self._pattern.finditer(text):
            value = match.group(0).strip()
            if not is_valid_payment_card(value):
                continue
            matches.append(
                EntityMatch(
                    entity_type=self.entity_type,
                    start=match.start(),
                    end=match.end(),
                    text=value,
                    score=0.94,
                    recognizer=self.name,
                    location=location,
                )
            )
        return matches


class CardExpiryRecognizer(BaseRecognizer):
    entity_type = "SCADENZA_CARTA"
    name = "card_expiry_context"
    _pattern = re.compile(r"\b(0[1-9]|1[0-2])\s*[/\-]\s*(\d{2}|\d{4})\b")

    def __init__(self, context_window: int) -> None:
        self.context_window = context_window

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        for match in self._pattern.finditer(text):
            has_expiry_context = has_context(
                text,
                match.start(),
                match.end(),
                ("scadenza", "data scadenza", "valida fino", "valid thru", "valid until", "expires", "expiry", "exp"),
                window=self.context_window,
            )
            has_card_context = has_context(
                text,
                match.start(),
                match.end(),
                CARD_CONTEXT_TERMS,
                window=self.context_window,
            )
            if not (has_expiry_context and has_card_context):
                continue
            matches.append(
                EntityMatch(
                    entity_type=self.entity_type,
                    start=match.start(),
                    end=match.end(),
                    text=match.group(0),
                    score=0.8,
                    recognizer=self.name,
                    location=location,
                )
            )
        return matches


class CvvRecognizer(BaseRecognizer):
    entity_type = "CVV"
    name = "cvv_context"
    _pattern = re.compile(
        r"\b(?:cvv|cvc|cvv2|cvc2|security\s+code|codice\s+(?:di\s+)?sicurezza|codice\s+verifica)\b"
        r"\s*(?:[:#=\-])?\s*(\d{3,4})\b",
        re.IGNORECASE,
    )

    def __init__(self, context_window: int) -> None:
        self.context_window = context_window

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        return [
            EntityMatch(
                entity_type=self.entity_type,
                start=match.start(1),
                end=match.end(1),
                text=match.group(1),
                score=0.9,
                recognizer=self.name,
                location=location,
            )
            for match in self._pattern.finditer(text)
        ]


class AccountNumberRecognizer(BaseRecognizer):
    entity_type = "CONTO"
    name = "account_number_context"
    _pattern = re.compile(
        r"\b(?:conto(?:\s+corrente)?|c/c|account(?:\s+no)?|numero\s+conto|n\.?\s*conto)\b"
        r"\s*(?:[:#=\-]|n\.?)?\s*([A-Z0-9][A-Z0-9/\-]{5,27})\b",
        re.IGNORECASE,
    )

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        for match in self._pattern.finditer(text):
            value = match.group(1).strip()
            compact = compact_alnum(value)
            if len(compact) < 6 or len(compact) > 28:
                continue
            if is_valid_iban(compact):
                continue
            if has_context(text, match.start(1), match.end(1), ACCOUNT_CONTEXT_TERMS, window=24):
                matches.append(
                    EntityMatch(
                        entity_type=self.entity_type,
                        start=match.start(1),
                        end=match.end(1),
                        text=value,
                        score=0.78,
                        recognizer=self.name,
                        location=location,
                    )
                )
        return matches


class AbiCabRecognizer(BaseRecognizer):
    name = "abi_cab_context"
    _pattern = re.compile(r"\b(ABI|CAB)\b\s*(?:[:#=\-])?\s*(\d{5})\b", re.IGNORECASE)

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        for match in self._pattern.finditer(text):
            entity_type = match.group(1).upper()
            matches.append(
                EntityMatch(
                    entity_type=entity_type,
                    start=match.start(2),
                    end=match.end(2),
                    text=match.group(2),
                    score=0.82,
                    recognizer=self.name,
                    location=location,
                )
            )
        return matches


class AmountRecognizer(BaseRecognizer):
    entity_type = "IMPORTO"
    name = "amount_eur_regex"
    _pattern = re.compile(
        r"(?<!\w)(?:€\s*\d{1,3}(?:\.\d{3})*(?:,\d{2})?|"
        r"EUR\s*\d{1,3}(?:\.\d{3})*(?:,\d{2})?|"
        r"\d{1,3}(?:\.\d{3})*(?:,\d{2})?\s*(?:€|EUR|euro))\b",
        re.IGNORECASE,
    )

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        return [
            EntityMatch(
                entity_type=self.entity_type,
                start=match.start(),
                end=match.end(),
                text=match.group(0).strip(),
                score=0.72,
                recognizer=self.name,
                location=location,
            )
            for match in self._pattern.finditer(text)
        ]


class PaymentReferenceRecognizer(BaseRecognizer):
    entity_type = "TRANSAZIONE"
    name = "payment_reference_context"
    _pattern = re.compile(
        r"\b(CRO|TRN|TRX|riferimento\s+transazione|riferimento\s+pagamento|payment\s+reference|id\s+operazione|"
        r"identificativo\s+operazione|transaction\s+id|transaction\s+reference)\b"
        r"\s*(?:[:#=\-])?\s*([A-Z0-9][A-Z0-9\-/.]{5,39})",
        re.IGNORECASE,
    )

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        for match in self._pattern.finditer(text):
            label = match.group(1).casefold()
            entity_type = "PAGAMENTO_REF" if "payment" in label or "pagamento" in label else "TRANSAZIONE"
            matches.append(
                EntityMatch(
                    entity_type=entity_type,
                    start=match.start(2),
                    end=match.end(2),
                    text=match.group(2),
                    score=0.84,
                    recognizer=self.name,
                    location=location,
                )
            )
        return matches


class BeneficiaryRecognizer(BaseRecognizer):
    entity_type = "BENEFICIARIO"
    name = "beneficiary_context"
    _pattern = re.compile(
        r"\b(?:beneficiario|beneficiary|intestatario(?:\s+conto)?|account\s+holder|ordinante)\b"
        r"\s*(?:[:#=\-])?\s*([A-Za-zÀ-ÖØ-öø-ÿ0-9][A-Za-zÀ-ÖØ-öø-ÿ0-9 '&./\-]{2,79})",
        re.IGNORECASE,
    )

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        matches: list[EntityMatch] = []
        for match in self._pattern.finditer(text):
            value = re.split(
                r"(?=[,;]|\bIBAN\b|\bSWIFT\b|\bBIC\b|\bcodice\s+cliente\b|\bclient\s+id\b)",
                match.group(1),
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0].strip()
            if len(value) < 3 or not re.search(r"[A-Za-zÀ-ÖØ-öø-ÿ]", value):
                continue
            if value.casefold() in {"conto", "account", "iban", "swift", "bic"}:
                continue
            end = match.start(1) + len(value)
            matches.append(
                EntityMatch(
                    entity_type=self.entity_type,
                    start=match.start(1),
                    end=end,
                    text=value,
                    score=0.68,
                    recognizer=self.name,
                    location=location,
                )
            )
        return matches


class ClientIdRecognizer(BaseRecognizer):
    entity_type = "CLIENT_ID"
    name = "client_id_context"
    _pattern = re.compile(
        r"\b(?:codice\s+cliente|client\s+id|customer\s+id|id\s+cliente|codice\s+rapporto|id\s+rapporto)\b"
        r"\s*(?:[:#=\-])?\s*([A-Z0-9][A-Z0-9\-_/.]{3,31})",
        re.IGNORECASE,
    )

    def detect(self, text: str, location: str) -> list[EntityMatch]:
        return [
            EntityMatch(
                entity_type=self.entity_type,
                start=match.start(1),
                end=match.end(1),
                text=match.group(1),
                score=0.8,
                recognizer=self.name,
                location=location,
            )
            for match in self._pattern.finditer(text)
        ]


def is_valid_codice_fiscale(value: str) -> bool:
    cf = re.sub(r"\s+", "", value).upper()
    if not re.fullmatch(r"[A-Z]{6}[0-9LMNPQRSTUV]{2}[ABCDEHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]", cf):
        return False
    odd_map = {
        **{str(i): v for i, v in enumerate([1, 0, 5, 7, 9, 13, 15, 17, 19, 21])},
        **dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 2, 4, 18, 20, 11, 3, 6, 8, 12, 14, 16, 10, 22, 25, 24, 23])),
    }
    even_map = {**{str(i): i for i in range(10)}, **{chr(ord("A") + i): i for i in range(26)}}
    total = 0
    for index, char in enumerate(cf[:15], start=1):
        total += odd_map[char] if index % 2 else even_map[char]
    return cf[-1] == chr(ord("A") + total % 26)


def is_valid_partita_iva(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    if len(digits) != 11:
        return False
    total = 0
    for index, char in enumerate(digits[:10]):
        digit = int(char)
        if index % 2 == 0:
            total += digit
        else:
            doubled = digit * 2
            total += doubled if doubled < 10 else doubled - 9
    return (10 - total % 10) % 10 == int(digits[-1])


def is_valid_iban(value: str) -> bool:
    iban = compact_spaces(value).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", iban):
        return False
    rearranged = iban[4:] + iban[:4]
    numeric = "".join(str(int(char, 36)) for char in rearranged)
    return int(numeric) % 97 == 1


def is_valid_iban_it(value: str) -> bool:
    iban = compact_spaces(value).upper()
    if not re.fullmatch(r"IT\d{2}[A-Z]\d{10}[A-Z0-9]{12}", iban):
        return False
    return is_valid_iban(iban)


def is_valid_payment_card(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    if not 13 <= len(digits) <= 19:
        return False
    if len(set(digits)) == 1:
        return False
    return luhn_checksum_is_valid(digits)


def is_valid_phone_it(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    if digits.startswith("39") and len(digits) > 9:
        digits = digits[2:]
    return 6 <= len(digits) <= 11 and digits.startswith(("0", "3"))


def classify_email_or_pec(value: str, full_text: str, config: DetectionConfig | None = None) -> str:
    cfg = config or DetectionConfig()
    domain = value.split("@")[-1].casefold()
    context_index = full_text.casefold().find(value.casefold())
    start = max(0, context_index - 12)
    context = full_text[start : context_index + len(value) + 12].casefold()
    if domain in cfg.pec_domains or "pec" in domain or "pec" in context:
        return "PEC"
    return "EMAIL"


def build_default_recognizers(config: DetectionConfig) -> list[BaseRecognizer]:
    email_classifier = lambda value, text: classify_email_or_pec(value, text, config)
    recognizers: list[BaseRecognizer] = [
        RegexRecognizer(
            entity_type="EMAIL",
            name="email_pec_regex",
            patterns=[("email", r"\b[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}\b", 0.85)],
            classifier=email_classifier,
        ),
        RegexRecognizer(
            entity_type="CF",
            name="codice_fiscale_regex",
            patterns=[("cf", r"\b[A-Z]{6}[0-9LMNPQRSTUV]{2}[ABCDEHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]\b", 0.95)],
            flags=0,
            validator=is_valid_codice_fiscale,
        ),
        ContextualCodeRecognizer(
            entity_type="CF",
            name="codice_fiscale_context",
            pattern=r"\b[A-Z]{6}[0-9LMNPQRSTUV]{2}[ABCDEHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]\b",
            context_terms=("codice fiscale", "cf", "c.f."),
            score=0.7,
            flags=0,
        ),
        RegexRecognizer(
            entity_type="CF",
            name="codice_fiscale_shape",
            patterns=[("cf_shape", r"\b[A-Z]{6}[0-9LMNPQRSTUV]{2}[ABCDEHLMPRST][0-9LMNPQRSTUV]{2}[A-Z][0-9LMNPQRSTUV]{3}[A-Z]\b", 0.6)],
            flags=0,
        ),
        RegexRecognizer(
            entity_type="PIVA",
            name="partita_iva_regex",
            patterns=[("piva", r"\b(?:IT)?\d{11}\b", 0.92)],
            flags=0,
            validator=is_valid_partita_iva,
        ),
        ContextualCodeRecognizer(
            entity_type="PIVA",
            name="partita_iva_context",
            pattern=r"\b(?:IT)?\d{11}\b",
            context_terms=("partita iva", "p.iva", "p. iva", "iva"),
            score=0.7,
            flags=0,
        ),
    ]
    if config.enable_financial_detection:
        recognizers.append(
            RegexRecognizer(
                entity_type="IBAN",
                name="iban_it_regex",
                patterns=[("iban_it", r"\bIT\d{2}[A-Z](?:\s?[A-Z0-9]){22}\b", 0.96)],
                flags=0,
                validator=is_valid_iban_it,
            )
        )
        if config.enable_international_iban_detection:
            recognizers.append(
                RegexRecognizer(
                    entity_type="IBAN",
                    name="iban_generic_regex",
                    patterns=[("iban_generic", r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b", 0.9)],
                    flags=0,
                    validator=is_valid_iban,
                )
            )
        recognizers.extend(
            [
                CardNumberRecognizer(),
                CardExpiryRecognizer(context_window=config.card_expiry_context_window),
                CvvRecognizer(context_window=config.cvv_context_window),
                AccountNumberRecognizer(),
                AbiCabRecognizer(),
                PaymentReferenceRecognizer(),
            ]
        )
        if config.enable_amount_detection:
            recognizers.append(AmountRecognizer())
        if config.enable_beneficiary_detection:
            recognizers.append(BeneficiaryRecognizer())
        if config.enable_client_id_detection:
            recognizers.append(ClientIdRecognizer())
    recognizers.extend(
        [
            RegexRecognizer(
                entity_type="TELEFONO",
                name="telefono_regex",
                patterns=[
                    (
                        "telefono",
                        r"(?<!\w)(?:\+39[\s.-]?)?(?:0\d{1,3}|3\d{2})(?:[\s.-]?\d{2,4}){2,3}(?!\w)",
                        0.8,
                    )
                ],
                validator=is_valid_phone_it,
            ),
            CapRecognizer(context_window=config.cap_context_window),
            CityRecognizer(),
            ProvinceRecognizer(),
            CountryRecognizer(),
        ]
    )
    if config.enable_birth_date_detection:
        recognizers.append(ContextualDateRecognizer(context_window=config.birth_date_context_window))
    if config.enable_person_detection:
        if config.prefer_spacy_person_recognizer:
            spacy_person = SpacyPersonRecognizer(model_name=config.spacy_model_name, config=config)
            if spacy_person.is_available:
                recognizers.append(spacy_person)
        recognizers.append(HeuristicPersonRecognizer(config))
    if config.enable_address_detection:
        recognizers.append(HeuristicAddressRecognizer())
    if config.enable_special_categories:
        from anonymizer.special_categories import SpecialCategoryRecognizer

        recognizers.append(SpecialCategoryRecognizer())
    return recognizers
