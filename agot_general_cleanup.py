from __future__ import annotations

import codecs
import re
import shutil
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import DefaultDict, Iterable, Iterator, Sequence

# =============================================================================
# CONFIG - PATH SCHIANTATE IN CODICE
# =============================================================================
# 1) Cartella principale da pulire/auditare ricorsivamente.
#    Il programma cicla tutti i .yml sotto questa cartella.
TARGET_ROOT = Path(r"D:\Traduzioni\AGOT-ITA\AGOT-ITA\localization")

# 2) Controllo extra sui replace AGOT:
#    legge i file inglesi AGOT con marker #AGOT Added / #AGOT Modified
#    e controlla che le key modificate/aggiunte siano presenti nel blocco
#    #start ... AGOT ... / #end ... AGOT ... del file spagnolo corrispondente.
RUN_REPLACE_AGOT_BLOCK_AUDIT = True
ENG_REPLACE_ROOT = Path(r"D:\Traduzioni\AGOT-ITA\agot_0_4_37\replace\english")
SPA_REPLACE_ROOT = Path(r"D:\Traduzioni\AGOT-ITA\AGOT-ITA\localization\replace\spanish")

# 3) Fix extra su TUTTA la localizzazione AGOT:
#    confronta tutti i file inglesi *_l_english.yml trovati sotto ENG_AGOT_FULL_ROOT
#    con i corrispondenti *_l_spanish.yml sotto SPA_LOCALIZATION_ROOT.
#
#    Regola operativa:
#      A) se una key SPA extra esiste nell'ENG sotto #AGOT Disabled, NON viene eliminata qui:
#         viene gestita prima dal fix #AGOT Disabled, che la sposta/commenta nel blocco
#         #start AGOT Disabled / #end AGOT Disabled;
#      B) se una key SPA extra NON esiste proprio nell'ENG, nemmeno sotto #AGOT Disabled,
#         viene eliminata direttamente;
#      C) i file SPA senza ENG corrispondente vengono ignorati: possono essere vanilla/base game.
RUN_EXTRA_TRANSLATION_KEYS_AUDIT = True
DELETE_EXTRA_TRANSLATION_KEYS = True
ENG_AGOT_FULL_ROOT = Path(r"D:\Traduzioni\AGOT-ITA\agot_0_4_37")
SPA_LOCALIZATION_ROOT = Path(r"D:\Traduzioni\AGOT-ITA\AGOT-ITA\localization")

# Se True, segnala anche key extra dentro blocchi #start/#end AGOT.
# Lascialo True se vuoi vedere tutto quello che esiste nella traduzione ma non nell'inglese.
REPORT_EXTRA_KEYS_INSIDE_AGOT_BLOCK = True

# 4) Fix #AGOT Disabled:
#    legge i marker #AGOT Disabled nei file inglesi AGOT e, nei file spagnoli
#    corrispondenti, prende eventuali key ancora attive, le rimuove dalla loro
#    posizione originale e le mette commentate in un blocco dedicato.
RUN_AGOT_DISABLED_SYNC = True
ENG_DISABLED_ROOT = ENG_AGOT_FULL_ROOT
SPA_DISABLED_ROOT = SPA_LOCALIZATION_ROOT
DISABLED_BLOCK_START = "#start AGOT Disabled"
DISABLED_BLOCK_END = "#end AGOT Disabled"

# Se True, controlla anche il caso futuro in cui AGOT riattiva una key:
# se la key resta commentata nel tuo blocco #start/#end AGOT Disabled,
# ma nell'ENG corrente non è più sotto #AGOT Disabled, viene segnalata nel report.
RUN_DISABLED_REACTIVATED_AUDIT = True

# Se hai key custom volute che non esistono nell'inglese, puoi metterle qui per non vederle nel report.
EXTRA_KEYS_ALLOWED: set[str] = set()

FILE_GLOB = "*.yml"
REPORT_PATH = Path(__file__).with_name("agot_general_cleanup_report.txt")

# Correzioni automatiche richieste
FIX_DUPLICATE_KEYS = True
FIX_ESCAPED_QUOTES = True          # sostituisce \" con "
ESCAPED_QUOTE_FROM = r'\"'
ESCAPED_QUOTE_TO = '"'

# Sicurezza: crea backup SOLO dei file che modifica, fuori dalla cartella della mod.
CREATE_BACKUP = True
BACKUP_ROOT = Path(__file__).with_name(
    "agot_general_cleanup_backup_" + datetime.now().strftime("%Y%m%d_%H%M%S")
)

# Se il file viene riscritto, lo salva in UTF-8 BOM, formato consigliato per localizzazione CK3.
WRITE_CHANGED_FILES_WITH_UTF8_BOM = True

# Report extra: può essere molto lungo su mod grosse. Di default lo lascio spento.
REPORT_DUPLICATE_KEYS_ACROSS_FILES = False

# Per #AGOT Added controlliamo SOLO la riga immediatamente sotto al marker.
# Se quella key è già nel blocco #start/#end AGOT dello SPA, non viene segnalata.
AGOT_ADDED_COLLECT_CONTIGUOUS_ACTIVE_KEYS = False

# Per #AGOT Modified:
# - se sotto il marker ci sono vecchie key commentate (#KEY:...), prende il blocco attivo
#   corrispondente, come nei file AGOT dove vengono mostrate le righe vanilla disattivate;
# - se invece sotto il marker c'è direttamente una key attiva, prende SOLO quella riga;
# - se dopo le righe commentate arriva un altro marker #AGOT, per esempio #AGOT Disabled,
#   si ferma subito e NON aggancia la prima key attiva molto più sotto.
# Questo evita di inglobare righe successive non marcate quando AGOT usa #AGOT Modified
# come marker puntuale riga-per-riga.
AGOT_MODIFIED_SINGLE_ACTIVE_WITHOUT_OLD_COMMENT = True

# =============================================================================
# REGEX / COSTANTI
# =============================================================================
EOL_RE = re.compile(r"\r\n|\n|\r")
HEADER_RE = re.compile(r"^[\ufeff\s]*l_[a-z_]+:\s*$", re.IGNORECASE)

# Riga localizzazione Paradox/CK3:
#   key:0 "Testo"
#   key: "Testo"
#   key:0 $other_key$
# Evita header e commenti; prende la key prima del primo ':' utile.
KEY_RE = re.compile(r"^\s*([^:#\s][^:]*)\s*:\s*(.*)$")

# Riga key commentata, tipica dei blocchi #AGOT Modified:
#   #ERROR_HOOF:1 "old text"
COMMENTED_KEY_RE = re.compile(r"^\s*#\s*([^:#\s][^:]*)\s*:\s*(.*)$")

# Caratteri di controllo vietati dentro le righe, esclusi newline/tab gestiti a parte.
CONTROL_RE = re.compile(r"[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]")

SPECIAL_SUSPICIOUS_CHARS: dict[str, str] = {
    "\t": "TAB reale/invisibile",
    "\u00A0": "NBSP / spazio non separabile",
    "\u200B": "ZERO WIDTH SPACE",
    "\u200C": "ZERO WIDTH NON-JOINER",
    "\u200D": "ZERO WIDTH JOINER",
    "\u2060": "WORD JOINER",
    "\ufeff": "BOM in mezzo al file / ZERO WIDTH NO-BREAK SPACE",
    "\ufffd": "REPLACEMENT CHARACTER: carattere rotto da encoding",
}

def _detect_eol(text: str) -> str:
    match = EOL_RE.search(text)
    return match.group(0) if match else "\n"


CONTROL_CHAR_NAMES: dict[int, str] = {
    0x00: "NUL / NULL",
    0x01: "SOH / START OF HEADING",
    0x02: "STX / START OF TEXT",
    0x03: "ETX / END OF TEXT",
    0x04: "EOT / END OF TRANSMISSION",
    0x05: "ENQ / ENQUIRY",
    0x06: "ACK / ACKNOWLEDGE",
    0x07: "BEL / BELL",
    0x08: "BS / BACKSPACE",
    0x0B: "VT / VERTICAL TAB",
    0x0C: "FF / FORM FEED",
    0x0E: "SO / SHIFT OUT",
    0x0F: "SI / SHIFT IN",
    0x10: "DLE / DATA LINK ESCAPE",
    0x11: "DC1 / DEVICE CONTROL 1",
    0x12: "DC2 / DEVICE CONTROL 2",
    0x13: "DC3 / DEVICE CONTROL 3",
    0x14: "DC4 / DEVICE CONTROL 4",
    0x15: "NAK / NEGATIVE ACKNOWLEDGE",
    0x16: "SYN / SYNCHRONOUS IDLE",
    0x17: "ETB / END OF TRANSMISSION BLOCK",
    0x18: "CAN / CANCEL",
    0x19: "EM / END OF MEDIUM",
    0x1A: "SUB / SUBSTITUTE",
    0x1B: "ESC / ESCAPE",
    0x1C: "FS / FILE SEPARATOR",
    0x1D: "GS / GROUP SEPARATOR",
    0x1E: "RS / RECORD SEPARATOR",
    0x1F: "US / UNIT SEPARATOR",
    0x7F: "DEL / DELETE",
}


# =============================================================================
# DATACLASS REPORT
# =============================================================================
@dataclass(frozen=True, slots=True)
class KeyOccurrence:
    key: str
    line_index: int       # 0-based
    line_no: int          # 1-based
    in_agot_block: bool


@dataclass(slots=True)
class FileReport:
    path: Path
    had_utf8_bom: bool = True
    decode_error: str | None = None
    changed: bool = False

    escaped_quotes_fixed: list[int] = field(default_factory=list)
    duplicate_keys_removed: list[str] = field(default_factory=list)
    missing_final_quote: list[str] = field(default_factory=list)
    strange_chars: list[str] = field(default_factory=list)
    escaped_single_quotes: list[str] = field(default_factory=list)
    code_fences: list[str] = field(default_factory=list)

    def has_findings(self) -> bool:
        return any(
            (
                self.decode_error,
                not self.had_utf8_bom,
                self.escaped_quotes_fixed,
                self.duplicate_keys_removed,
                self.missing_final_quote,
                self.strange_chars,
                self.escaped_single_quotes,
                self.code_fences,
                self.changed,
            )
        )


@dataclass(frozen=True, slots=True)
class AgotRequiredKey:
    key: str
    eng_file: Path
    eng_line_no: int
    marker: str
    marker_line_no: int
    raw_line: str


@dataclass(slots=True)
class SpanishAgotBlockInfo:
    path: Path
    exists: bool
    has_agot_block: bool = False
    inside_keys: dict[str, list[int]] = field(default_factory=dict)
    outside_keys: dict[str, list[int]] = field(default_factory=dict)
    decode_error: str | None = None


@dataclass(frozen=True, slots=True)
class MissingAgotBlockKey:
    key: str
    marker: str
    eng_file: Path
    eng_line_no: int
    marker_line_no: int
    spa_file: Path
    reason: str
    outside_lines: tuple[int, ...] = tuple()


