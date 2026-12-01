from __future__ import annotations

from pathlib import Path

from anonymizer.config import PdfConfig
from anonymizer.models import PdfConversionResult

try:
    from docx2pdf import convert as docx2pdf_convert

    DOCX2PDF_AVAILABLE = True
except ImportError:  # pragma: no cover
    docx2pdf_convert = None
    DOCX2PDF_AVAILABLE = False


class PdfConverter:
    """Converts DOCX to PDF using Microsoft Word via docx2pdf on Windows."""

    def __init__(self, config: PdfConfig | None = None) -> None:
        self.config = config or PdfConfig()

    def convert(self, input_docx: Path, output_dir: Path | None = None) -> PdfConversionResult:
        destination = output_dir or input_docx.parent
        destination.mkdir(parents=True, exist_ok=True)
        output_pdf = destination / f"{input_docx.stem}.pdf"

        if not self.config.prefer_docx2pdf:
            return PdfConversionResult(
                attempted=True,
                success=False,
                message="La conversione PDF e' disabilitata nella configurazione corrente.",
            )

        if not DOCX2PDF_AVAILABLE or docx2pdf_convert is None:
            return PdfConversionResult(
                attempted=True,
                success=False,
                message="docx2pdf non installato. Installa il pacchetto per usare Microsoft Word.",
            )

        try:
            docx2pdf_convert(str(input_docx), str(output_pdf))
        except Exception as exc:  # noqa: BLE001
            return PdfConversionResult(
                attempted=True,
                success=False,
                message=(
                    "Conversione PDF fallita tramite Microsoft Word/docx2pdf: "
                    f"{exc}"
                ),
            )

        if not output_pdf.exists():
            return PdfConversionResult(
                attempted=True,
                success=False,
                message="docx2pdf ha terminato senza produrre il file PDF atteso.",
            )

        return PdfConversionResult(
            attempted=True,
            success=True,
            output_pdf=str(output_pdf),
            message="Conversione PDF completata tramite Microsoft Word.",
        )
