from __future__ import annotations

import argparse
import logging
from pathlib import Path

from anonymizer.config import AnonymizationMode, AppConfig
from anonymizer.processors import SUPPORTED_SUFFIXES, build_processor, expected_output_suffix, is_supported_suffix


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="anonymizer",
        description="Anonimizza file DOCX, TXT e CSV italiani e opzionalmente converte i DOCX in PDF.",
    )
    parser.add_argument("input", help="Percorso del file di input")
    parser.add_argument("--output", required=True, help="Percorso del file anonimizzato")
    parser.add_argument("--report", help="Percorso del report JSON")
    parser.add_argument(
        "--mode",
        choices=[mode.value for mode in AnonymizationMode],
        default=AnonymizationMode.ANONYMIZE.value,
        help="Modalita' di sostituzione",
    )
    parser.add_argument("--to-pdf", action="store_true", help="Converte in PDF il DOCX anonimizzato")
    parser.add_argument("--pdf-output-dir", help="Directory di output del PDF")
    parser.add_argument(
        "--preserve-format-best-effort",
        dest="preserve_format_best_effort",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Abilita o disabilita la sostituzione best effort run-by-run",
    )
    parser.add_argument("--verbose", action="store_true", help="Abilita logging verboso")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    input_path = Path(args.input)
    output_path = Path(args.output)
    report_path = Path(args.report) if args.report else None
    pdf_output_dir = Path(args.pdf_output_dir) if args.pdf_output_dir else None

    if not is_supported_suffix(input_path):
        parser.error(
            "Formato di input non supportato. Estensioni accettate: "
            + ", ".join(SUPPORTED_SUFFIXES)
        )
    if output_path.suffix.lower() != expected_output_suffix(input_path):
        parser.error(
            "L'output deve usare la stessa estensione del file di input "
            f"({expected_output_suffix(input_path)})"
        )
    if args.to_pdf and input_path.suffix.lower() != ".docx":
        parser.error("L'opzione --to-pdf e' disponibile solo per file .docx")

    config = AppConfig(
        mode=AnonymizationMode(args.mode),
        preserve_format_best_effort=args.preserve_format_best_effort,
        input_path=input_path,
        output_path=output_path,
        report_path=report_path,
        pdf_output_dir=pdf_output_dir,
    )
    processor = build_processor(config)
    result = processor.process(
        input_path=input_path,
        output_path=output_path,
        report_path=report_path,
        to_pdf=args.to_pdf,
        pdf_output_dir=pdf_output_dir,
    )

    logging.getLogger(__name__).info(
        "Documento anonimizzato in %s. Entita' rilevate: %s",
        result.output_path,
        sum(result.report.counts_by_entity.values()),
    )

    if args.to_pdf:
        pdf_status = result.report.pdf_conversion
        if pdf_status.success:
            logging.getLogger(__name__).info("PDF generato in %s", pdf_status.output_pdf)
        else:
            logging.getLogger(__name__).warning("Conversione PDF non riuscita: %s", pdf_status.message)

    return 0