@dataclass(slots=True)
class AgotReplaceAuditReport:
    eng_root: Path
    spa_root: Path
    eng_files_scanned: int = 0
    markers_found: int = 0
    required_keys_found: int = 0
    missing_keys: list[MissingAgotBlockKey] = field(default_factory=list)
    missing_spanish_files: list[str] = field(default_factory=list)
    marker_without_active_keys: list[str] = field(default_factory=list)
    config_errors: list[str] = field(default_factory=list)

    def has_findings(self) -> bool:
        return any(
            (
                self.config_errors,
                self.missing_keys,
                self.missing_spanish_files,
                self.marker_without_active_keys,
            )
        )

    def to_text(self) -> str:
        thin = "─" * 120
        parts: list[str] = [
            "CONTROLLO REPLACE AGOT - #AGOT Added / #AGOT Modified vs blocco #start/#end AGOT",
            f"ENG replace root: {self.eng_root}",
            f"SPA replace root: {self.spa_root}",
            f"File ENG scansionati: {self.eng_files_scanned}",
            f"Marker #AGOT trovati: {self.markers_found}",
            f"Key AGOT richieste trovate in ENG: {self.required_keys_found}",
        ]

        if self.config_errors:
            parts.append("❌ Errori configurazione:")
            parts.extend(f"   - {err}" for err in self.config_errors)
            return "\n".join(parts)

        if not self.has_findings():
            parts.append("✅ Tutte le key #AGOT Added/#AGOT Modified risultano presenti nel blocco #start/#end AGOT dei file spagnoli.")
            return "\n".join(parts)

        if self.missing_spanish_files:
            parts.append(thin)
            parts.append("❌ File spagnoli mancanti rispetto ai file ENG con marker AGOT:")
            parts.extend(f"   - {row}" for row in self.missing_spanish_files)

        if self.missing_keys:
            parts.append(thin)
            parts.append("❌ Key AGOT presenti in ENG ma NON presenti dentro il blocco #start/#end AGOT nello SPA:")

            for item in sorted(self.missing_keys, key=lambda x: (str(x.spa_file).lower(), x.eng_line_no, x.key)):
                outside = ""
                if item.outside_lines:
                    outside = f" | trovata FUORI blocco SPA alle righe: {', '.join(str(x) for x in item.outside_lines)}"

                parts.append(
                    f"   - {item.key} | {item.marker} | ENG riga {item.eng_line_no} "
                    f"(marker riga {item.marker_line_no}) | SPA: {item.spa_file}{outside} | {item.reason}"
                )

        if self.marker_without_active_keys:
            parts.append(thin)
            parts.append("⚠ Marker #AGOT senza key attive rilevate subito sotto:")
            parts.extend(f"   - {row}" for row in self.marker_without_active_keys)

        return "\n".join(parts)


@dataclass(frozen=True, slots=True)
class ExtraTranslationKey:
    key: str
    spa_file: Path
    spa_line_no: int
    eng_files: tuple[Path, ...]
    raw_line: str
    in_agot_block: bool


@dataclass(slots=True)
class ExtraTranslationKeysAuditReport:
    eng_root: Path
    spa_root: Path
    eng_files_scanned: int = 0
    spa_files_scanned: int = 0
    comparable_spa_files: int = 0
    files_with_extra_keys: int = 0
    files_changed: int = 0
    extra_keys: list[ExtraTranslationKey] = field(default_factory=list)
    disabled_keys_skipped: list[ExtraTranslationKey] = field(default_factory=list)
    eng_files_not_mapped: list[str] = field(default_factory=list)
    config_errors: list[str] = field(default_factory=list)

    def has_findings(self) -> bool:
        return any(
            (
                self.config_errors,
                self.extra_keys,
                self.disabled_keys_skipped,
                self.eng_files_not_mapped,
            )
        )

    def to_text(self) -> str:
        thin = "─" * 120
        action = "rimosse" if DELETE_EXTRA_TRANSLATION_KEYS else "trovate"
        parts: list[str] = [
            "FIX KEY EXTRA NELLA TRADUZIONE - SPA vs ENG AGOT",
            f"ENG root: {self.eng_root}",
            f"SPA localization root: {self.spa_root}",
            f"File ENG scansionati: {self.eng_files_scanned}",
            f"File SPA scansionati: {self.spa_files_scanned}",
            f"File SPA confrontabili con ENG: {self.comparable_spa_files}",
            f"File SPA con key extra: {self.files_with_extra_keys}",
            f"File SPA modificati: {self.files_changed}",
            f"Key extra {action}: {len(self.extra_keys)}",
            f"Key extra riconosciute come #AGOT Disabled nell'ENG e NON eliminate da questo fix: {len(self.disabled_keys_skipped)}",
            "Nota 1: il fix #AGOT Disabled gira PRIMA di questo controllo e sposta/commenta quelle key nel blocco Disabled.",
            "Nota 2: i file SPA senza file ENG corrispondente vengono ignorati, perché possono essere traduzioni vanilla/base game.",
        ]

        if self.config_errors:
            parts.append("❌ Errori configurazione:")
            parts.extend(f"   - {err}" for err in self.config_errors)
            return "\n".join(parts)

        if not self.has_findings():
            parts.append("✅ Nessuna key extra trovata nei file SPA confrontabili con l'ENG AGOT.")
            return "\n".join(parts)

        if self.eng_files_not_mapped:
            parts.append(thin)
            parts.append("⚠ File ENG non mappati a nessun percorso SPA:")
            parts.extend(f"   - {row}" for row in self.eng_files_not_mapped)

        if self.extra_keys:
            parts.append(thin)
            title = "✅ Key presenti nello SPA ma assenti nell'ENG corrispondente, eliminate:" if DELETE_EXTRA_TRANSLATION_KEYS else "❌ Key presenti nello SPA ma assenti nell'ENG corrispondente:"
            parts.append(title)

            grouped: dict[Path, list[ExtraTranslationKey]] = defaultdict(list)
            for item in self.extra_keys:
                grouped[item.spa_file].append(item)

            for spa_file in sorted(grouped, key=lambda p: str(p).lower()):
                parts.append(thin)
                parts.append(str(spa_file))
                for item in sorted(grouped[spa_file], key=lambda x: (x.spa_line_no, x.key)):
                    where = "DENTRO blocco #start/#end AGOT" if item.in_agot_block else "FUORI blocco AGOT"
                    eng_display = ", ".join(str(path) for path in item.eng_files) if item.eng_files else "ENG non trovato"
                    raw = item.raw_line.strip()
                    if len(raw) > 240:
                        raw = raw[:237] + "..."
                    parts.append(
                        f"   - {item.key} | riga SPA originale {item.spa_line_no} | {where} | ENG: {eng_display} | {raw}"
                    )

        if self.disabled_keys_skipped:
            parts.append(thin)
            parts.append("ℹ Key extra sotto #AGOT Disabled nell'ENG: non eliminate qui; devono risultare nel blocco #start AGOT Disabled dello SPA:")
            grouped_disabled: dict[Path, list[ExtraTranslationKey]] = defaultdict(list)
            for item in self.disabled_keys_skipped:
                grouped_disabled[item.spa_file].append(item)

            for spa_file in sorted(grouped_disabled, key=lambda p: str(p).lower()):
                parts.append(thin)
                parts.append(str(spa_file))
                for item in sorted(grouped_disabled[spa_file], key=lambda x: (x.spa_line_no, x.key)):
                    raw = item.raw_line.strip()
                    if len(raw) > 220:
                        raw = raw[:217] + "..."
                    parts.append(f"   - {item.key} | riga SPA {item.spa_line_no} | {raw}")

        return "\n".join(parts)


@dataclass(frozen=True, slots=True)
class AgotDisabledKey:
    key: str
    eng_file: Path
    eng_line_no: int
    marker_line_no: int
    raw_commented_line: str


@dataclass(frozen=True, slots=True)
class DisabledKeyMoved:
    key: str
    spa_file: Path
    original_line_no: int
    inserted_after_line_no: int
    raw_line: str


@dataclass(frozen=True, slots=True)
class DisabledCommentRemoved:
    key: str
    spa_file: Path
    original_line_no: int
    raw_line: str


@dataclass(frozen=True, slots=True)
class DisabledKeyInsertedFromEng:
    key: str
    spa_file: Path
    eng_file: Path
    eng_line_no: int
    marker_line_no: int
    inserted_after_line_no: int | None
    raw_line: str


@dataclass(frozen=True, slots=True)
class DisabledKeyMissingInSpa:
    key: str
    eng_file: Path
    eng_line_no: int
    marker_line_no: int
    spa_file: Path
    reason: str


@dataclass(frozen=True, slots=True)
class DisabledKeyPossiblyReactivated:
    key: str
    spa_file: Path
    spa_line_no: int
    eng_file: Path | None
    reason: str
    raw_line: str


