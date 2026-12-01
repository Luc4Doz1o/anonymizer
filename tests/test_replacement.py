from anonymizer.config import AnonymizationMode
from anonymizer.models import EntityMatch
from anonymizer.replacement import PlaceholderMapper


def test_apply_to_text_uses_generated_placeholders() -> None:
    mapper = PlaceholderMapper(AnonymizationMode.PSEUDONYMIZE)
    matches = [
        EntityMatch("EMAIL", 9, 32, "mario.rossi@example.com", 0.9, "email", "body.paragraph[0]"),
    ]
    replacements = mapper.build_replacements(matches)
    result = mapper.apply_to_text("Scrivi a mario.rossi@example.com", replacements)
    assert result == "Scrivi a [EMAIL_1]"
