from anonymizer.config import DetectionConfig
from anonymizer.recognizers import (
    HeuristicAddressRecognizer,
    SpacyPersonRecognizer,
    build_default_recognizers,
    classify_email_or_pec,
    is_valid_codice_fiscale,
    is_valid_iban,
    is_valid_iban_it,
    is_valid_payment_card,
    is_valid_partita_iva,
)


def test_codice_fiscale_validator_accepts_valid_cf() -> None:
    assert is_valid_codice_fiscale("RSSMRA80A01H501U")


def test_partita_iva_validator_accepts_valid_piva() -> None:
    assert is_valid_partita_iva("12345678903")


def test_iban_validator_accepts_valid_iban() -> None:
    assert is_valid_iban_it("IT60X0542811101000000123456")


def test_generic_iban_validator_accepts_valid_international_iban() -> None:
    assert is_valid_iban("DE89370400440532013000")


def test_payment_card_validator_accepts_valid_card_number() -> None:
    assert is_valid_payment_card("4111 1111 1111 1111")


def test_email_classifier_recognizes_pec() -> None:
    value = classify_email_or_pec("studiolegale@pec.it", "Contatto PEC: studiolegale@pec.it")
    assert value == "PEC"


def test_default_recognizers_find_core_entities() -> None:
    recognizers = build_default_recognizers(DetectionConfig())
    text = "CF RSSMRA80A01H501U P.IVA 12345678903 IBAN IT60X0542811101000000123456"
    matches = []
    for recognizer in recognizers:
        matches.extend(recognizer.detect(text, "body.paragraph[0]"))
    entity_types = {item.entity_type for item in matches}
    assert {"CF", "PIVA", "IBAN"}.issubset(entity_types)


def test_contextual_recognizers_detect_invalid_but_labeled_cf_and_piva() -> None:
    recognizers = build_default_recognizers(DetectionConfig())
    text = "Codice fiscale RSSMRA85E12F205X - Partita IVA: 12345678901"
    matches = []
    for recognizer in recognizers:
        matches.extend(recognizer.detect(text, "body.paragraph[0]"))

    entity_map = {item.entity_type: item.text for item in matches}
    assert entity_map["CF"] == "RSSMRA85E12F205X"
    assert entity_map["PIVA"] == "12345678901"


def test_default_recognizers_find_financial_entities() -> None:
    recognizers = build_default_recognizers(DetectionConfig())
    text = (
        "IBAN estero DE89370400440532013000 "
        "Carta di credito 4111 1111 1111 1111 scadenza 05/27 cvv 123 "
        "conto corrente: 000123456789 ABI 05428 CAB 11101 "
        "Importo EUR 1.234,56 CRO ABCD12345678 "
        "Riferimento pagamento REF-2026-0001 Beneficiario Mario Rossi "
        "Codice cliente CL-998877"
    )
    matches = []
    for recognizer in recognizers:
        matches.extend(recognizer.detect(text, "body.paragraph[0]"))

    entity_types = {item.entity_type for item in matches}
    assert {
        "IBAN",
        "CARTA",
        "SCADENZA_CARTA",
        "CVV",
        "CONTO",
        "ABI",
        "CAB",
        "IMPORTO",
        "TRANSAZIONE",
        "PAGAMENTO_REF",
        "BENEFICIARIO",
        "CLIENT_ID",
    }.issubset(entity_types)


def test_payment_reference_recognizer_supports_riferimento_transazione_and_trx() -> None:
    recognizers = build_default_recognizers(DetectionConfig())
    text = "Riferimento transazione: TRX123456789"
    matches = [
        item
        for recognizer in recognizers
        for item in recognizer.detect(text, "body.paragraph[0]")
        if item.entity_type == "TRANSAZIONE"
    ]

    assert len(matches) == 1
    assert matches[0].text == "TRX123456789"


def test_card_expiry_is_ignored_without_card_context() -> None:
    recognizers = build_default_recognizers(DetectionConfig())
    text = "La prossima scadenza progettuale e' 05/27 ma non riguarda carte."
    expiry_matches = [
        item
        for recognizer in recognizers
        for item in recognizer.detect(text, "body.paragraph[0]")
        if item.entity_type == "SCADENZA_CARTA"
    ]

    assert expiry_matches == []


def test_cvv_is_ignored_without_strong_context() -> None:
    recognizers = build_default_recognizers(DetectionConfig())
    text = "Il codice 123 non va anonimizzato da solo."
    cvv_matches = [
        item
        for recognizer in recognizers
        for item in recognizer.detect(text, "body.paragraph[0]")
        if item.entity_type == "CVV"
    ]

    assert cvv_matches == []


def test_generic_iban_can_be_disabled_via_config() -> None:
    recognizers = build_default_recognizers(
        DetectionConfig(enable_international_iban_detection=False)
    )
    text = "IBAN estero DE89370400440532013000"
    iban_matches = [
        item
        for recognizer in recognizers
        for item in recognizer.detect(text, "body.paragraph[0]")
        if item.entity_type == "IBAN"
    ]

    assert iban_matches == []