@dataclass(slots=True)
class AgotDisabledSyncReport:
    eng_root: Path
    spa_root: Path
    eng_files_scanned: int = 0
    markers_found: int = 0
    disabled_keys_found: int = 0
    files_changed: int = 0
    moved_keys: list[DisabledKeyMoved] = field(default_factory=list)
    disabled_comments_removed: list[DisabledCommentRemoved] = field(default_factory=list)
    inserted_from_eng: list[DisabledKeyInsertedFromEng] = field(default_factory=list)
    already_disabled: list[str] = field(default_factory=list)
    missing_in_spa: list[DisabledKeyMissingInSpa] = field(default_factory=list)
    possibly_reactivated: list[DisabledKeyPossiblyReactivated] = field(default_factory=list)
    missing_spanish_files: list[str] = field(default_factory=list)
    marker_without_disabled_keys: list[str] = field(default_factory=list)
    config_errors: list[str] = field(default_factory=list)

    def has_findings(self) -> bool:
        return any(
            (
                self.config_errors,
                self.moved_keys,
                self.disabled_comments_removed,
                self.inserted_from_eng,
                self.already_disabled,
                self.missing_in_spa,
                self.possibly_reactivated,
                self.missing_spanish_files,
                self.marker_without_disabled_keys,
            )
        )

    def to_text(self) -> str:
        thin = "─" * 120
        parts: list[str] = [
            "FIX #AGOT Disabled - key disattivate dall'inglese e commentate nello SPA",
            f"ENG root: {self.eng_root}",
            f"SPA root: {self.spa_root}",
            f"File ENG scansionati: {self.eng_files_scanned}",
            f"Marker #AGOT Disabled trovati: {self.markers_found}",
            f"Key disabilitate trovate in ENG: {self.disabled_keys_found}",
            f"File SPA modificati: {self.files_changed}",
            f"Key disabled mancanti nello SPA e inserite commentate dall'ENG: {len(self.inserted_from_eng)}",
            f"Righe commentate disabled rimosse da blocchi AGOT non-disabled: {len(self.disabled_comments_removed)}",
            f"Key nel blocco Disabled SPA non più disabled nell'ENG corrente: {len(self.possibly_reactivated)}",
        ]

        if self.config_errors:
            parts.append("❌ Errori configurazione:")
            parts.extend(f"   - {err}" for err in self.config_errors)
            return "\n".join(parts)

        if not self.has_findings():
            parts.append("✅ Nessuna key #AGOT Disabled da sistemare nello SPA.")
            return "\n".join(parts)

        if self.moved_keys:
            parts.append(thin)
            parts.append("✅ Key/righe trovate nello SPA fuori dal blocco Disabled, rimosse dalla posizione originale e reinserite commentate nel blocco Disabled:")
            grouped: dict[Path, list[DisabledKeyMoved]] = defaultdict(list)
            for item in self.moved_keys:
                grouped[item.spa_file].append(item)

            for spa_file in sorted(grouped, key=lambda p: str(p).lower()):
                parts.append(thin)
                parts.append(str(spa_file))
                for item in sorted(grouped[spa_file], key=lambda x: (x.original_line_no, x.key)):
                    raw = item.raw_line.strip()
                    if len(raw) > 220:
                        raw = raw[:217] + "..."
                    parts.append(
                        f"   - {item.key} | rimossa riga {item.original_line_no} | "
                        f"inserita nel blocco Disabled dopo riga {item.inserted_after_line_no} | {raw}"
                    )

        if self.inserted_from_eng:
            parts.append(thin)
            parts.append("✅ Key #AGOT Disabled assenti nello SPA: inserite commentate nel blocco Disabled usando la riga originale ENG:")
            grouped_from_eng: dict[Path, list[DisabledKeyInsertedFromEng]] = defaultdict(list)
            for item in self.inserted_from_eng:
                grouped_from_eng[item.spa_file].append(item)

            for spa_file in sorted(grouped_from_eng, key=lambda p: str(p).lower()):
                parts.append(thin)
                parts.append(str(spa_file))
                for item in sorted(grouped_from_eng[spa_file], key=lambda x: (x.eng_line_no, x.key)):
                    raw = item.raw_line.strip()
                    if len(raw) > 220:
                        raw = raw[:217] + "..."
                    parts.append(
                        f"   - {item.key} | ENG riga {item.eng_line_no} "
                        f"(marker riga {item.marker_line_no}) | "
                        f"inserita nel blocco Disabled dopo riga {item.inserted_after_line_no} | {raw}"
                    )

        if self.disabled_comments_removed:
            parts.append(thin)
            parts.append("✅ Righe già commentate ma finite fuori dal blocco Disabled: rimosse dal blocco AGOT normale e lasciate solo in AGOT Disabled:")
            grouped_comments: dict[Path, list[DisabledCommentRemoved]] = defaultdict(list)
            for item in self.disabled_comments_removed:
                grouped_comments[item.spa_file].append(item)

            for spa_file in sorted(grouped_comments, key=lambda p: str(p).lower()):
                parts.append(thin)
                parts.append(str(spa_file))
                for item in sorted(grouped_comments[spa_file], key=lambda x: (x.original_line_no, x.key)):
                    raw = item.raw_line.strip()
                    if len(raw) > 220:
                        raw = raw[:217] + "..."
                    parts.append(f"   - {item.key} | rimossa riga commentata {item.original_line_no} | {raw}")

        if self.already_disabled:
            parts.append(thin)
            parts.append("ℹ Key già presenti nel blocco Disabled SPA, ma con occorrenze extra rimosse fuori dal blocco:")
            parts.extend(f"   - {row}" for row in self.already_disabled)

        if self.possibly_reactivated:
            parts.append(thin)
            parts.append("⚠ Key nel blocco Disabled SPA che nell'ENG corrente NON risultano più #AGOT Disabled:")
            grouped_reactivated: dict[Path, list[DisabledKeyPossiblyReactivated]] = defaultdict(list)
            for item in self.possibly_reactivated:
                grouped_reactivated[item.spa_file].append(item)

            for spa_file in sorted(grouped_reactivated, key=lambda p: str(p).lower()):
                parts.append(thin)
                parts.append(str(spa_file))
                for item in sorted(grouped_reactivated[spa_file], key=lambda x: (x.spa_line_no, x.key)):
                    raw = item.raw_line.strip()
                    if len(raw) > 220:
                        raw = raw[:217] + "..."
                    eng_display = str(item.eng_file) if item.eng_file is not None else "ENG corrispondente non trovato"
                    parts.append(
                        f"   - {item.key} | riga SPA disabled {item.spa_line_no} | "
                        f"ENG: {eng_display} | {item.reason} | {raw}"
                    )

        if self.missing_spanish_files:
            parts.append(thin)
            parts.append("⚠ File SPA mancanti per marker #AGOT Disabled ENG:")
            parts.extend(f"   - {row}" for row in self.missing_spanish_files)

        if self.missing_in_spa:
            parts.append(thin)
            parts.append("⚠ Key #AGOT Disabled trovate nell'ENG ma non trovate attive nello SPA:")
            for item in sorted(self.missing_in_spa, key=lambda x: (str(x.spa_file).lower(), x.eng_line_no, x.key)):
                parts.append(
                    f"   - {item.key} | ENG riga {item.eng_line_no} "
                    f"(marker riga {item.marker_line_no}) | SPA: {item.spa_file} | {item.reason}"
                )

        if self.marker_without_disabled_keys:
            parts.append(thin)
            parts.append("⚠ Marker #AGOT Disabled senza key commentate subito sotto:")
            parts.extend(f"   - {row}" for row in self.marker_without_disabled_keys)

        return "\n".join(parts)


@dataclass(slots=True)
class GlobalReport:
    root: Path
    files_scanned: int = 0
    files_changed: int = 0
    file_reports: list[FileReport] = field(default_factory=list)
    duplicate_keys_across_files: dict[str, list[str]] = field(default_factory=dict)
    agot_replace_audit: AgotReplaceAuditReport | None = None
    agot_disabled_sync: AgotDisabledSyncReport | None = None
    extra_translation_keys_audit: ExtraTranslationKeysAuditReport | None = None

    def add(self, file_report: FileReport) -> None:
        if file_report.changed:
            self.files_changed += 1
        if file_report.has_findings():
            self.file_reports.append(file_report)

    def to_text(self) -> str:
        sep = "═" * 120
        thin = "─" * 120

        parts: list[str] = [
            sep,
            "AGOT / CK3 localization general cleanup report",
            f"Root controllata: {self.root}",
            f"File scansionati: {self.files_scanned}",
            f"File modificati: {self.files_changed}",
            f"Backup: {'SÌ -> ' + str(BACKUP_ROOT) if CREATE_BACKUP and self.files_changed else 'NO'}",
            sep,
        ]

        duplicate_reports = [fr for fr in self.file_reports if fr.duplicate_keys_removed]
        other_reports = [
            fr
            for fr in self.file_reports
            if (
                fr.decode_error
                or not fr.had_utf8_bom
                or fr.escaped_quotes_fixed
                or fr.missing_final_quote
                or fr.strange_chars
                or fr.escaped_single_quotes
                or fr.code_fences
            )
        ]

        nothing_found = (
            not duplicate_reports
            and not other_reports
            and not self.duplicate_keys_across_files
            and (self.agot_replace_audit is None or not self.agot_replace_audit.has_findings())
            and (self.agot_disabled_sync is None or not self.agot_disabled_sync.has_findings())
            and (
                self.extra_translation_keys_audit is None
                or not self.extra_translation_keys_audit.has_findings()
            )
        )

        if nothing_found:
            parts.append("Nessuna anomalia trovata nella pulizia generale.")

        # 1) Prima SOLO eliminazioni duplicate, così non si mischiano con gli altri controlli.
        parts.append(sep)
        parts.append("1) DUPLICATI RIMOSSI NELLO STESSO FILE")
        if not duplicate_reports:
            parts.append("   —")
        else:
            for fr in sorted(duplicate_reports, key=lambda item: str(item.path).lower()):
                parts.append(thin)
                parts.append(str(fr.path))
                parts.extend(f"  ✅ {row}" for row in fr.duplicate_keys_removed)

        # 2) Poi blocco unico per caratteri strani e tutte le altre segnalazioni locali.
        parts.append(sep)
        parts.append("2) CARATTERI STRANI / SOSPETTI E ALTRI CONTROLLI LOCALI")
        if not other_reports:
            parts.append("   —")
        else:
            for fr in sorted(other_reports, key=lambda item: str(item.path).lower()):
                parts.append(thin)
                parts.append(str(fr.path))

                if fr.decode_error:
                    parts.append(f"  ❌ Decode error UTF-8: {fr.decode_error}")
                    continue

                if not fr.had_utf8_bom:
                    parts.append("  ⚠ File senza UTF-8 BOM")

                if fr.escaped_quotes_fixed:
                    lines = ", ".join(str(x) for x in fr.escaped_quotes_fixed)
                    parts.append(f"  ✅ Sostituito {ESCAPED_QUOTE_FROM} -> {ESCAPED_QUOTE_TO} alle righe: {lines}")

                if fr.missing_final_quote:
                    parts.append("  ⚠ Righe key che NON finiscono con doppia virgoletta:")
                    parts.extend(f"     - {row}" for row in fr.missing_final_quote)

                if fr.strange_chars:
                    parts.append("  ⚠ Caratteri strani / sospetti:")
                    parts.extend(f"     - {row}" for row in fr.strange_chars)

                if fr.escaped_single_quotes:
                    parts.append(r"  ⚠ Sequenze \' trovate:")
                    parts.extend(f"     - {row}" for row in fr.escaped_single_quotes)

                if fr.code_fences:
                    parts.append("  ⚠ Sequenze ``` trovate:")
                    parts.extend(f"     - {row}" for row in fr.code_fences)

        if self.agot_replace_audit is not None:
            parts.append(sep)
            parts.append("3) CONTROLLO REPLACE AGOT - MARKER #AGOT Added / #AGOT Modified")
            parts.append(self.agot_replace_audit.to_text())

        if self.agot_disabled_sync is not None:
            parts.append(sep)
            parts.append("4) FIX #AGOT Disabled - KEY DISATTIVATE COMMENTATE NELLA TRADUZIONE")
            parts.append(self.agot_disabled_sync.to_text())

        if self.extra_translation_keys_audit is not None:
            parts.append(sep)
            parts.append("5) FIX KEY EXTRA NELLA TRADUZIONE VS INGLESE AGOT")
            parts.append(self.extra_translation_keys_audit.to_text())

        if self.duplicate_keys_across_files:
            parts.append(sep)
            parts.append("6) KEY DUPLICATE TRA FILE DIVERSI - SOLO REPORT, NON TOCCATE")
            for key, files in sorted(self.duplicate_keys_across_files.items()):
                parts.append(f"  {key}:")
                parts.extend(f"    - {file_name}" for file_name in files)

        parts.append(sep)
        return "\n".join(parts)


