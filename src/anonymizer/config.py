from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path


class AnonymizationMode(StrEnum):
    ANONYMIZE = "anonymize"
    PSEUDONYMIZE = "pseudonymize"


@dataclass(slots=True)
class PlaceholderConfig:
    entity_labels: dict[str, str] = field(
        default_factory=lambda: {
            "PERSONA": "PERSONA",
            "CF": "CF",
            "PIVA": "PIVA",
            "EMAIL": "EMAIL",
            "PEC": "PEC",
            "TELEFONO": "TELEFONO",
            "IBAN": "IBAN",
            "CONTO": "CONTO",
            "ABI": "ABI",
            "CAB": "CAB",
            "CARTA": "CARTA",
            "SCADENZA_CARTA": "SCADENZA_CARTA",
            "CVV": "CVV",
            "IMPORTO": "IMPORTO",
            "TRANSAZIONE": "TRANSAZIONE",
            "PAGAMENTO_REF": "PAGAMENTO_REF",
            "CLIENT_ID": "CLIENT_ID",
            "BENEFICIARIO": "BENEFICIARIO",
            "CAP": "CAP",
            "CITTA": "CITTA",
            "PROVINCIA": "PROVINCIA",
            "PAESE": "PAESE",
            "DATA_NASCITA": "DATA_NASCITA",
            "INDIRIZZO": "INDIRIZZO",
            "SALUTE": "DATO_SALUTE",
            "RELIGIONE": "DATO_RELIGIONE",
            "OPINIONE_POLITICA": "DATO_POLITICO",
            "SINDACATO": "DATO_SINDACALE",
            "ORIGINE_ETNICA": "DATO_ETNICO",
            "ORIENTAMENTO_SESSUALE": "DATO_SESSUALE",
            "GENETICO_BIOMETRICO": "DATO_GENETICO",
            "GIUDIZIARIO": "DATO_GIUDIZIARIO",
        }
    )
    prefix: str = "["
    suffix: str = "]"
    separator: str = "_"

    def placeholder_for(self, entity_type: str, ordinal: int | None = None) -> str:
        label = self.entity_labels.get(entity_type, entity_type)
        if ordinal is None:
            return f"{self.prefix}{label}{self.suffix}"
        return f"{self.prefix}{label}{self.separator}{ordinal}{self.suffix}"


@dataclass(slots=True)
class DetectionConfig:
    language: str = "it"
    enable_person_detection: bool = True
    prefer_spacy_person_recognizer: bool = True
    enable_address_detection: bool = True
    enable_birth_date_detection: bool = True
    enable_financial_detection: bool = True
    enable_international_iban_detection: bool = True
    enable_amount_detection: bool = True
    enable_beneficiary_detection: bool = True
    enable_client_id_detection: bool = True
    enable_special_categories: bool = True
    spacy_model_name: str = "it_core_news_sm"
    cap_context_window: int = 24
    birth_date_context_window: int = 36
    financial_context_window: int = 48
    card_expiry_context_window: int = 56
    cvv_context_window: int = 20
    person_negative_phrases: set[str] = field(
        default_factory=lambda: {
            "zero trust",
            "public cloud",
            "private cloud",
            "hybrid cloud",
            "network security",
            "security operations",
            "security operation",
            "operations center",
            "security center",
            "active directory",
            "machine learning",
            "deep learning",
            "business continuity",
            "disaster recovery",
            "incident response",
            "threat intelligence",
            "identity governance",
            "data governance",
            "devsecops",
            "cyber security",
            "ingegneria elettronica",
            "training academy",
            "healthy work",
            "cultural competence",
            "inclusive workplaces",
            "terminal services",
        }
    )
    person_negative_context_terms: set[str] = field(
        default_factory=lambda: {
            "architettura",
            "framework",
            "modello",
            "soluzione",
            "soluzioni",
            "piattaforma",
            "tecnologia",
            "tecnologie",
            "public cloud",
            "private cloud",
            "cloud",
            "security",
            "operations",
            "operation",
            "network",
            "soar",
            "soc",
            "siem",
            "iam",
            "pam",
            "devsecops",
            "cyber",
            "infrastruttura",
            "perimetrale",
            "banca",
            "laurea",
            "academy",
            "learning",
            "work environment",
            "inclusion",
            "competence",
            "skills",
            "services",
        }
    )
    pec_domains: set[str] = field(
        default_factory=lambda: {
            "pec.it",
            "legalmail.it",
            "postecert.it",
            "arubapec.it",
            "registerpec.it",
            "pec.aruba.it",
            "pec.buffetti.it",
            "pec.actalis.it",
        }
    )


@dataclass(slots=True)
class PdfConfig:
    prefer_docx2pdf: bool = True


@dataclass(slots=True)
class AppConfig:
    mode: AnonymizationMode = AnonymizationMode.ANONYMIZE
    placeholder_config: PlaceholderConfig = field(default_factory=PlaceholderConfig)
    detection: DetectionConfig = field(default_factory=DetectionConfig)
    pdf: PdfConfig = field(default_factory=PdfConfig)
    preserve_format_best_effort: bool = True
    hash_algorithm: str = "sha256"
    input_path: Path | None = None
    output_path: Path | None = None
    report_path: Path | None = None
    pdf_output_dir: Path | None = None
