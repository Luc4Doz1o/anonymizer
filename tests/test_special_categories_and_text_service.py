from anonymizer.config import DetectionConfig
from anonymizer.detection import HybridDetector
from anonymizer.text_service import TextAnonymizerService, utf16_index


def _types(text: str) -> dict[str, str]:
    detector = HybridDetector(DetectionConfig(prefer_spacy_person_recognizer=False))
    return {m.entity_type: m.text for m in detector.detect(text, "t")}


def test_health_lexicon_and_context():
    found = _types("Il paziente soffre di diabete di tipo 2 ed e' in chemioterapia.")
    assert "SALUTE" in found


def test_union_and_politics_and_religion():
    assert _types("E' iscritto alla CGIL da anni.")["SINDACATO"] == "CGIL"
    assert "RELIGIONE" in _types("Mario e' di religione musulmana")
    assert _types("Sono iscritta al Partito Democratico")["OPINIONE_POLITICA"].startswith("Partito")


def test_judicial_and_ethnic_and_sexual():
    assert "GIUDIZIARIO" in _types("risulta condannato per truffa")
    assert "ORIGINE_ETNICA" in _types("persona di etnia rom")
    assert "ORIENTAMENTO_SESSUALE" in _types("dichiara il proprio orientamento sessuale")


def test_no_false_positive_on_plain_text():
    assert _types("Domani ho una riunione alle 10 per il progetto") == {}


def test_service_pseudonymize_is_stable_across_calls_in_session():
    service = TextAnonymizerService(DetectionConfig(prefer_spacy_person_recognizer=False))
    first = service.anonymize(["Scrivi a mario.rossi@email.it"], session_id="s1")
    second = service.anonymize(["Ancora mario.rossi@email.it e luca@bianchi.it"], session_id="s1")
    assert "[EMAIL_1]" in first["results"][0]["text"]
    assert second["results"][0]["text"].startswith("Ancora [EMAIL_1] e [EMAIL_2]")
    other = service.anonymize(["Scrivi a luca@bianchi.it"], session_id="s2")
    assert "[EMAIL_1]" in other["results"][0]["text"]


def test_service_offsets_are_utf16_units():
    text = "\U0001F600 CF RSSMRA80A01H501U"
    assert utf16_index(text, 1) == 2
    service = TextAnonymizerService(DetectionConfig(prefer_spacy_person_recognizer=False))
    result = service.anonymize([text], mode="anonymize")["results"][0]
    rep = result["replacements"][0]
    assert rep["entity_type"] == "CF"
    # JS slicing on the original string must give back the CF
    js_view = text.encode("utf-16-le")
    assert js_view[rep["start"] * 2 : rep["end"] * 2].decode("utf-16-le") == "RSSMRA80A01H501U"
    assert result["text"] == "\U0001F600 CF [CF]"


def test_worker_protocol_handles_bad_input():
    from anonymizer.text_service import _handle

    service = TextAnonymizerService(DetectionConfig(prefer_spacy_person_recognizer=False))
    assert _handle(service, {"op": "ping"}) == {"ok": True}
    try:
        _handle(service, {"op": "anonymize", "texts": "not-a-list"})
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_person_next_to_cf_and_after_greeting():
    detector = HybridDetector(DetectionConfig(prefer_spacy_person_recognizer=False))
    found = {(m.entity_type, m.text) for m in detector.detect("Luca Dozio DZOLCU80A01H501X", "t")}
    assert ("PERSONA", "Luca Dozio") in found and ("CF", "DZOLCU80A01H501X") in found
    found = {(m.entity_type, m.text) for m in detector.detect("Ciao Luca Dozio come stai", "t")}
    assert ("PERSONA", "Luca Dozio") in found