# =============================================================================
# AUDIT REPLACE AGOT
# =============================================================================
class AgotReplaceBlockAuditor:
    def __init__(self, eng_root: Path, spa_root: Path) -> None:
        self.eng_root = eng_root.expanduser().resolve()
        self.spa_root = spa_root.expanduser().resolve()
        self.report = AgotReplaceAuditReport(eng_root=self.eng_root, spa_root=self.spa_root)

    def run(self) -> AgotReplaceAuditReport:
        if not self.eng_root.is_dir():
            self.report.config_errors.append(f"ENG_REPLACE_ROOT non esiste o non è una cartella: {self.eng_root}")
            return self.report

        if not self.spa_root.is_dir():
            self.report.config_errors.append(f"SPA_REPLACE_ROOT non esiste o non è una cartella: {self.spa_root}")
            return self.report

        eng_files = sorted(self.eng_root.rglob("*_l_english.yml"))
        self.report.eng_files_scanned = len(eng_files)

        required_by_spa_file: DefaultDict[Path, list[AgotRequiredKey]] = defaultdict(list)

        for eng_file in eng_files:
            required_keys, marker_count, marker_warnings = self._extract_required_keys_from_eng(eng_file)
            self.report.markers_found += marker_count
            self.report.marker_without_active_keys.extend(marker_warnings)

            if not required_keys:
                continue

            rel_eng = eng_file.relative_to(self.eng_root)
            rel_spa = self._eng_rel_to_spa_rel(rel_eng)
            spa_file = self.spa_root / rel_spa
            required_by_spa_file[spa_file].extend(required_keys)

        self.report.required_keys_found = sum(len(items) for items in required_by_spa_file.values())

        for spa_file, required_items in sorted(required_by_spa_file.items(), key=lambda item: str(item[0]).lower()):
            spa_info = self._parse_spanish_agot_blocks(spa_file)

            if not spa_info.exists:
                rel_display = self._safe_relative_display(spa_file, self.spa_root)
                self.report.missing_spanish_files.append(str(rel_display))
                for item in required_items:
                    self.report.missing_keys.append(
                        MissingAgotBlockKey(
                            key=item.key,
                            marker=item.marker,
                            eng_file=item.eng_file,
                            eng_line_no=item.eng_line_no,
                            marker_line_no=item.marker_line_no,
                            spa_file=spa_file,
                            reason="file SPA corrispondente mancante",
                        )
                    )
                continue

            if spa_info.decode_error:
                for item in required_items:
                    self.report.missing_keys.append(
                        MissingAgotBlockKey(
                            key=item.key,
                            marker=item.marker,
                            eng_file=item.eng_file,
                            eng_line_no=item.eng_line_no,
                            marker_line_no=item.marker_line_no,
                            spa_file=spa_file,
                            reason=f"impossibile leggere SPA in UTF-8: {spa_info.decode_error}",
                        )
                    )
                continue

            for item in required_items:
                if item.key in spa_info.inside_keys:
                    continue

                reason = "manca dentro il blocco #start/#end AGOT"
                if not spa_info.has_agot_block:
                    reason = "il file SPA non contiene nessun blocco #start/#end AGOT"

                self.report.missing_keys.append(
                    MissingAgotBlockKey(
                        key=item.key,
                        marker=item.marker,
                        eng_file=item.eng_file,
                        eng_line_no=item.eng_line_no,
                        marker_line_no=item.marker_line_no,
                        spa_file=spa_file,
                        reason=reason,
                        outside_lines=tuple(spa_info.outside_keys.get(item.key, [])),
                    )
                )

        return self.report

    def _extract_required_keys_from_eng(self, eng_file: Path) -> tuple[list[AgotRequiredKey], int, list[str]]:
        text = self._safe_read_text(eng_file)
        if text is None:
            return [], 0, [f"{eng_file}: impossibile leggere il file ENG in UTF-8"]

        lines = text.splitlines()
        required: list[AgotRequiredKey] = []
        marker_count = 0
        warnings: list[str] = []

        i = 0
        while i < len(lines):
            line = lines[i]
            marker = self._agot_marker_type(line)
            if marker is None:
                i += 1
                continue

            marker_count += 1
            marker_line_no = i + 1

            if marker == "#AGOT Modified":
                found, next_index = self._collect_modified_keys(
                    eng_file=eng_file,
                    lines=lines,
                    start_index=i,
                    marker=marker,
                    marker_line_no=marker_line_no,
                )
            else:
                found, next_index = self._collect_added_keys(
                    eng_file=eng_file,
                    lines=lines,
                    start_index=i,
                    marker=marker,
                    marker_line_no=marker_line_no,
                )

            if not found:
                warnings.append(f"{eng_file}: riga {marker_line_no}: {marker}")

            required.extend(found)
            i = max(next_index, i + 1)

        return required, marker_count, warnings

    def _collect_modified_keys(
        self,
        *,
        eng_file: Path,
        lines: Sequence[str],
        start_index: int,
        marker: str,
        marker_line_no: int,
    ) -> tuple[list[AgotRequiredKey], int]:
        """
        Per #AGOT Modified usa una logica conservativa:

        1) Se subito sotto al marker ci sono vecchie key commentate (#KEY:...),
           allora prende le key attive successive in numero equivalente.
           Serve per i blocchi AGOT classici dove prima commentano le righe vanilla
           e poi mettono sotto le righe modificate.

        2) Se invece non ci sono vecchie key commentate e sotto al marker c'è
           direttamente una key attiva, prende SOLO quella singola riga.
           Questo evita il falso positivo dove il programma inglobava anche righe
           successive non marcate.
        """
        required: list[AgotRequiredKey] = []
        old_commented_keys = 0
        j = start_index + 1

        # 1) Eventuali vecchie righe commentate, tipiche di alcuni #AGOT Modified.
        while j < len(lines):
            current = lines[j]
            if self._is_any_agot_marker(current):
                return required, j

            stripped = current.strip()
            if not stripped:
                # Lasciamo passare eventuale riga vuota prima delle key attive.
                j += 1
                continue

            if self._extract_commented_key(current) is not None:
                old_commented_keys += 1
                j += 1
                continue

            break

        # 2) Se non c'erano vecchie righe commentate, Modified vale come marker puntuale:
        #    prende SOLO la prima key attiva utile sotto il marker.
        if old_commented_keys == 0 and AGOT_MODIFIED_SINGLE_ACTIVE_WITHOUT_OLD_COMMENT:
            while j < len(lines):
                current = lines[j]
                if self._is_any_agot_marker(current):
                    return [], j

                stripped = current.strip()
                if not stripped:
                    j += 1
                    continue

                key = self._extract_active_key(current)
                if key is None:
                    # Commenti generici prima della key: li saltiamo.
                    # Altro contenuto interrompe.
                    if stripped.startswith("#"):
                        j += 1
                        continue
                    return [], j + 1

                return [
                    AgotRequiredKey(
                        key=key,
                        eng_file=eng_file,
                        eng_line_no=j + 1,
                        marker=marker,
                        marker_line_no=marker_line_no,
                        raw_line=current,
                    )
                ], j + 1

            return [], j

        # 3) Caso con vecchie righe commentate: prende al massimo N key attive,
        #    dove N = numero di vecchie key commentate.
        active_seen = 0
        while j < len(lines):
            current = lines[j]
            if self._is_any_agot_marker(current):
                break

            stripped = current.strip()
            if not stripped:
                if active_seen:
                    j += 1
                    break
                j += 1
                continue

            key = self._extract_active_key(current)
            if key is None:
                if active_seen:
                    break
                # Se è un commento generico prima delle active, lo saltiamo; altro interrompe.
                if stripped.startswith("#"):
                    j += 1
                    continue
                break

            required.append(
                AgotRequiredKey(
                    key=key,
                    eng_file=eng_file,
                    eng_line_no=j + 1,
                    marker=marker,
                    marker_line_no=marker_line_no,
                    raw_line=current,
                )
            )
            active_seen += 1
            j += 1

            if active_seen >= old_commented_keys:
                break

        return required, j

    def _collect_added_keys(
        self,
        *,
        eng_file: Path,
        lines: Sequence[str],
        start_index: int,
        marker: str,
        marker_line_no: int,
    ) -> tuple[list[AgotRequiredKey], int]:
        """
        Per #AGOT Added prende SOLO la riga immediatamente sotto il marker.
        Non ingloba blocchi di key consecutive, perché in AGOT Added il marker
        normalmente documenta la singola riga aggiunta subito sotto.
        """
        j = start_index + 1
        if j >= len(lines):
            return [], j

        current = lines[j]
        if self._is_any_agot_marker(current):
            return [], j

        key = self._extract_active_key(current)
        if key is None:
            return [], j + 1

        return [
            AgotRequiredKey(
                key=key,
                eng_file=eng_file,
                eng_line_no=j + 1,
                marker=marker,
                marker_line_no=marker_line_no,
                raw_line=current,
            )
        ], j + 1

    def _parse_spanish_agot_blocks(self, spa_file: Path) -> SpanishAgotBlockInfo:
        if not spa_file.exists():
            return SpanishAgotBlockInfo(path=spa_file, exists=False)

        raw_bytes = spa_file.read_bytes()
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            return SpanishAgotBlockInfo(
                path=spa_file,
                exists=True,
                decode_error=f"{exc.reason} alla posizione byte {exc.start}",
            )

        info = SpanishAgotBlockInfo(path=spa_file, exists=True)
        in_agot_block = False

        for line_no, line in enumerate(text.splitlines(), start=1):
            stripped_lower = line.strip().lower()

            if self._is_agot_start(stripped_lower):
                in_agot_block = True
                info.has_agot_block = True

            key = self._extract_active_key(line)
            if key is not None:
                target = info.inside_keys if in_agot_block else info.outside_keys
                target.setdefault(key, []).append(line_no)

            if self._is_agot_end(stripped_lower):
                in_agot_block = False

        return info

    @staticmethod
    def _safe_read_text(path: Path) -> str | None:
        try:
            return path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            return None

    @staticmethod
    def _eng_rel_to_spa_rel(rel_eng: Path) -> Path:
        name = rel_eng.name
        if name.endswith("_l_english.yml"):
            return rel_eng.with_name(name[: -len("_l_english.yml")] + "_l_spanish.yml")
        return rel_eng

    @staticmethod
    def _agot_marker_type(line: str) -> str | None:
        stripped = line.strip().lower()
        if not stripped.startswith("#agot"):
            return None
        if "added" in stripped:
            return "#AGOT Added"
        if "modified" in stripped:
            return "#AGOT Modified"
        return None

    @staticmethod
    def _is_any_agot_marker(line: str) -> bool:
        """Boundary per i parser #AGOT Added/Modified: qualunque marker #AGOT interrompe il blocco corrente."""
        return line.strip().lower().startswith("#agot")

    @staticmethod
    def _extract_active_key(line: str) -> str | None:
        if AgotGeneralCleaner._should_skip_line(line):
            return None

        match = KEY_RE.match(line)
        if not match:
            return None

        key = match.group(1).strip()
        if not key or key.startswith("-"):
            return None
        if key.lower().startswith("l_") and HEADER_RE.match(line):
            return None

        return key

    @staticmethod
    def _extract_commented_key(line: str) -> str | None:
        match = COMMENTED_KEY_RE.match(line)
        if not match:
            return None
        key = match.group(1).strip()
        return key or None

    @staticmethod
    def _is_agot_start(stripped_lower_line: str) -> bool:
        return stripped_lower_line.startswith("#start") and "agot" in stripped_lower_line

    @staticmethod
    def _is_agot_end(stripped_lower_line: str) -> bool:
        return stripped_lower_line.startswith("#end") and "agot" in stripped_lower_line

    @staticmethod
    def _safe_relative_display(path: Path, root: Path) -> Path:
        try:
            return path.relative_to(root)
        except ValueError:
            return path


