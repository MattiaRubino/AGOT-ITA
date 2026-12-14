#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
update_agot_translation_v3.py

Merge ricorsivo per aggiornare una traduzione AGOT/CK3 mantenendo intatti i blocchi custom.

Cosa fa:
- prende i file .yml da ITALIAN_TRANSLATION_DIR;
- li fonde dentro CURRENT_TRANSLATION_DIR mantenendo lo stesso path relativo;
- preserva TUTTI i blocchi fra #start ... AGOT ... e #end ... AGOT ...;
- preserva anche #start AGOT Disabled / #end AGOT Disabled;
- esclude dal corpo ufficiale le key già presenti nei blocchi AGOT, comprese le key commentate
  dentro il blocco Disabled;
- evita di ricopiare key attive che tu hai disabilitato nel blocco Disabled;
- opzionalmente rimuove blocchi AGOT eventualmente presenti nella sorgente ufficiale;
- scrive un report di merge.

Path schiantate in codice, niente args.
"""

from __future__ import annotations

import codecs
import re
import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import DefaultDict, Iterable, Sequence

# =============================================================================
# CONFIG - PATH SCHIANTATE IN CODICE
# =============================================================================
# Cartella DESTINAZIONE / tua traduzione attuale da aggiornare in-place.
CURRENT_TRANSLATION_DIR = Path(
    r"D:\Traduzioni\AGOT-ITA\aggiornameto mod agot\current_trad_agot\spanish"
)

# Cartella SORGENTE / nuova traduzione aggiornata da cui prendere file e key ufficiali.
ITALIAN_TRANSLATION_DIR = Path(
    r"D:\Traduzioni\AGOT-ITA\aggiornameto mod agot\traduzione_ita\spanish"
)

REPORT_PATH = Path(__file__).with_name("update_agot_translation_report.txt")

FILE_GLOB = "*.yml"

# Se True, i blocchi #start/#end AGOT presenti nella sorgente vengono rimossi prima del merge.
# Consigliato True: la sorgente dovrebbe essere "pulita", mentre i custom vengono presi dal CURRENT.
STRIP_AGOT_BLOCKS_FROM_SOURCE = True

# Se True, rimuove dal corpo ufficiale qualunque key già presente nei blocchi AGOT preservati.
FILTER_SOURCE_KEYS_ALREADY_IN_AGOT_BLOCKS = True

# Se True, se una key nel CURRENT è nel blocco #start AGOT Disabled come commento,
# la key attiva corrispondente viene esclusa dal corpo ufficiale.
FILTER_DISABLED_KEYS_FROM_SOURCE_BODY = True

# Se True, crea anche i file mancanti in CURRENT copiandoli dalla sorgente.
CREATE_MISSING_FILES = True

# Se True, elimina da CURRENT i file che non esistono nella sorgente.
# Di default False per sicurezza.
DELETE_EXTRA_CURRENT_FILES = False

# Se True, crea backup solo dei file modificati/eliminati.
CREATE_BACKUP = True
BACKUP_ROOT = Path(__file__).with_name(
    "update_agot_translation_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S")
)

# Scrittura consigliata per localizzazione CK3.
WRITE_UTF8_BOM = True

# Spazio tra header, blocchi custom e corpo ufficiale.
ADD_BLANK_LINE_AFTER_CUSTOM_BLOCKS = True

# Key da escludere sempre dal corpo ufficiale.
EXCLUDED_KEYS: set[str] = set()

# =============================================================================
# REGEX
# =============================================================================
EOL_RE = re.compile(r"\r\n|\n|\r")
HEADER_RE = re.compile(r"^[\ufeff\s]*l_[a-z_]+:\s*$", re.IGNORECASE)

# Riga key attiva:
#   key:0 "Text"
#   key: "Text"
#   key:0 $other_key$
KEY_RE = re.compile(r"^\s*([^:#\s][^:]*)\s*:\s*(.*)$")

# Riga key commentata:
#   # key:0 "Text"
COMMENTED_KEY_RE = re.compile(r"^\s*#\s*([^:#\s][^:]*)\s*:\s*(.*)$")


# =============================================================================
# DATACLASS REPORT
# =============================================================================
@dataclass(slots=True)
class BlockInfo:
    lines: list[str] = field(default_factory=list)
    active_keys: set[str] = field(default_factory=set)
    commented_keys: set[str] = field(default_factory=set)
    disabled_keys: set[str] = field(default_factory=set)

    @property
    def all_keys(self) -> set[str]:
        return set(self.active_keys) | set(self.commented_keys) | set(self.disabled_keys)


@dataclass(slots=True)
class FileMergeReport:
    rel_path: Path
    action: str
    custom_blocks_preserved: int = 0
    custom_keys_preserved: int = 0
    disabled_keys_preserved: int = 0
    source_agot_blocks_stripped: int = 0
    source_lines_filtered: int = 0
    changed: bool = False
    error: str | None = None


@dataclass(slots=True)
class MergeReport:
    current_root: Path
    source_root: Path
    source_files: int = 0
    updated: int = 0
    created: int = 0
    unchanged: int = 0
    files_changed: int = 0
    extra_current_files: list[Path] = field(default_factory=list)
    extra_current_files_deleted: list[Path] = field(default_factory=list)
    files: list[FileMergeReport] = field(default_factory=list)
    config_errors: list[str] = field(default_factory=list)

    def to_text(self) -> str:
        sep = "═" * 120
        thin = "─" * 120

        parts: list[str] = [
            sep,
            "UPDATE AGOT TRANSLATION MERGE REPORT",
            f"CURRENT / destinazione: {self.current_root}",
            f"SOURCE  / sorgente:     {self.source_root}",
            f"File sorgente trovati:  {self.source_files}",
            f"Aggiornati:             {self.updated}",
            f"Creati:                 {self.created}",
            f"Invariati:              {self.unchanged}",
            f"File modificati:        {self.files_changed}",
            f"Backup:                 {'SÌ -> ' + str(BACKUP_ROOT) if CREATE_BACKUP and self.files_changed else 'NO'}",
            sep,
        ]

        if self.config_errors:
            parts.append("❌ ERRORI CONFIGURAZIONE")
            parts.extend(f"   - {err}" for err in self.config_errors)
            parts.append(sep)
            return "\n".join(parts)

        errors = [item for item in self.files if item.error]
        changed = [item for item in self.files if item.changed and not item.error]
        unchanged = [item for item in self.files if not item.changed and not item.error]

        parts.append("1) FILE MODIFICATI / CREATI")
        if not changed:
            parts.append("   —")
        else:
            for item in sorted(changed, key=lambda x: str(x.rel_path).lower()):
                parts.append(thin)
                parts.append(f"{item.action}: {item.rel_path}")
                parts.append(f"   blocchi AGOT preservati: {item.custom_blocks_preserved}")
                parts.append(f"   key custom preservate: {item.custom_keys_preserved}")
                parts.append(f"   key Disabled preservate: {item.disabled_keys_preserved}")
                parts.append(f"   blocchi AGOT rimossi dalla sorgente: {item.source_agot_blocks_stripped}")
                parts.append(f"   righe sorgente filtrate perché già in blocchi AGOT/Excluded: {item.source_lines_filtered}")

        parts.append(sep)
        parts.append("2) FILE INVARIATI")
        if not unchanged:
            parts.append("   —")
        else:
            for item in sorted(unchanged, key=lambda x: str(x.rel_path).lower()):
                parts.append(f"   - {item.rel_path}")

        parts.append(sep)
        parts.append("3) FILE EXTRA IN CURRENT NON PRESENTI NELLA SORGENTE")
        if not self.extra_current_files and not self.extra_current_files_deleted:
            parts.append("   —")
        else:
            if self.extra_current_files:
                parts.append("   ⚠ Non modificati:")
                parts.extend(f"      - {p}" for p in sorted(self.extra_current_files, key=str))
            if self.extra_current_files_deleted:
                parts.append("   ✅ Eliminati:")
                parts.extend(f"      - {p}" for p in sorted(self.extra_current_files_deleted, key=str))

        if errors:
            parts.append(sep)
            parts.append("4) ERRORI SU FILE")
            for item in sorted(errors, key=lambda x: str(x.rel_path).lower()):
                parts.append(f"   - {item.rel_path}: {item.error}")

        parts.append(sep)
        return "\n".join(parts)


# =============================================================================
# MERGER
# =============================================================================
class AgotTranslationMerger:
    def __init__(self, current_root: Path, source_root: Path) -> None:
        self.current_root = current_root.expanduser().resolve()
        self.source_root = source_root.expanduser().resolve()
        self.report = MergeReport(
            current_root=self.current_root,
            source_root=self.source_root,
        )

    def run(self) -> MergeReport:
        if not self.current_root.is_dir():
            self.report.config_errors.append(
                f"CURRENT_TRANSLATION_DIR non esiste o non è una cartella: {self.current_root}"
            )
            return self.report

        if not self.source_root.is_dir():
            self.report.config_errors.append(
                f"ITALIAN_TRANSLATION_DIR non esiste o non è una cartella: {self.source_root}"
            )
            return self.report

        source_files = sorted(self.source_root.rglob(FILE_GLOB))
        self.report.source_files = len(source_files)

        if not source_files:
            self.report.config_errors.append(f"Nessun file {FILE_GLOB} trovato in: {self.source_root}")
            return self.report

        for source_path in source_files:
            rel_path = source_path.relative_to(self.source_root)
            dest_path = self.current_root / rel_path

            try:
                if dest_path.exists():
                    item = self._merge_existing(dest_path=dest_path, source_path=source_path, rel_path=rel_path)
                    self.report.updated += 1
                elif CREATE_MISSING_FILES:
                    item = self._create_missing(dest_path=dest_path, source_path=source_path, rel_path=rel_path)
                    self.report.created += 1
                else:
                    item = FileMergeReport(rel_path=rel_path, action="saltato_mancante", changed=False)
                    self.report.unchanged += 1

                self.report.files.append(item)
                if item.changed:
                    self.report.files_changed += 1
                else:
                    if item.action not in {"saltato_mancante"}:
                        self.report.unchanged += 1

            except Exception as exc:
                self.report.files.append(
                    FileMergeReport(rel_path=rel_path, action="errore", error=repr(exc))
                )

        self._handle_extra_current_files(source_files)
        return self.report

    def _merge_existing(self, *, dest_path: Path, source_path: Path, rel_path: Path) -> FileMergeReport:
        dest_text = read_text_utf8_sig(dest_path)
        source_text = read_text_utf8_sig(source_path)

        source_eol = detect_eol(source_text)
        dest_had_bom = dest_path.read_bytes().startswith(codecs.BOM_UTF8)

        dest_lines = dest_text.splitlines(keepends=True)
        source_lines = source_text.splitlines(keepends=True)

        header, source_body = split_header_and_body(source_lines, fallback_header="l_spanish:\n")

        custom = extract_agot_blocks(dest_lines, eol=source_eol)

        if STRIP_AGOT_BLOCKS_FROM_SOURCE:
            source_body, stripped_blocks = strip_agot_blocks(source_body)
        else:
            stripped_blocks = 0

        excluded_keys = set(EXCLUDED_KEYS)
        if FILTER_SOURCE_KEYS_ALREADY_IN_AGOT_BLOCKS:
            excluded_keys.update(custom.active_keys)
            excluded_keys.update(custom.commented_keys)

        if FILTER_DISABLED_KEYS_FROM_SOURCE_BODY:
            excluded_keys.update(custom.disabled_keys)

        body_filtered, filtered_count = filter_body_by_keys(source_body, excluded_keys)

        output_lines = build_output(
            header=header,
            custom_block_lines=custom.lines,
            body_lines=body_filtered,
            eol=source_eol,
        )

        new_text = "".join(output_lines)
        old_text = dest_text

        item = FileMergeReport(
            rel_path=rel_path,
            action="aggiornato",
            custom_blocks_preserved=count_agot_start_blocks(custom.lines),
            custom_keys_preserved=len(custom.active_keys | custom.commented_keys),
            disabled_keys_preserved=len(custom.disabled_keys),
            source_agot_blocks_stripped=stripped_blocks,
            source_lines_filtered=filtered_count,
            changed=new_text != old_text,
        )

        if item.changed:
            backup_before_write(dest_path, self.current_root, "updated")
            write_text(dest_path, new_text, had_bom=dest_had_bom)

        return item

    def _create_missing(self, *, dest_path: Path, source_path: Path, rel_path: Path) -> FileMergeReport:
        source_text = read_text_utf8_sig(source_path)
        source_eol = detect_eol(source_text)
        source_lines = source_text.splitlines(keepends=True)

        header, source_body = split_header_and_body(source_lines, fallback_header="l_spanish:\n")

        if STRIP_AGOT_BLOCKS_FROM_SOURCE:
            source_body, stripped_blocks = strip_agot_blocks(source_body)
        else:
            stripped_blocks = 0

        body_filtered, filtered_count = filter_body_by_keys(source_body, set(EXCLUDED_KEYS))
        output_lines = build_output(
            header=header,
            custom_block_lines=[],
            body_lines=body_filtered,
            eol=source_eol,
        )

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        write_text(dest_path, "".join(output_lines), had_bom=False)

        return FileMergeReport(
            rel_path=rel_path,
            action="creato",
            source_agot_blocks_stripped=stripped_blocks,
            source_lines_filtered=filtered_count,
            changed=True,
        )

    def _handle_extra_current_files(self, source_files: Sequence[Path]) -> None:
        source_rel = {path.relative_to(self.source_root) for path in source_files}
        current_files = sorted(self.current_root.rglob(FILE_GLOB))
        current_rel = {path.relative_to(self.current_root) for path in current_files}

        extra_rel = sorted(current_rel - source_rel)

        for rel_path in extra_rel:
            current_path = self.current_root / rel_path
            if DELETE_EXTRA_CURRENT_FILES:
                backup_before_write(current_path, self.current_root, "deleted_extra_files")
                current_path.unlink(missing_ok=True)
                self.report.extra_current_files_deleted.append(rel_path)
                self.report.files_changed += 1
            else:
                self.report.extra_current_files.append(rel_path)


# =============================================================================
# CORE HELPERS
# =============================================================================
def read_text_utf8_sig(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def detect_eol(text: str) -> str:
    match = EOL_RE.search(text)
    return match.group(0) if match else "\n"


def split_header_and_body(lines: Sequence[str], *, fallback_header: str) -> tuple[str, list[str]]:
    for idx, raw_line in enumerate(lines):
        line = raw_line.rstrip("\r\n")
        if HEADER_RE.match(line):
            return raw_line.rstrip("\r\n") + "\n", list(lines[idx + 1 :])

    if lines:
        return lines[0].rstrip("\r\n") + "\n", list(lines[1:])

    return fallback_header, []


def build_output(
    *,
    header: str,
    custom_block_lines: Sequence[str],
    body_lines: Sequence[str],
    eol: str,
) -> list[str]:
    out: list[str] = [normalize_eol(header, eol)]

    if custom_block_lines:
        out.extend(normalize_eol(line, eol) for line in custom_block_lines)

        if ADD_BLANK_LINE_AFTER_CUSTOM_BLOCKS:
            if out and out[-1].strip():
                out.append(eol)

    out.extend(normalize_eol(line, eol) for line in body_lines)
    return out


def normalize_eol(line: str, eol: str) -> str:
    return line.rstrip("\r\n") + eol


def is_agot_start(line: str) -> bool:
    stripped = line.strip().lower()
    return stripped.startswith("#start") and "agot" in stripped


def is_agot_end(line: str) -> bool:
    stripped = line.strip().lower()
    return stripped.startswith("#end") and "agot" in stripped


def is_disabled_block_line(line: str) -> bool:
    stripped = line.strip().lower()
    return stripped.startswith("#start") and "agot" in stripped and "disabled" in stripped


def extract_active_key(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or HEADER_RE.match(line):
        return None

    match = KEY_RE.match(line)
    if not match:
        return None

    key = match.group(1).strip()
    return key or None


def extract_commented_key(line: str) -> str | None:
    match = COMMENTED_KEY_RE.match(line)
    if not match:
        return None

    key = match.group(1).strip()
    return key or None


def extract_agot_blocks(lines: Sequence[str], *, eol: str) -> BlockInfo:
    """
    Estrae tutti i blocchi #start/#end AGOT dal CURRENT.

    Importante:
    - le key attive nei blocchi AGOT vengono escluse dal corpo ufficiale;
    - le key commentate, soprattutto nel blocco Disabled, vengono raccolte;
    - le key commentate nel blocco Disabled vengono considerate disabled_keys.
    """
    info = BlockInfo()
    in_block = False
    in_disabled_block = False

    for raw_line in lines:
        line = raw_line.rstrip("\r\n")

        if is_agot_start(line):
            in_block = True
            in_disabled_block = is_disabled_block_line(line)

        if in_block:
            cleaned = line.lstrip("\ufeff")
            info.lines.append(cleaned + eol)

            active_key = extract_active_key(line)
            if active_key is not None:
                info.active_keys.add(active_key)

            commented_key = extract_commented_key(line)
            if commented_key is not None:
                info.commented_keys.add(commented_key)
                if in_disabled_block:
                    info.disabled_keys.add(commented_key)

            if is_agot_end(line):
                in_block = False
                in_disabled_block = False

    return info


def strip_agot_blocks(lines: Sequence[str]) -> tuple[list[str], int]:
    out: list[str] = []
    in_block = False
    stripped_blocks = 0

    for raw_line in lines:
        line = raw_line.rstrip("\r\n")

        if is_agot_start(line):
            in_block = True
            stripped_blocks += 1
            continue

        if in_block:
            if is_agot_end(line):
                in_block = False
            continue

        out.append(raw_line)

    return out, stripped_blocks


def filter_body_by_keys(body: Iterable[str], excluded_keys: set[str]) -> tuple[list[str], int]:
    """
    Rimuove dal corpo ufficiale le righe attive con key escluse.
    Tiene commenti e righe non-key.
    Collassa anche eventuali doppioni nel corpo sorgente: tiene la prima occorrenza.
    """
    out: list[str] = []
    seen_keys: set[str] = set()
    removed = 0

    for raw_line in body:
        key = extract_active_key(raw_line.rstrip("\r\n"))

        if key is not None:
            if key in excluded_keys:
                removed += 1
                continue

            if key in seen_keys:
                removed += 1
                continue

            seen_keys.add(key)

        out.append(raw_line if raw_line.endswith(("\n", "\r")) else raw_line + "\n")

    return out, removed


def count_agot_start_blocks(lines: Sequence[str]) -> int:
    return sum(1 for line in lines if is_agot_start(line))


def backup_before_write(path: Path, root: Path, category: str) -> None:
    if not CREATE_BACKUP or not path.exists():
        return

    try:
        rel = path.relative_to(root)
    except ValueError:
        rel = Path(path.name)

    backup_path = BACKUP_ROOT / category / rel
    backup_path.parent.mkdir(parents=True, exist_ok=True)

    if not backup_path.exists():
        shutil.copy2(path, backup_path)


def write_text(path: Path, text: str, *, had_bom: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    if WRITE_UTF8_BOM or had_bom:
        path.write_bytes(text.encode("utf-8-sig"))
    else:
        path.write_bytes(text.encode("utf-8"))


# =============================================================================
# MAIN
# =============================================================================
def main() -> None:
    merger = AgotTranslationMerger(
        current_root=CURRENT_TRANSLATION_DIR,
        source_root=ITALIAN_TRANSLATION_DIR,
    )
    report = merger.run()

    REPORT_PATH.write_text(report.to_text(), encoding="utf-8")
    print(report.to_text())
    print(f"\nReport scritto in: {REPORT_PATH}")


if __name__ == "__main__":
    main()