def test_spacy_person_recognizer_maps_per_entities_without_real_model() -> None:
    class FakeSpan:
        def __init__(self, text: str, start_char: int, end_char: int, label_: str) -> None:
            self.text = text
            self.start_char = start_char
            self.end_char = end_char
            self.label_ = label_

    class FakeDoc:
        def __init__(self, ents: list[FakeSpan]) -> None:
            self.ents = ents

    class FakeNlp:
        def __call__(self, text: str) -> FakeDoc:
            start = text.index("Mario Rossi")
            return FakeDoc([FakeSpan("Mario Rossi", start, start + len("Mario Rossi"), "PER")])

    recognizer = SpacyPersonRecognizer(nlp=FakeNlp())
    matches = recognizer.detect("Il sottoscritto Mario Rossi dichiara.", "body.paragraph[0]")

    assert len(matches) == 1
    assert matches[0].entity_type == "PERSONA"
    assert matches[0].text == "Mario Rossi"
    assert matches[0].recognizer == "person_spacy_it"


def test_spacy_person_recognizer_filters_zero_trust_false_positive() -> None:
    class FakeSpan:
        def __init__(self, text: str, start_char: int, end_char: int, label_: str) -> None:
            self.text = text
            self.start_char = start_char
            self.end_char = end_char
            self.label_ = label_

    class FakeDoc:
        def __init__(self, ents: list[FakeSpan]) -> None:
            self.ents = ents

    class FakeNlp:
        def __call__(self, text: str) -> FakeDoc:
            start = text.index("Zero Trust")
            return FakeDoc([FakeSpan("Zero Trust", start, start + len("Zero Trust"), "PER")])

    recognizer = SpacyPersonRecognizer(nlp=FakeNlp(), config=DetectionConfig())
    text = (
        "network security & operations: costruzione della protezione perimetrale, "
        "con architettura Zero Trust e integrazione con SOAR"
    )
    matches = recognizer.detect(text, "body.paragraph[0]")

    assert matches == []


def test_address_recognizer_includes_house_number_without_comma() -> None:
    recognizer = HeuristicAddressRecognizer()
    matches = recognizer.detect("Residente in Via Roma 12, Milano.", "body.paragraph[0]")

    assert len(matches) == 1
    assert matches[0].text == "Via Roma 12"


def test_heuristic_person_recognizer_filters_zero_trust_false_positive() -> None:
    from anonymizer.recognizers import HeuristicPersonRecognizer

    recognizer = HeuristicPersonRecognizer(DetectionConfig())
    text = "con soluzioni di ultima generazione, architettura Zero Trust, e integrazione con SOAR"
    matches = recognizer.detect(text, "body.paragraph[0]")

    assert matches == []


def test_heuristic_person_recognizer_filters_learning_and_degree_titles() -> None:
    from anonymizer.recognizers import HeuristicPersonRecognizer

    recognizer = HeuristicPersonRecognizer(DetectionConfig())
    samples = [
        "Laurea in Ingegneria Elettronica (biomedica) – Politecnico di Milano, 2000",
        "GDPR Foundation – BSI Training Academy",
        "Creating a Positive and Healthy Work Environment – LinkedIn Learning",
        "Cultivating Cultural Competence and Inclusion – LinkedIn Learning",
        "Develop Interpersonal Skills for Inclusive Workplaces – LinkedIn Learning",
        "Progettato e gestito progetti di rilievo: Terminal Services.",
    ]

    for text in samples:
        assert recognizer.detect(text, "body.paragraph[0]") == []


def test_heuristic_person_recognizer_detects_isolated_name_lines() -> None:
    from anonymizer.recognizers import HeuristicPersonRecognizer

    recognizer = HeuristicPersonRecognizer(DetectionConfig())
    samples = [
        "Arianna Colpani",
        "Filipe Teixeira",
        "Giovambattista Morfea",
        "Luciana Sofia Ale",
        "Quan Lu",
    ]

    for text in samples:
        matches = recognizer.detect(text, "body.paragraph[0]")
        assert len(matches) == 1
        assert matches[0].text == text


def test_heuristic_person_recognizer_detects_csv_like_name_cells() -> None:
    from anonymizer.recognizers import HeuristicPersonRecognizer

    recognizer = HeuristicPersonRecognizer(DetectionConfig())
    text = "Mario Rossi;Chiara Sibilia;Zero Trust"
    matches = recognizer.detect(text, "row[0].col[0]")

    assert [match.text for match in matches] == ["Mario Rossi", "Chiara Sibilia"]


def test_address_recognizer_stops_before_cap_after_civic() -> None:
    recognizer = HeuristicAddressRecognizer()
    matches = recognizer.detect(
        "Via G. Marconi 7, 23854 Olginate (LC) - Italy",
        "body.paragraph[0]",
    )

    assert len(matches) == 1
    assert matches[0].text == "Via G. Marconi 7"


def test_default_recognizers_find_cap_and_city_from_address_line() -> None:
    recognizers = build_default_recognizers(DetectionConfig())
    text = "Via G. Marconi 7, 23854 Olginate (LC) - Italy"
    matches = []
    for recognizer in recognizers:
        matches.extend(recognizer.detect(text, "body.paragraph[0]"))

    entity_map = {item.entity_type: item.text for item in matches}
    assert entity_map["CAP"] == "23854"
    assert entity_map["CITTA"] == "Olginate"
    assert entity_map["PROVINCIA"] == "LC"
    assert entity_map["PAESE"] == "Italy"


def test_city_recognizer_ignores_comune_di_residenza() -> None:
    recognizers = build_default_recognizers(DetectionConfig())
    text = "Assessore al bilancio per il mio comune di residenza dal 2016 - 2021"
    city_matches = [
        item for recognizer in recognizers for item in recognizer.detect(text, "body.paragraph[0]")
        if item.entity_type == "CITTA"
    ]

    assert city_matches == []