# =============================================================================
# FIX #AGOT Disabled
# =============================================================================
class AgotDisabledSynchronizer:
    def __init__(self, eng_root: Path, spa_root: Path) -> None:
        self.eng_root = eng_root.expanduser().resolve()
        self.spa_root = spa_root.expanduser().resolve()
        self.report = AgotDisabledSyncReport(
            eng_root=self.eng_root,
            spa_root=self.spa_root,
        )

    def run(self) -> AgotDisabledSyncReport:
        if not self.eng_root.is_dir():
            self.report.config_errors.append(f"ENG_DISABLED_ROOT non esiste o non è una cartella: {self.eng_root}")
            return self.report

        if not self.spa_root.is_dir():
            self.report.config_errors.append(f"SPA_DISABLED_ROOT non esiste o non è una cartella: {self.spa_root}")
            return self.report

        eng_files = sorted(self.eng_root.rglob("*_l_english.yml"))
        self.report.eng_files_scanned = len(eng_files)

        disabled_by_spa: DefaultDict[Path, list[AgotDisabledKey]] = defaultdict(list)

        for eng_file in eng_files:
            disabled_keys, marker_count, warnings = self._extract_disabled_keys_from_eng(eng_file)
            self.report.markers_found += marker_count
            self.report.marker_without_disabled_keys.extend(warnings)

            if not disabled_keys:
                continue

            rel_eng = eng_file.relative_to(self.eng_root)
            rel_spa = self._eng_rel_to_spa_rel(rel_eng)
            if rel_spa is None:
                for item in disabled_keys:
                    self.report.missing_in_spa.append(
                        DisabledKeyMissingInSpa(
                            key=item.key,
                            eng_file=item.eng_file,
                            eng_line_no=item.eng_line_no,
                            marker_line_no=item.marker_line_no,
                            spa_file=self.spa_root / rel_eng,
                            reason="impossibile mappare il percorso ENG verso SPA",
                        )
                    )
                continue

            disabled_by_spa[self.spa_root / rel_spa].extend(disabled_keys)

        self.report.disabled_keys_found = sum(len(items) for items in disabled_by_spa.values())

        for spa_file, disabled_items in sorted(disabled_by_spa.items(), key=lambda item: str(item[0]).lower()):
            self._sync_one_spa_file(spa_file, disabled_items)

        if RUN_DISABLED_REACTIVATED_AUDIT:
            current_disabled_by_spa = {
                spa_file: set(item.key for item in items)
                for spa_file, items in disabled_by_spa.items()
            }
            self._audit_disabled_block_keys_not_disabled_anymore(current_disabled_by_spa)

        return self.report

    def _extract_disabled_keys_from_eng(self, eng_file: Path) -> tuple[list[AgotDisabledKey], int, list[str]]:
        try:
            text = eng_file.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            return [], 0, [f"{eng_file}: impossibile leggere ENG in UTF-8: {exc}"]

        lines = text.splitlines()
        out: list[AgotDisabledKey] = []
        warnings: list[str] = []
        marker_count = 0

        i = 0
        while i < len(lines):
            line = lines[i]
            if not self._is_agot_disabled_marker(line):
                i += 1
                continue

            marker_count += 1
            marker_line_no = i + 1
            j = i + 1

            commented_items: list[AgotDisabledKey] = []
            active_keys_in_marker: set[str] = set()
            saw_any_localization_line = False

            while j < len(lines):
                current = lines[j]

                # Fine del blocco #AGOT Disabled corrente.
                if self._is_any_agot_marker(current):
                    break

                stripped = current.strip()

                if not stripped:
                    j += 1
                    continue

                commented_key = self._extract_commented_key(current)
                if commented_key is not None:
                    commented_items.append(
                        AgotDisabledKey(
                            key=commented_key,
                            eng_file=eng_file,
                            eng_line_no=j + 1,
                            marker_line_no=marker_line_no,
                            raw_commented_line=current,
                        )
                    )
                    saw_any_localization_line = True
                    j += 1
                    continue

                # Controllo fondamentale:
                # in AGOT spesso il blocco è fatto così:
                #   #AGOT Disabled
                #   # key: "vecchio testo"
                #   key: ""
                #
                # La riga commentata è solo documentazione.
                # La vera disattivazione è la riga ATTIVA vuota.
                # Se la key esiste anche attiva nello stesso marker, NON deve essere
                # spostata/commentata nel blocco #start AGOT Disabled dello SPA:
                # arriverà correttamente dal normale update/merge.
                active_key = AgotGeneralCleaner._extract_key(current)
                if active_key is not None:
                    active_keys_in_marker.add(active_key)
                    saw_any_localization_line = True
                    j += 1
                    continue

                # Commenti generici: li saltiamo.
                if stripped.startswith("#"):
                    j += 1
                    continue

                # Altro contenuto non riconosciuto: interrompe il marker.
                break

            # Tieni solo le key commentate che NON hanno una controparte attiva
            # nello stesso blocco #AGOT Disabled.
            effective_items = [
                item
                for item in commented_items
                if item.key not in active_keys_in_marker
            ]
            out.extend(effective_items)

            if not saw_any_localization_line:
                warnings.append(f"{eng_file}: riga {marker_line_no}: #AGOT Disabled")

            i = max(j, i + 1)

        return out, marker_count, warnings

    def _sync_one_spa_file(self, spa_file: Path, disabled_items: Sequence[AgotDisabledKey]) -> None:
        if not spa_file.exists():
            rel_display = self._safe_relative_display(spa_file, self.spa_root)
            self.report.missing_spanish_files.append(str(rel_display))
            for item in disabled_items:
                self.report.missing_in_spa.append(
                    DisabledKeyMissingInSpa(
                        key=item.key,
                        eng_file=item.eng_file,
                        eng_line_no=item.eng_line_no,
                        marker_line_no=item.marker_line_no,
                        spa_file=spa_file,
                        reason="file SPA corrispondente mancante",
                    )
                )
            return

        raw_bytes = spa_file.read_bytes()
        had_bom = raw_bytes.startswith(codecs.BOM_UTF8)
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            for item in disabled_items:
                self.report.missing_in_spa.append(
                    DisabledKeyMissingInSpa(
                        key=item.key,
                        eng_file=item.eng_file,
                        eng_line_no=item.eng_line_no,
                        marker_line_no=item.marker_line_no,
                        spa_file=spa_file,
                        reason=f"impossibile leggere SPA in UTF-8: {exc.reason} byte {exc.start}",
                    )
                )
            return

        eol = _detect_eol(text)
        lines = text.splitlines(keepends=True)
        if not lines:
            return

        disabled_keys_ordered = list(dict.fromkeys(item.key for item in disabled_items))
        disabled_keys = set(disabled_keys_ordered)

        block_start, block_end, already_commented = self._find_disabled_block(lines)
        occurrences = self._find_disabled_key_occurrences_outside_disabled_block(
            lines=lines,
            wanted_keys=disabled_keys,
            disabled_block_start=block_start,
            disabled_block_end=block_end,
        )

        indexes_to_remove: set[int] = set()
        comments_to_insert: list[str] = []
        first_insert_source_by_key: dict[str, tuple[int, str, str]] = {}
        inserted_from_eng_by_key: dict[str, AgotDisabledKey] = {}

        for key in disabled_keys_ordered:
            key_occurrences = occurrences.get(key, [])
            active_occurrences = [item for item in key_occurrences if item[3] == "active"]
            commented_wrong_place = [item for item in key_occurrences if item[3] == "commented"]

            if not key_occurrences:
                if key in already_commented:
                    # Caso OK e già sistemato: non lo logghiamo, altrimenti il report diventa solo rumore.
                    continue

                first_item = next(item for item in disabled_items if item.key == key)
                # Se l'ENG marca la key come #AGOT Disabled ma nello SPA non esiste più,
                # la inseriamo comunque commentata nel blocco Disabled usando la riga originale ENG.
                # Così resta traccia chiara della disattivazione senza rendere attiva la key.
                comments_to_insert.append(self._comment_localization_line(first_item.raw_commented_line, eol))
                inserted_from_eng_by_key[key] = first_item
                continue

            indexes_to_remove.update(idx for idx, _, _, _ in key_occurrences)

            for _, line_no, raw_line, kind in commented_wrong_place:
                self.report.disabled_comments_removed.append(
                    DisabledCommentRemoved(
                        key=key,
                        spa_file=spa_file,
                        original_line_no=line_no,
                        raw_line=raw_line.rstrip("\r\n"),
                    )
                )

            # Fonte da inserire nel blocco Disabled: preferiamo la riga attiva tradotta.
            # Se esiste solo una riga già commentata finita nel blocco AGOT normale,
            # la normalizziamo e la spostiamo comunque nel blocco Disabled.
            source_occurrence = active_occurrences[0] if active_occurrences else key_occurrences[0]
            source_idx, source_line_no, source_raw, source_kind = source_occurrence
            first_insert_source_by_key[key] = (source_line_no, source_raw.rstrip("\r\n"), source_kind)

            if key in already_commented:
                detail_active = ", ".join(str(line_no) for _, line_no, _, _ in active_occurrences)
                detail_commented = ", ".join(str(line_no) for _, line_no, _, _ in commented_wrong_place)
                details: list[str] = []
                if detail_active:
                    details.append(f"attive rimosse: {detail_active}")
                if detail_commented:
                    details.append(f"commentate fuori Disabled rimosse: {detail_commented}")
                if details:
                    suffix = "; " + "; ".join(details)
                    self.report.already_disabled.append(f"{key} | {spa_file} | già nel blocco Disabled{suffix}")
                continue

            comments_to_insert.append(self._comment_localization_line(source_raw, eol))

        if not indexes_to_remove and not comments_to_insert:
            return

        original_lines = lines
        lines_without_removed = [line for idx, line in enumerate(original_lines) if idx not in indexes_to_remove]

        # Ricontrolla il blocco dopo le rimozioni: se era sotto righe eliminate, gli indici cambiano.
        new_block_start, new_block_end, _ = self._find_disabled_block(lines_without_removed)

        inserted_after_line_no: int | None = None
        if comments_to_insert:
            if new_block_start is not None and new_block_end is not None:
                insert_at = new_block_end
                inserted_after_line_no = new_block_end
                lines_without_removed[insert_at:insert_at] = comments_to_insert
            else:
                insert_at = self._disabled_block_insert_index(lines_without_removed)
                inserted_after_line_no = insert_at
                block_lines = [
                    self._line_with_eol(DISABLED_BLOCK_START, eol),
                    *comments_to_insert,
                    self._line_with_eol(DISABLED_BLOCK_END, eol),
                    self._line_with_eol("", eol),
                ]
                if insert_at > 0 and lines_without_removed[insert_at - 1].strip():
                    block_lines.insert(0, self._line_with_eol("", eol))
                lines_without_removed[insert_at:insert_at] = block_lines

            for key in disabled_keys_ordered:
                if key in inserted_from_eng_by_key:
                    item = inserted_from_eng_by_key[key]
                    self.report.inserted_from_eng.append(
                        DisabledKeyInsertedFromEng(
                            key=key,
                            spa_file=spa_file,
                            eng_file=item.eng_file,
                            eng_line_no=item.eng_line_no,
                            marker_line_no=item.marker_line_no,
                            inserted_after_line_no=inserted_after_line_no,
                            raw_line=item.raw_commented_line.rstrip("\r\n"),
                        )
                    )
                    continue

                if key not in first_insert_source_by_key or key in already_commented:
                    continue
                line_no, raw, source_kind = first_insert_source_by_key[key]
                self.report.moved_keys.append(
                    DisabledKeyMoved(
                        key=key,
                        spa_file=spa_file,
                        original_line_no=line_no,
                        inserted_after_line_no=inserted_after_line_no,
                        raw_line=raw,
                    )
                )

        new_text = "".join(lines_without_removed)
        if new_text != text:
            self._backup_before_write(spa_file)
            self._write_text(spa_file, new_text, had_bom=had_bom)
            self.report.files_changed += 1

    def _audit_disabled_block_keys_not_disabled_anymore(
        self,
        current_disabled_by_spa: dict[Path, set[str]],
    ) -> None:
        """
        Controllo futuro/di sicurezza:
        se una key è rimasta nel blocco #start/#end AGOT Disabled dello SPA,
        ma nell'ENG corrente non è più marcata come #AGOT Disabled, la segnala.

        Non modifica nulla: nel caso AGOT abbia riattivato la key, conviene prima
        vederla nel report e poi decidere se reinserirla attiva nella traduzione.
        """
        spa_files = sorted(self.spa_root.rglob("*_l_spanish.yml"))

        for spa_file in spa_files:
            try:
                raw_bytes = spa_file.read_bytes()
                text = raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                continue

            lines = text.splitlines(keepends=True)
            disabled_block_keys = self._find_disabled_block_keys_with_lines(lines)
            if not disabled_block_keys:
                continue

            current_disabled_keys = current_disabled_by_spa.get(spa_file, set())
            eng_file = self._spa_file_to_eng_file(spa_file)
            eng_active_keys: set[str] = set()

            if eng_file is not None and eng_file.exists():
                eng_active_keys = self._read_active_eng_keys(eng_file)

            for key, line_no, raw_line in disabled_block_keys:
                if key in current_disabled_keys:
                    continue

                if eng_file is None:
                    reason = "impossibile mappare il file SPA verso ENG; key non verificabile"
                elif not eng_file.exists():
                    reason = "file ENG corrispondente mancante; key non verificabile"
                elif key in eng_active_keys:
                    reason = "probabile RIATTIVATA: la key esiste attiva nell'ENG e non è più sotto #AGOT Disabled"
                else:
                    reason = "non più sotto #AGOT Disabled nell'ENG corrente; però non trovata attiva nel file ENG corrispondente"

                self.report.possibly_reactivated.append(
                    DisabledKeyPossiblyReactivated(
                        key=key,
                        spa_file=spa_file,
                        spa_line_no=line_no,
                        eng_file=eng_file if eng_file is not None else None,
                        reason=reason,
                        raw_line=raw_line.rstrip("\r\n"),
                    )
                )

    @staticmethod
    def _find_disabled_block_keys_with_lines(lines: Sequence[str]) -> list[tuple[str, int, str]]:
        out: list[tuple[str, int, str]] = []
        in_block = False

        for idx, raw_line in enumerate(lines):
            stripped = raw_line.strip().lower()

            if stripped == DISABLED_BLOCK_START.lower():
                in_block = True
                continue

            if in_block and stripped == DISABLED_BLOCK_END.lower():
                break

            if not in_block:
                continue

            key = AgotDisabledSynchronizer._extract_commented_key(raw_line)
            if key is not None:
                out.append((key, idx + 1, raw_line))

        return out

    def _spa_file_to_eng_file(self, spa_file: Path) -> Path | None:
        try:
            rel_spa = spa_file.relative_to(self.spa_root)
        except ValueError:
            return None

        rel_eng = self._spa_rel_to_eng_rel(rel_spa)
        return self.eng_root / rel_eng if rel_eng is not None else None

    @staticmethod
    def _spa_rel_to_eng_rel(rel_spa: Path) -> Path | None:
        parts = list(rel_spa.parts)
        if not parts:
            return None

        # Nel tuo setup SPA_DISABLED_ROOT punta a ...\localization.
        # Quindi:
        #   spanish\agot\x_l_spanish.yml          -> localization\english\agot\x_l_english.yml
        #   replace\spanish\x_l_spanish.yml      -> replace\english\x_l_english.yml
        if parts[0].lower() == "replace":
            prefix: list[str] = []
        elif parts[0].lower() == "localization":
            prefix = []
        else:
            prefix = ["localization"]

        replaced = False
        for idx, part in enumerate(parts):
            if part.lower() == "spanish":
                parts[idx] = "english"
                replaced = True
                break

        if not replaced:
            return None

        path = Path(*(prefix + parts))
        name = path.name
        if not name.endswith("_l_spanish.yml"):
            return None

        return path.with_name(name[: -len("_l_spanish.yml")] + "_l_english.yml")

    @staticmethod
    def _read_active_eng_keys(eng_file: Path) -> set[str]:
        try:
            text = eng_file.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            return set()

        out: set[str] = set()
        for raw_line in text.splitlines():
            key = AgotGeneralCleaner._extract_key(raw_line.rstrip("\r\n"))
            if key is not None:
                out.add(key)
        return out

    @staticmethod
    def _find_active_occurrences(lines: Sequence[str], wanted_keys: set[str]) -> dict[str, list[tuple[int, int, str]]]:
        out: DefaultDict[str, list[tuple[int, int, str]]] = defaultdict(list)
        for idx, raw_line in enumerate(lines):
            line = raw_line.rstrip("\r\n")
            key = AgotGeneralCleaner._extract_key(line)
            if key in wanted_keys:
                out[key].append((idx, idx + 1, raw_line))
        return dict(out)

    @staticmethod
    def _find_disabled_key_occurrences_outside_disabled_block(
        *,
        lines: Sequence[str],
        wanted_keys: set[str],
        disabled_block_start: int | None,
        disabled_block_end: int | None,
    ) -> dict[str, list[tuple[int, int, str, str]]]:
        """
        Trova le occorrenze SPA di key che l'ENG marca come #AGOT Disabled,
        ma SOLO fuori dal blocco #start/#end AGOT Disabled.

        Ritorna tuple:
            (line_index_0_based, line_no_1_based, raw_line, kind)
        dove kind è "active" oppure "commented".

        Serve per ripulire casi vecchi come:
            #start AGOT modifiche
            # KEY_DISABLED:0 "..."
            #End AGOT modifiche

        In quel caso la riga commentata va rimossa dal blocco modifiche e lasciata
        solo nel blocco #start AGOT Disabled.
        """
        out: DefaultDict[str, list[tuple[int, int, str, str]]] = defaultdict(list)

        for idx, raw_line in enumerate(lines):
            if disabled_block_start is not None and disabled_block_end is not None:
                if disabled_block_start <= idx <= disabled_block_end:
                    continue

            line = raw_line.rstrip("\r\n")
            active_key = AgotGeneralCleaner._extract_key(line)
            if active_key in wanted_keys:
                out[active_key].append((idx, idx + 1, raw_line, "active"))
                continue

            commented_key = AgotDisabledSynchronizer._extract_commented_key(line)
            if commented_key in wanted_keys:
                out[commented_key].append((idx, idx + 1, raw_line, "commented"))

        return dict(out)

    @staticmethod
    def _find_disabled_block(lines: Sequence[str]) -> tuple[int | None, int | None, set[str]]:
        start: int | None = None
        end: int | None = None
        already: set[str] = set()
        in_block = False

        for idx, raw_line in enumerate(lines):
            stripped = raw_line.strip().lower()

            if stripped == DISABLED_BLOCK_START.lower():
                start = idx
                in_block = True
                continue

            if in_block:
                key = AgotDisabledSynchronizer._extract_commented_key(raw_line)
                if key is not None:
                    already.add(key)

            if in_block and stripped == DISABLED_BLOCK_END.lower():
                end = idx
                in_block = False
                break

        if start is None or end is None:
            return None, None, already
        return start, end, already

    @staticmethod
    def _disabled_block_insert_index(lines: Sequence[str]) -> int:
        header_index = 0
        for idx, raw_line in enumerate(lines):
            if HEADER_RE.match(raw_line.rstrip("\r\n")):
                header_index = idx
                break

        in_agot_block = False
        first_agot_end: int | None = None
        for idx, raw_line in enumerate(lines):
            stripped_lower = raw_line.strip().lower()
            if stripped_lower == DISABLED_BLOCK_START.lower():
                continue
            if AgotGeneralCleaner._is_agot_start(stripped_lower) and "disabled" not in stripped_lower:
                in_agot_block = True
            if in_agot_block and AgotGeneralCleaner._is_agot_end(stripped_lower) and "disabled" not in stripped_lower:
                first_agot_end = idx
                break

        if first_agot_end is not None:
            return first_agot_end + 1

        return header_index + 1

    @staticmethod
    def _comment_localization_line(raw_line: str, eol: str) -> str:
        content = raw_line.rstrip("\r\n")
        stripped = content.lstrip()
        indent = content[: len(content) - len(stripped)] or " "

        # Se la riga è già commentata, non creare "# # KEY...".
        # Normalizza a un solo cancelletto nel blocco Disabled.
        if stripped.startswith("#"):
            stripped = stripped[1:].lstrip()

        return f"{indent}# {stripped}{eol}"

    @staticmethod
    def _line_with_eol(text: str, eol: str) -> str:
        return text + eol

    @staticmethod
    def _is_agot_disabled_marker(line: str) -> bool:
        stripped = line.strip().lower()
        return stripped.startswith("#agot") and "disabled" in stripped

    @staticmethod
    def _is_any_agot_marker(line: str) -> bool:
        return line.strip().lower().startswith("#agot")

    @staticmethod
    def _extract_commented_key(line: str) -> str | None:
        match = COMMENTED_KEY_RE.match(line)
        if not match:
            return None
        key = match.group(1).strip()
        return key or None

    @staticmethod
    def _eng_rel_to_spa_rel(rel_eng: Path) -> Path | None:
        parts = list(rel_eng.parts)

        if parts and parts[0].lower() == "localization":
            parts = parts[1:]

        for idx, part in enumerate(parts):
            if part.lower() == "english":
                parts[idx] = "spanish"
                break

        if not parts:
            return None

        path = Path(*parts)
        name = path.name
        if not name.endswith("_l_english.yml"):
            return None

        return path.with_name(name[: -len("_l_english.yml")] + "_l_spanish.yml")

    def _backup_before_write(self, path: Path) -> None:
        if not CREATE_BACKUP:
            return

        try:
            rel = path.relative_to(self.spa_root)
        except ValueError:
            rel = Path(path.name)

        backup_path = BACKUP_ROOT / "agot_disabled_sync" / rel
        backup_path.parent.mkdir(parents=True, exist_ok=True)

        if not backup_path.exists():
            shutil.copy2(path, backup_path)

    @staticmethod
    def _write_text(path: Path, text: str, *, had_bom: bool) -> None:
        if WRITE_CHANGED_FILES_WITH_UTF8_BOM or had_bom:
            path.write_bytes(text.encode("utf-8-sig"))
        else:
            path.write_bytes(text.encode("utf-8"))

    @staticmethod
    def _safe_relative_display(path: Path, root: Path) -> Path:
        try:
            return path.relative_to(root)
        except ValueError:
            return path


