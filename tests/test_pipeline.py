from anonymizer.config import AnonymizationMode
from anonymizer.models import EntityMatch
from anonymizer.replacement import PlaceholderMapper


def test_anonymize_mode_uses_plain_labels() -> None:
    mapper = PlaceholderMapper(AnonymizationMode.ANONYMIZE)
    matches = [
        EntityMatch("EMAIL", 0, 10, "a@b.it", 0.9, "email", "body.paragraph[0]"),
        EntityMatch("EMAIL", 20, 30, "a@b.it", 0.9, "email", "body.paragraph[0]"),
    ]

    replacements = mapper.build_replacements(matches)

    assert replacements[0].placeholder == "[EMAIL]"
    assert replacements[1].placeholder == "[EMAIL]"


def test_pseudonymize_mode_is_stable_within_document() -> None:
    mapper = PlaceholderMapper(AnonymizationMode.PSEUDONYMIZE)
    matches = [
        EntityMatch("PERSONA", 0, 11, "Mario Rossi", 0.8, "person", "body.paragraph[0]"),
        EntityMatch("PERSONA", 20, 31, "Mario Rossi", 0.8, "person", "body.paragraph[1]"),
        EntityMatch("PERSONA", 40, 52, "Luca Bianchi", 0.8, "person", "body.paragraph[1]"),
    ]

    replacements = mapper.build_replacements(matches)

    assert replacements[0].placeholder == "[PERSONA_1]"
    assert replacements[1].placeholder == "[PERSONA_1]"
    assert replacements[2].placeholder == "[PERSONA_2]"
