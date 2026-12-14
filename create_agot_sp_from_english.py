from __future__ import annotations

import codecs
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# =============================================================================
# CREA VERSIONE SPANISH DA ENGLISH - AGOT
# =============================================================================
# Sorgente originale inglese:
SOURCE_ENG_ROOT = Path(r"D:\Traduzioni\AGOT-ITA\agot_0_4_37\english\agot")

# Destinazione da creare:
OUTPUT_SP_ROOT = Path(r"D:\Traduzioni\AGOT-ITA\agot_sp")

ENG_SUFFIX = "_l_english.yml"
SPA_SUFFIX = "_l_spanish.yml"

HEADER_ANY_RE = re.compile(r"^[\ufeff\s]*l_[a-z_]+\s*:\s*$", re.IGNORECASE)
EOL_RE = re.compile(r"\r\n|\n|\r")

REPORT_PATH = Path(__file__).with_name("create_agot_sp_report.txt")

# Se True, cancella OUTPUT_SP_ROOT prima di ricrearlo.
# È sicuro SOLO perché OUTPUT_SP_ROOT è una cartella dedicata: ...\agot_sp
CLEAN_OUTPUT_BEFORE_BUILD = True

# Se True, se OUTPUT_SP_ROOT esiste prima della cancellazione, ne crea prima un backup.
CREATE_BACKUP_IF_OUTPUT_EXISTS = True
BACKUP_ROOT = Path(__file__).with_name(
    "agot_sp_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S")
)

# CK3/Paradox di solito gradisce UTF-8 BOM nei file localization.
WRITE_UTF8_BOM = True


@dataclass(slots=True)
class BuildReport:
    source_root: Path
    output_root: Path
    source_files_found: int = 0
    files_created: int = 0
    files_skipped_not_english_suffix: int = 0
    headers_converted: int = 0
    headers_inserted: int = 0
    errors: list[str] = field(default_factory=list)
    skipped_files: list[str] = field(default_factory=list)
    created_files: list[str] = field(default_factory=list)

    def to_text(self) -> str:
        sep = "═" * 120
        parts = [
            sep,
            "CREATE AGOT SPANISH COPY REPORT",
            f"SOURCE_ENG_ROOT: {self.source_root}",
            f"OUTPUT_SP_ROOT:  {self.output_root}",
            f"File .yml trovati: {self.source_files_found}",
            f"File creati:       {self.files_created}",
            f"File saltati perché non finiscono con {ENG_SUFFIX}: {self.files_skipped_not_english_suffix}",
            f"Header convertiti l_xxx -> l_spanish: {self.headers_converted}",
            f"Header inseriti perché mancanti: {self.headers_inserted}",
            sep,
            "1) FILE CREATI",
        ]

        if not self.created_files:
            parts.append("   —")
        else:
            parts.extend(f"   - {row}" for row in self.created_files)

        parts += [sep, "2) FILE SALTATI"]
        if not self.skipped_files:
            parts.append("   —")
        else:
            parts.extend(f"   - {row}" for row in self.skipped_files)

        parts += [sep, "3) ERRORI"]
        if not self.errors:
            parts.append("   —")
        else:
            parts.extend(f"   - {row}" for row in self.errors)

        parts.append(sep)
        return "\n".join(parts)


def detect_eol(text: str) -> str:
    match = EOL_RE.search(text)
    return match.group(0) if match else "\n"


def read_text_utf8_sig(path: Path) -> tuple[str, bool]:
    raw = path.read_bytes()
    had_bom = raw.startswith(codecs.BOM_UTF8)
    return raw.decode("utf-8-sig"), had_bom