# =============================================================================
# FIX EXTRA KEYS SPA VS ENG
# =============================================================================
class ExtraTranslationKeysAuditor:
    def __init__(self, eng_root: Path, spa_root: Path) -> None:
        self.eng_root = eng_root.expanduser().resolve()
        self.spa_root = spa_root.expanduser().resolve()
        self.report = ExtraTranslationKeysAuditReport(
            eng_root=self.eng_root,
            spa_root=self.spa_root,
        )

    def run(self) -> ExtraTranslationKeysAuditReport:
        if not self.eng_root.is_dir():
            self.report.config_errors.append(f"ENG_AGOT_FULL_ROOT non esiste o non è una cartella: {self.eng_root}")
            return self.report

        if not self.spa_root.is_dir():
            self.report.config_errors.append(f"SPA_LOCALIZATION_ROOT non esiste o non è una cartella: {self.spa_root}")
            return self.report

        eng_files = sorted(self.eng_root.rglob("*_l_english.yml"))
        spa_files = sorted(self.spa_root.rglob("*_l_spanish.yml"))

        self.report.eng_files_scanned = len(eng_files)
        self.report.spa_files_scanned = len(spa_files)

        eng_by_spa_rel: DefaultDict[Path, list[Path]] = defaultdict(list)
        eng_keys_by_spa_rel: DefaultDict[Path, set[str]] = defaultdict(set)
        disabled_keys_by_spa_rel: DefaultDict[Path, set[str]] = defaultdict(set)

        for eng_file in eng_files:
            rel_eng = eng_file.relative_to(self.eng_root)
            rel_spa = self._eng_rel_to_spa_rel(rel_eng)
            if rel_spa is None:
                self.report.eng_files_not_mapped.append(str(rel_eng))
                continue

            keys = self._read_key_set(eng_file)
            disabled_keys = self._read_agot_disabled_key_set(eng_file)
            eng_by_spa_rel[rel_spa].append(eng_file)
            eng_keys_by_spa_rel[rel_spa].update(keys)
            disabled_keys_by_spa_rel[rel_spa].update(disabled_keys)

        file_has_extra: set[Path] = set()

        for spa_file in spa_files:
            rel_spa = spa_file.relative_to(self.spa_root)
            eng_keys = eng_keys_by_spa_rel.get(rel_spa)

            # Fix richiesto: NON segnalare i file SPA senza ENG corrispondente.
            # Nella tua cartella localization ci può essere anche la traduzione vanilla/base game.
            if eng_keys is None:
                continue

            self.report.comparable_spa_files += 1
            occurrences = self._read_spa_key_occurrences(spa_file)
            disabled_keys = disabled_keys_by_spa_rel.get(rel_spa, set())
            indexes_to_delete: set[int] = set()

            for key, line_index, line_no, raw_line, in_agot_block in occurrences:
                if key in eng_keys or key in EXTRA_KEYS_ALLOWED:
                    continue

                if in_agot_block and not REPORT_EXTRA_KEYS_INSIDE_AGOT_BLOCK:
                    continue

                item = ExtraTranslationKey(
                    key=key,
                    spa_file=spa_file,
                    spa_line_no=line_no,
                    eng_files=tuple(eng_by_spa_rel.get(rel_spa, [])),
                    raw_line=raw_line,
                    in_agot_block=in_agot_block,
                )

                # Caso delicato: nell'ENG AGOT può essere sotto #AGOT Disabled, quindi non compare
                # tra le key attive. La pipeline corretta è:
                #   1) prima gira AgotDisabledSynchronizer, che sposta/commenta la key nello SPA;
                #   2) solo dopo questo fix elimina le vere key extra.
                # Se qui la vediamo ancora attiva, NON la eliminiamo: la segnaliamo come disabled
                # da verificare nel blocco #start AGOT Disabled.
                if key in disabled_keys:
                    self.report.disabled_keys_skipped.append(item)
                    continue

                self.report.extra_keys.append(item)
                indexes_to_delete.add(line_index)
                file_has_extra.add(spa_file)

            if indexes_to_delete and DELETE_EXTRA_TRANSLATION_KEYS:
                if self._delete_line_indexes(spa_file, indexes_to_delete):
                    self.report.files_changed += 1

        self.report.files_with_extra_keys = len(file_has_extra)
        return self.report

    @staticmethod
    def _eng_rel_to_spa_rel(rel_eng: Path) -> Path | None:
        """
        Mappa percorsi ENG -> SPA in modo tollerante.

        Esempi:
            localization/english/agot/a_l_english.yml -> spanish/agot/a_l_spanish.yml
            localization/replace/english/a_l_english.yml -> replace/spanish/a_l_spanish.yml
            replace/english/a_l_english.yml -> replace/spanish/a_l_spanish.yml
            a_l_english.yml -> a_l_spanish.yml   # se usi root dirette english/spanish
        """
        parts = list(rel_eng.parts)

        if parts and parts[0].lower() == "localization":
            parts = parts[1:]

        replaced_language_dir = False
        for idx, part in enumerate(parts):
            if part.lower() == "english":
                parts[idx] = "spanish"
                replaced_language_dir = True
                break

        if not parts:
            return None

        path = Path(*parts)
        name = path.name
        if not name.endswith("_l_english.yml"):
            return None

        path = path.with_name(name[: -len("_l_english.yml")] + "_l_spanish.yml")

        # Se la root è già la cartella english diretta, non esiste un componente "english"
        # da sostituire: il mapping per nome file basta.
        if not replaced_language_dir:
            return path

        return path

    @staticmethod
    def _read_key_set(path: Path) -> set[str]:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            return set()

        keys: set[str] = set()
        for raw_line in text.splitlines():
            key = AgotGeneralCleaner._extract_key(raw_line)
            if key is not None:
                keys.add(key)
        return keys

    @staticmethod
    def _read_agot_disabled_key_set(path: Path) -> set[str]:
        """
        Legge le key sotto #AGOT Disabled che sono SOLO commentate.

        Se nello stesso marker #AGOT Disabled esiste anche la key attiva, per esempio:
            # key: "vecchio testo"
            key: ""

        allora NON la considera disabled-comment-only, perché la riga attiva è quella
        vera e verrà gestita dal normale confronto/update.
        """
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            return set()

        lines = text.splitlines()
        disabled: set[str] = set()
        i = 0

        while i < len(lines):
            line = lines[i]
            if not AgotDisabledSynchronizer._is_agot_disabled_marker(line):
                i += 1
                continue

            j = i + 1
            commented_keys: set[str] = set()
            active_keys: set[str] = set()

            while j < len(lines):
                current = lines[j]
                if AgotDisabledSynchronizer._is_any_agot_marker(current):
                    break

                stripped = current.strip()

                if not stripped:
                    j += 1
                    continue

                commented_key = AgotDisabledSynchronizer._extract_commented_key(current)
                if commented_key is not None:
                    commented_keys.add(commented_key)
                    j += 1
                    continue

                active_key = AgotGeneralCleaner._extract_key(current)
                if active_key is not None:
                    active_keys.add(active_key)
                    j += 1
                    continue

                if stripped.startswith("#"):
                    j += 1
                    continue

                break

            disabled.update(commented_keys - active_keys)
            i = max(j, i + 1)

        return disabled


    @staticmethod
    def _read_spa_key_occurrences(path: Path) -> list[tuple[str, int, int, str, bool]]:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            return []

        out: list[tuple[str, int, int, str, bool]] = []
        in_agot_block = False

        for line_index, raw_line in enumerate(text.splitlines()):
            line_no = line_index + 1
            stripped_lower = raw_line.strip().lower()

            if AgotGeneralCleaner._is_agot_start(stripped_lower):
                in_agot_block = True

            key = AgotGeneralCleaner._extract_key(raw_line)
            if key is not None:
                out.append((key, line_index, line_no, raw_line, in_agot_block))

            if AgotGeneralCleaner._is_agot_end(stripped_lower):
                in_agot_block = False

        return out

    def _delete_line_indexes(self, path: Path, indexes_to_delete: set[int]) -> bool:
        raw_bytes = path.read_bytes()
        had_bom = raw_bytes.startswith(codecs.BOM_UTF8)

        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            return False

        lines = text.splitlines(keepends=True)
        if not indexes_to_delete:
            return False

        new_lines = [line for idx, line in enumerate(lines) if idx not in indexes_to_delete]
        new_text = "".join(new_lines)

        if new_text == text:
            return False

        self._backup_before_write(path)
        self._write_text(path, new_text, had_bom=had_bom)
        return True

    def _backup_before_write(self, path: Path) -> None:
        if not CREATE_BACKUP:
            return

        try:
            rel = path.relative_to(self.spa_root)
        except ValueError:
            rel = Path(path.name)

        backup_path = BACKUP_ROOT / "extra_translation_keys_deleted" / rel
        backup_path.parent.mkdir(parents=True, exist_ok=True)

        if not backup_path.exists():
            shutil.copy2(path, backup_path)

    @staticmethod
    def _write_text(path: Path, text: str, *, had_bom: bool) -> None:
        if WRITE_CHANGED_FILES_WITH_UTF8_BOM or had_bom:
            path.write_bytes(text.encode("utf-8-sig"))
        else:
            path.write_bytes(text.encode("utf-8"))


