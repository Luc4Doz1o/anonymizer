"""Small I/O helpers kept for compatibility with the initial scaffold."""

from pathlib import Path


TEXT_ENCODINGS = ("utf-8-sig", "utf-8", "cp1252")


def ensure_parent_dir(path: str | Path) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)


def read_text_with_fallback(path: str | Path) -> tuple[str, str]:
    file_path = Path(path)
    for encoding in TEXT_ENCODINGS:
        try:
            return file_path.read_text(encoding=encoding), encoding
        except UnicodeDecodeError:
            continue
    return file_path.read_text(encoding="utf-8", errors="replace"), "utf-8-replace"