def write_text(path: Path, text: str, *, had_bom: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    if WRITE_UTF8_BOM or had_bom:
        path.write_bytes(text.encode("utf-8-sig"))
    else:
        path.write_bytes(text.encode("utf-8"))


def ensure_safe_paths(source_root: Path, output_root: Path) -> None:
    source = source_root.resolve()
    output = output_root.resolve()

    if source == output:
        raise ValueError("SOURCE_ENG_ROOT e OUTPUT_SP_ROOT sono uguali. Blocco per sicurezza.")

    if output in source.parents:
        raise ValueError("OUTPUT_SP_ROOT è una cartella padre della sorgente. Blocco per sicurezza.")

    if source in output.parents:
        raise ValueError("OUTPUT_SP_ROOT è dentro SOURCE_ENG_ROOT. Blocco per sicurezza.")

    if output.name.lower() != "agot_sp":
        raise ValueError(
            f"OUTPUT_SP_ROOT deve chiamarsi 'agot_sp' per sicurezza. Attuale: {output}"
        )


def backup_output_if_needed(output_root: Path) -> None:
    if not CREATE_BACKUP_IF_OUTPUT_EXISTS or not output_root.exists():
        return

    if BACKUP_ROOT.exists():
        shutil.rmtree(BACKUP_ROOT)

    shutil.copytree(output_root, BACKUP_ROOT)


def clean_output_if_needed(output_root: Path) -> None:
    if CLEAN_OUTPUT_BEFORE_BUILD and output_root.exists():
        shutil.rmtree(output_root)


def english_file_to_spanish_file(rel_path: Path) -> Path:
    name = rel_path.name

    if not name.endswith(ENG_SUFFIX):
        return rel_path

    return rel_path.with_name(name[: -len(ENG_SUFFIX)] + SPA_SUFFIX)


def convert_header_to_spanish(text: str) -> tuple[str, bool, bool]:
    """
    Ritorna:
      nuovo_testo, header_convertito, header_inserito

    Cambia solo la prima intestazione localization trovata:
      l_english: -> l_spanish:

    Se non trova nessun header l_xxx:, inserisce l_spanish: in cima.
    """
    eol = detect_eol(text)
    lines = text.splitlines(keepends=True)

    if not lines:
        return "l_spanish:" + eol, False, True

    out: list[str] = []
    header_done = False
    converted = False

    for raw_line in lines:
        line = raw_line.rstrip("\r\n")
        line_eol = raw_line[len(line):] or eol

        if not header_done and HEADER_ANY_RE.match(line):
            out.append("l_spanish:" + line_eol)
            header_done = True
            converted = True
            continue

        out.append(raw_line)

    if not header_done:
        out.insert(0, "l_spanish:" + eol)
        return "".join(out), False, True

    return "".join(out), converted, False


def main() -> None:
    source_root = SOURCE_ENG_ROOT.expanduser().resolve()
    output_root = OUTPUT_SP_ROOT.expanduser().resolve()

    ensure_safe_paths(source_root, output_root)

    if not source_root.is_dir():
        raise NotADirectoryError(f"SOURCE_ENG_ROOT non esiste o non è una cartella: {source_root}")

    report = BuildReport(source_root=source_root, output_root=output_root)

    backup_output_if_needed(output_root)
    clean_output_if_needed(output_root)

    yml_files = sorted(source_root.rglob("*.yml"))
    report.source_files_found = len(yml_files)

    for eng_path in yml_files:
        try:
            rel_eng = eng_path.relative_to(source_root)

            if not eng_path.name.endswith(ENG_SUFFIX):
                report.files_skipped_not_english_suffix += 1
                report.skipped_files.append(str(rel_eng))
                continue

            rel_spa = english_file_to_spanish_file(rel_eng)
            spa_path = output_root / rel_spa

            text, had_bom = read_text_utf8_sig(eng_path)
            converted_text, header_converted, header_inserted = convert_header_to_spanish(text)

            write_text(spa_path, converted_text, had_bom=had_bom)

            report.files_created += 1
            report.created_files.append(str(rel_spa))

            if header_converted:
                report.headers_converted += 1

            if header_inserted:
                report.headers_inserted += 1

        except Exception as exc:
            report.errors.append(f"{eng_path}: {repr(exc)}")

    REPORT_PATH.write_text(report.to_text(), encoding="utf-8")

    print(report.to_text())
    print(f"\nReport scritto in: {REPORT_PATH}")
    if CREATE_BACKUP_IF_OUTPUT_EXISTS and BACKUP_ROOT.exists():
        print(f"Backup vecchio output: {BACKUP_ROOT}")


if __name__ == "__main__":
    main()