# =============================================================================
# CORE CLEANER
# =============================================================================
class AgotGeneralCleaner:
    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()
        self.global_report = GlobalReport(root=self.root)

    def run(self) -> GlobalReport:
        if not self.root.is_dir():
            raise NotADirectoryError(f"TARGET_ROOT non esiste o non è una cartella: {self.root}")

        files = sorted(self.root.rglob(FILE_GLOB))
        self.global_report.files_scanned = len(files)

        all_keys_by_file: DefaultDict[str, set[str]] = defaultdict(set)

        for path in files:
            file_report, final_text = self._process_one_file(path)
            self.global_report.add(file_report)

            if REPORT_DUPLICATE_KEYS_ACROSS_FILES and not file_report.decode_error:
                for key in self._iter_keys(final_text.splitlines(keepends=True)):
                    all_keys_by_file[key].add(str(path.relative_to(self.root)))

        if REPORT_DUPLICATE_KEYS_ACROSS_FILES:
            self.global_report.duplicate_keys_across_files = {
                key: sorted(files_for_key)
                for key, files_for_key in all_keys_by_file.items()
                if len(files_for_key) > 1
            }

        if RUN_REPLACE_AGOT_BLOCK_AUDIT:
            self.global_report.agot_replace_audit = AgotReplaceBlockAuditor(
                ENG_REPLACE_ROOT,
                SPA_REPLACE_ROOT,
            ).run()

        # Ordine importante:
        # prima spostiamo/commentiamo nello SPA le key che l'ENG marca come #AGOT Disabled;
        # solo dopo eliminiamo le key extra davvero assenti dall'ENG.
        if RUN_AGOT_DISABLED_SYNC:
            self.global_report.agot_disabled_sync = AgotDisabledSynchronizer(
                ENG_DISABLED_ROOT,
                SPA_DISABLED_ROOT,
            ).run()

        if RUN_EXTRA_TRANSLATION_KEYS_AUDIT:
            self.global_report.extra_translation_keys_audit = ExtraTranslationKeysAuditor(
                ENG_AGOT_FULL_ROOT,
                SPA_LOCALIZATION_ROOT,
            ).run()

        REPORT_PATH.write_text(self.global_report.to_text(), encoding="utf-8")
        return self.global_report

    def _process_one_file(self, path: Path) -> tuple[FileReport, str]:
        raw_bytes = path.read_bytes()
        fr = FileReport(path=path, had_utf8_bom=raw_bytes.startswith(codecs.BOM_UTF8))

        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            fr.decode_error = f"{exc.reason} alla posizione byte {exc.start}"
            return fr, ""

        original_text = text

        # 1) Prima pulizia doppioni key, con priorità al blocco #start/#end AGOT.
        #    Questo viene fatto prima di qualunque altro fix/audit, come richiesto.
        lines = text.splitlines(keepends=True)
        if FIX_DUPLICATE_KEYS:
            lines = self._remove_duplicate_keys(lines, fr)
            text = "".join(lines)

        # 2) Poi fix richiesto: \" -> "
        if FIX_ESCAPED_QUOTES and ESCAPED_QUOTE_FROM in text:
            fr.escaped_quotes_fixed = self._line_numbers_containing(text, ESCAPED_QUOTE_FROM)
            text = text.replace(ESCAPED_QUOTE_FROM, ESCAPED_QUOTE_TO)

        # 3) Audit richiesti, dopo le correzioni automatiche.
        final_lines = text.splitlines(keepends=True)
        self._audit_missing_final_quote(final_lines, fr)
        self._audit_strange_chars(final_lines, fr)
        self._audit_escaped_single_quotes(final_lines, fr)
        self._audit_code_fences(final_lines, fr)

        if text != original_text:
            fr.changed = True
            self._backup_before_write(path)
            self._write_text(path, text)

        return fr, text

    def _remove_duplicate_keys(self, lines: list[str], fr: FileReport) -> list[str]:
        occurrences_by_key: DefaultDict[str, list[KeyOccurrence]] = defaultdict(list)
        in_agot_block = False

        for idx, raw_line in enumerate(lines):
            line_no = idx + 1
            line_without_eol = raw_line.rstrip("\r\n")
            stripped_lower = line_without_eol.strip().lower()

            if self._is_agot_start(stripped_lower):
                in_agot_block = True

            key = self._extract_key(line_without_eol)
            if key is not None:
                occurrences_by_key[key].append(
                    KeyOccurrence(
                        key=key,
                        line_index=idx,
                        line_no=line_no,
                        in_agot_block=in_agot_block,
                    )
                )

            if self._is_agot_end(stripped_lower):
                in_agot_block = False

        indexes_to_remove: set[int] = set()

        for key, occurrences in sorted(occurrences_by_key.items()):
            if len(occurrences) <= 1:
                continue

            inside_agot = [occ for occ in occurrences if occ.in_agot_block]
            keep = inside_agot[0] if inside_agot else occurrences[0]
            removed = [occ for occ in occurrences if occ.line_index != keep.line_index]

            indexes_to_remove.update(occ.line_index for occ in removed)

            keep_where = "AGOT block" if keep.in_agot_block else "prima occorrenza fuori blocco"
            removed_lines = ", ".join(str(occ.line_no) for occ in removed)
            all_lines = ", ".join(str(occ.line_no) for occ in occurrences)
            fr.duplicate_keys_removed.append(
                f"{key} | righe originali [{all_lines}] | tenuta riga {keep.line_no} ({keep_where}) | rimosse righe [{removed_lines}]"
            )

        if not indexes_to_remove:
            return lines

        return [line for idx, line in enumerate(lines) if idx not in indexes_to_remove]

    def _audit_missing_final_quote(self, lines: Sequence[str], fr: FileReport) -> None:
        for line_no, raw_line in enumerate(lines, start=1):
            line = raw_line.rstrip("\r\n")
            if self._should_skip_line(line):
                continue

            key = self._extract_key(line)
            if key is None:
                continue

            check_part = self._remove_inline_comment_after_value(line).rstrip()
            if not check_part.endswith('"'):
                fr.missing_final_quote.append(f"riga {line_no}: {line}")

    def _audit_strange_chars(self, lines: Sequence[str], fr: FileReport) -> None:
        for line_no, raw_line in enumerate(lines, start=1):
            content = raw_line.rstrip("\r\n")

            for char, label in SPECIAL_SUSPICIOUS_CHARS.items():
                if char == "\ufeff" and line_no == 1 and content.startswith("\ufeff"):
                    # BOM in prima posizione: normale.
                    continue

                col = content.find(char)
                while col != -1:
                    fr.strange_chars.append(
                        f"riga {line_no}, colonna {col + 1}: {label} U+{ord(char):04X}"
                    )
                    col = content.find(char, col + 1)

            for match in CONTROL_RE.finditer(content):
                bad = match.group(0)
                codepoint = ord(bad)
                label = CONTROL_CHAR_NAMES.get(codepoint, "CONTROL CHAR")
                fr.strange_chars.append(
                    f"riga {line_no}, colonna {match.start() + 1}: {label} U+{codepoint:04X}"
                )

    def _audit_escaped_single_quotes(self, lines: Sequence[str], fr: FileReport) -> None:
        needle = r"\'"
        for line_no, raw_line in enumerate(lines, start=1):
            line = raw_line.rstrip("\r\n")
            if needle in line:
                fr.escaped_single_quotes.append(f"riga {line_no}: {line}")

    def _audit_code_fences(self, lines: Sequence[str], fr: FileReport) -> None:
        needle = "```"
        for line_no, raw_line in enumerate(lines, start=1):
            line = raw_line.rstrip("\r\n")
            if needle in line:
                fr.code_fences.append(f"riga {line_no}: sequenza ``` trovata: {line}")

    @staticmethod
    def _extract_key(line: str) -> str | None:
        if AgotGeneralCleaner._should_skip_line(line):
            return None

        match = KEY_RE.match(line)
        if not match:
            return None

        key = match.group(1).strip()
        if not key or key.startswith("-"):
            return None

        # Evita falsi positivi tipo header scritto con spazi strani.
        if key.lower().startswith("l_") and HEADER_RE.match(line):
            return None

        return key

    @staticmethod
    def _should_skip_line(line: str) -> bool:
        stripped = line.strip()
        return not stripped or stripped.startswith("#") or bool(HEADER_RE.match(line))

    @staticmethod
    def _is_agot_start(stripped_lower_line: str) -> bool:
        return stripped_lower_line.startswith("#start") and "agot" in stripped_lower_line

    @staticmethod
    def _is_agot_end(stripped_lower_line: str) -> bool:
        return stripped_lower_line.startswith("#end") and "agot" in stripped_lower_line

    @staticmethod
    def _line_numbers_containing(text: str, needle: str) -> list[int]:
        out: list[int] = []
        for line_no, line in enumerate(text.splitlines(), start=1):
            if needle in line:
                out.append(line_no)
        return out

    @staticmethod
    def _remove_inline_comment_after_value(line: str) -> str:
        """
        Toglie solo un commento finale del tipo:
            key:0 "testo" # commento
        Non tocca #! o #P dentro la stringa CK3.
        """
        hash_pos = line.find(" #")
        if hash_pos == -1:
            return line

        before_hash = line[:hash_pos].rstrip()
        # Se prima del commento c'è già una virgoletta finale, è quasi certamente commento inline.
        if before_hash.endswith('"'):
            return before_hash

        return line

    def _iter_keys(self, lines: Iterable[str]) -> Iterator[str]:
        for raw_line in lines:
            key = self._extract_key(raw_line.rstrip("\r\n"))
            if key is not None:
                yield key

    def _backup_before_write(self, path: Path) -> None:
        if not CREATE_BACKUP:
            return

        rel = path.relative_to(self.root)
        backup_path = BACKUP_ROOT / rel
        backup_path.parent.mkdir(parents=True, exist_ok=True)

        if not backup_path.exists():
            shutil.copy2(path, backup_path)

    @staticmethod
    def _write_text(path: Path, text: str) -> None:
        if WRITE_CHANGED_FILES_WITH_UTF8_BOM:
            path.write_bytes(text.encode("utf-8-sig"))
        else:
            path.write_bytes(text.encode("utf-8"))


# =============================================================================
# MAIN
# =============================================================================
def main() -> None:
    cleaner = AgotGeneralCleaner(TARGET_ROOT)
    report = cleaner.run()

    print("=" * 100)
    print("Pulizia/Audit completato")
    print(f"Root: {report.root}")
    print(f"File scansionati: {report.files_scanned}")
    print(f"File modificati: {report.files_changed}")
    print(f"Report: {REPORT_PATH}")
    if CREATE_BACKUP and report.files_changed:
        print(f"Backup: {BACKUP_ROOT}")

    if report.agot_replace_audit is not None:
        print("-" * 100)
        print("Audit replace AGOT:")
        print(f"ENG files scansionati: {report.agot_replace_audit.eng_files_scanned}")
        print(f"Marker #AGOT trovati: {report.agot_replace_audit.markers_found}")
        print(f"Key richieste: {report.agot_replace_audit.required_keys_found}")
        print(f"Key mancanti nel blocco SPA: {len(report.agot_replace_audit.missing_keys)}")
        print(f"File SPA mancanti: {len(report.agot_replace_audit.missing_spanish_files)}")

    if report.agot_disabled_sync is not None:
        print("-" * 100)
        print("Fix #AGOT Disabled:")
        print(f"ENG files scansionati: {report.agot_disabled_sync.eng_files_scanned}")
        print(f"Marker #AGOT Disabled trovati: {report.agot_disabled_sync.markers_found}")
        print(f"Key disabilitate ENG: {report.agot_disabled_sync.disabled_keys_found}")
        print(f"File SPA modificati: {report.agot_disabled_sync.files_changed}")
        print(f"Key spostate/commentate: {len(report.agot_disabled_sync.moved_keys)}")
        print(f"Key già presenti nel blocco Disabled: {len(report.agot_disabled_sync.already_disabled)}")
        print(f"Key nel blocco Disabled ma non più disabled ENG: {len(report.agot_disabled_sync.possibly_reactivated)}")
        print(f"Key non trovate nello SPA: {len(report.agot_disabled_sync.missing_in_spa)}")

    if report.extra_translation_keys_audit is not None:
        print("-" * 100)
        print("Fix key extra SPA vs ENG AGOT:")
        print(f"ENG files scansionati: {report.extra_translation_keys_audit.eng_files_scanned}")
        print(f"SPA files scansionati: {report.extra_translation_keys_audit.spa_files_scanned}")
        print(f"File SPA confrontabili: {report.extra_translation_keys_audit.comparable_spa_files}")
        print(f"File SPA modificati: {report.extra_translation_keys_audit.files_changed}")
        print(f"Key extra eliminate: {len(report.extra_translation_keys_audit.extra_keys)}")
        print(f"Key extra saltate perché #AGOT Disabled ENG: {len(report.extra_translation_keys_audit.disabled_keys_skipped)}")

    print("=" * 100)


if __name__ == "__main__":
    main()
