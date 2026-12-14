from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path


# =============================================================================
# CONFIG - PATH SCHIANTATE IN CODICE
# =============================================================================

# AGOT inglese vecchio: versione su cui era basata la traduzione AGOT precedente.
AGOT_OLD_EN = Path(
    r"D:\Traduzioni\AGOT-ITA\agot_0_4_35_1\replace\english"
)

# AGOT inglese nuovo: nuova versione della mod.
AGOT_NEW_EN = Path(
    r"D:\Traduzioni\AGOT-ITA\agot_0_4_37\replace\english"
)

# Vanilla CK3 inglese nuovo.
# Serve SOLO come filtro/confronto, non come root principale.
VANILLA_NEW_EN = Path(
    r"D:\Traduzioni\CK3-traduzione-ita\script\english_1_19_0_6"
)

OUTPUT_TXT = Path(
    r"D:\Traduzioni\AGOT-ITA\agot_modifiche_candidates_report.txt"
)

OUTPUT_JSON = Path(
    r"D:\Traduzioni\AGOT-ITA\agot_modifiche_candidates_report.json"
)

FILE_GLOB = "*_l_english.yml"

# Cartelle relative da ignorare completamente.
# Con root tipo "...\\replace\\english", questa esclude:
#   ...\\replace\\english\\agot\\...
# Quella cartella contiene file unici della mod, non override vanilla.
IGNORED_TOP_LEVEL_DIRS = {
    "agot",
}

# True = cerca prima stesso file relativo + key.
# Se non trova, fallback globale solo se la key è unica in quella root.
PREFER_SAME_REL_PATH = True

# True = key presente in AGOT_NEW ma assente in AGOT_OLD viene segnalata,
# se non coincide col VANILLA_NEW.
REPORT_NEW_AGOT_KEYS = True

# True = segnala file presenti in AGOT_NEW ma assenti in AGOT_OLD.
REPORT_NEW_AGOT_FILES = True

# True = segnala file presenti in AGOT_OLD ma assenti in AGOT_NEW.
REPORT_DELETED_AGOT_FILES = True

# True = segnala key attive presenti in AGOT_OLD ma non più presenti attive in AGOT_NEW,
# solo se la key esiste ancora nel VANILLA_NEW.
REPORT_DELETED_AGOT_KEYS = True

# Regola principale:
# se AGOT_NEW è uguale al VANILLA_NEW, non è roba da blocco AGOT modifiche.
IGNORE_WHEN_NEW_AGOT_EQUALS_NEW_VANILLA = True

# True = ignora righe solo redirect tipo:
# key:0 "$other_key$"
SKIP_PLACEHOLDER_ONLY_VALUES = False

MAX_ITEMS_TO_WRITE = 0  # 0 = tutto


# =============================================================================
# REGEX
# =============================================================================

NBSP = "\u00A0"

HEADER_RE = re.compile(r"^[\ufeff\s]*l_[a-z_]+:\s*$", re.IGNORECASE)

# SOLO key attive normali.
# Le righe commentate con # vengono ignorate apposta.
KEY_RE = re.compile(
    r"""^\s*
    (?P<key>[^:#\s][^:]*?)
    \s*:
    (?P<rest>.*)
    $""",
    re.VERBOSE,
)

PLACEHOLDER_ONLY_RE = re.compile(r"^\$[A-Za-z0-9_.:\-]+\$")


# =============================================================================
# DATA
# =============================================================================

@dataclass(slots=True, frozen=True)
class LocEntry:
    key: str
    value: str
    file: Path
    rel_path: Path
    lineno: int


@dataclass(slots=True)
class LocIndex:
    root: Path
    entries_by_rel_key: dict[tuple[Path, str], LocEntry] = field(default_factory=dict)
    entries_by_key: dict[str, list[LocEntry]] = field(default_factory=lambda: defaultdict(list))
    entries_by_file: dict[Path, list[LocEntry]] = field(default_factory=lambda: defaultdict(list))
    files: set[Path] = field(default_factory=set)
    malformed: list[tuple[Path, int, str]] = field(default_factory=list)
    duplicates_same_file: list[tuple[Path, str, list[int]]] = field(default_factory=list)

    def add(self, entry: LocEntry) -> None:
        self.entries_by_rel_key[(entry.rel_path, entry.key)] = entry
        self.entries_by_key[entry.key].append(entry)
        self.entries_by_file[entry.rel_path].append(entry)
        self.files.add(entry.rel_path)


@dataclass(slots=True)
class Candidate:
    kind: str
    key: str
    new_file: Path | None
    new_lineno: int | None
    old_file: Path | None
    old_lineno: int | None
    vanilla_file: Path | None
    vanilla_lineno: int | None
    reason: str


# =============================================================================
# READ / PARSE
# =============================================================================

def normalize_spaces(text: str) -> str:
    return text.replace(NBSP, " ")


def read_text_utf8_sig(path: Path) -> str:
    return normalize_spaces(path.read_text(encoding="utf-8-sig", errors="replace"))


def is_ignored_rel_path(rel_path: Path) -> bool:
    if not rel_path.parts:
        return False

    return rel_path.parts[0].lower() in {item.lower() for item in IGNORED_TOP_LEVEL_DIRS}


def iter_loc_files(root: Path) -> list[Path]:
    if not root.is_dir():
        raise FileNotFoundError(f"Root non trovata o non cartella: {root}")

    out: list[Path] = []

    for path in sorted(root.rglob(FILE_GLOB)):
        rel_path = path.relative_to(root)

        if is_ignored_rel_path(rel_path):
            continue

        out.append(path)

    return out


def extract_value_for_compare(rest: str) -> str:
    """
    Prende la parte dopo i ':' e normalizza per confronto.

    Esempi:
      key:0 "Text"   -> "Text"
      key: "Text"    -> "Text"
      key:0 $foo$    -> $foo$
    """
    value = rest.strip()

    # Rimuove versione Paradox: 0 / 1 / -1 ecc.
    value = re.sub(r"^-?\d+\s+(?=.)", "", value).strip()

    return value


def is_placeholder_only_value(value: str) -> bool:
    raw = value.strip()

    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {"'", '"'}:
        raw = raw[1:-1].strip()

    return bool(PLACEHOLDER_ONLY_RE.fullmatch(raw))


def parse_file(path: Path, root: Path) -> tuple[list[LocEntry], list[tuple[int, str]], list[tuple[str, list[int]]]]:
    text = read_text_utf8_sig(path)
    lines = text.splitlines()

    rel_path = path.relative_to(root)
    entries: list[LocEntry] = []
    malformed: list[tuple[int, str]] = []
    key_lines: dict[str, list[int]] = defaultdict(list)

    for lineno, line in enumerate(lines, start=1):
        stripped = line.strip()

        # IMPORTANTISSIMO:
        # le righe commentate NON vengono considerate key presenti.
        # Se AGOT commenta una key, per questo controllo è come se mancasse.
        if not stripped or stripped.startswith("#") or HEADER_RE.match(stripped):
            continue

        match = KEY_RE.match(line)
        if not match:
            if ":" in line:
                malformed.append((lineno, line))
            continue

        key = match.group("key").strip()
        rest = match.group("rest")
        value = extract_value_for_compare(rest)

        entry = LocEntry(
            key=key,
            value=value,
            file=path,
            rel_path=rel_path,
            lineno=lineno,
        )

        entries.append(entry)
        key_lines[key].append(lineno)

    duplicates = [
        (key, rows)
        for key, rows in sorted(key_lines.items())
        if len(rows) > 1
    ]

    return entries, malformed, duplicates


def build_index(root: Path) -> LocIndex:
    index = LocIndex(root=root)

    for path in iter_loc_files(root):
        entries, malformed, duplicates = parse_file(path, root)

        for entry in entries:
            index.add(entry)

        for lineno, line in malformed:
            index.malformed.append((path.relative_to(root), lineno, line))

        for key, rows in duplicates:
            index.duplicates_same_file.append((path.relative_to(root), key, rows))

    return index


# =============================================================================
# LOOKUP
# =============================================================================

def find_entry(index: LocIndex, rel_path: Path, key: str) -> LocEntry | None:
    """
    Cerca prima stesso path relativo + key.
    Se non trova, fallback globale solo se la key è unica.
    """
    if PREFER_SAME_REL_PATH:
        same_path = index.entries_by_rel_key.get((rel_path, key))
        if same_path is not None:
            return same_path

    global_hits = index.entries_by_key.get(key, [])

    if len(global_hits) == 1:
        return global_hits[0]

    return None


def key_exists_active(index: LocIndex, rel_path: Path, key: str) -> bool:
    if (rel_path, key) in index.entries_by_rel_key:
        return True

    return bool(index.entries_by_key.get(key))


def values_equal(left: str | None, right: str | None) -> bool:
    if left is None or right is None:
        return False

    return left.strip() == right.strip()


def same_as_vanilla(new_entry: LocEntry, vanilla_new: LocIndex) -> tuple[bool, LocEntry | None]:
    vanilla_entry = find_entry(vanilla_new, new_entry.rel_path, new_entry.key)
    is_equal = vanilla_entry is not None and values_equal(new_entry.value, vanilla_entry.value)
    return is_equal, vanilla_entry


# =============================================================================
# CANDIDATE HELPERS
# =============================================================================

def make_candidate(
    *,
    kind: str,
    key: str,
    new_entry: LocEntry | None,
    old_entry: LocEntry | None,
    vanilla_entry: LocEntry | None,
    reason: str,
) -> Candidate:
    return Candidate(
        kind=kind,
        key=key,
        new_file=new_entry.rel_path if new_entry else None,
        new_lineno=new_entry.lineno if new_entry else None,
        old_file=old_entry.rel_path if old_entry else None,
        old_lineno=old_entry.lineno if old_entry else None,
        vanilla_file=vanilla_entry.rel_path if vanilla_entry else None,
        vanilla_lineno=vanilla_entry.lineno if vanilla_entry else None,
        reason=reason,
    )


# =============================================================================
# CHECK
# =============================================================================

def find_candidates(
    *,
    agot_old: LocIndex,
    agot_new: LocIndex,
    vanilla_new: LocIndex,
) -> tuple[list[Candidate], list[Candidate], list[Path], list[Path]]:
    """
    Candidati principali:
      - ciclo SOLO su AGOT_NEW/AGOT_OLD
      - SOLO key attive, niente righe commentate
      - AGOT_NEW diverso da AGOT_OLD
      - AGOT_NEW NON uguale a VANILLA_NEW

    Key mancanti:
      - se una key attiva c'era in AGOT_OLD
      - ora manca attiva in AGOT_NEW
      - e c'è ancora attiva in VANILLA_NEW
      => segnala
    """
    candidates: list[Candidate] = []
    deleted_keys: list[Candidate] = []

    new_only_files = sorted(agot_new.files - agot_old.files)
    old_only_files = sorted(agot_old.files - agot_new.files)
    common_or_new_files = sorted(agot_new.files)

    # -------------------------------------------------------------------------
    # 1) Candidate da AGOT_NEW: nuove/cambiate rispetto ad AGOT_OLD,
    #    ma non uguali al VANILLA_NEW.
    # -------------------------------------------------------------------------
    for rel_path in common_or_new_files:
        new_entries = sorted(
            agot_new.entries_by_file.get(rel_path, []),
            key=lambda entry: (entry.lineno, entry.key),
        )

        file_is_new = rel_path in new_only_files

        for new_entry in new_entries:
            old_entry = find_entry(agot_old, rel_path, new_entry.key)
            is_new_key = old_entry is None
            is_changed_from_old = old_entry is not None and not values_equal(new_entry.value, old_entry.value)

            is_equal_to_vanilla, vanilla_entry = same_as_vanilla(new_entry, vanilla_new)

            if SKIP_PLACEHOLDER_ONLY_VALUES and is_placeholder_only_value(new_entry.value):
                continue

            # Nuovo file AGOT: ogni key è nuova rispetto ad AGOT_OLD,
            # ma se coincide col vanilla la scartiamo.
            if file_is_new:
                if not REPORT_NEW_AGOT_KEYS:
                    continue

                if IGNORE_WHEN_NEW_AGOT_EQUALS_NEW_VANILLA and is_equal_to_vanilla:
                    continue

                kind = "AGOT_NEW_FILE_KEY_CANDIDATE"
                if vanilla_entry is None:
                    kind = "AGOT_NEW_FILE_AGOT_ONLY_KEY"

                candidates.append(
                    make_candidate(
                        kind=kind,
                        key=new_entry.key,
                        new_entry=new_entry,
                        old_entry=old_entry,
                        vanilla_entry=vanilla_entry,
                        reason=(
                            "File presente in AGOT_NEW ma assente in AGOT_OLD. "
                            "La key attiva non coincide col VANILLA_NEW, quindi candidata AGOT."
                        ),
                    )
                )
                continue

            # File comune, ma key nuova in AGOT_NEW.
            if is_new_key:
                if not REPORT_NEW_AGOT_KEYS:
                    continue

                if IGNORE_WHEN_NEW_AGOT_EQUALS_NEW_VANILLA and is_equal_to_vanilla:
                    continue

                kind = "AGOT_NEW_KEY_CANDIDATE"
                if vanilla_entry is None:
                    kind = "AGOT_ONLY_NEW_KEY"

                candidates.append(
                    make_candidate(
                        kind=kind,
                        key=new_entry.key,
                        new_entry=new_entry,
                        old_entry=old_entry,
                        vanilla_entry=vanilla_entry,
                        reason=(
                            "Key attiva presente in AGOT_NEW ma assente in AGOT_OLD. "
                            "Non coincide col VANILLA_NEW, quindi candidata AGOT."
                        ),
                    )
                )
                continue

            # File/key esistevano già e AGOT non ha cambiato il valore.
            if not is_changed_from_old:
                continue

            # AGOT ha cambiato, ma il risultato è uguale al vanilla nuovo:
            # per il tuo flusso non interessa.
            if IGNORE_WHEN_NEW_AGOT_EQUALS_NEW_VANILLA and is_equal_to_vanilla:
                continue

            if vanilla_entry is None:
                kind = "AGOT_ONLY_CHANGED"
                reason = (
                    "Key attiva cambiata tra AGOT_OLD e AGOT_NEW; "
                    "non trovata in VANILLA_NEW, quindi probabile contenuto solo AGOT."
                )
            else:
                kind = "AGOT_CHANGED_OVERRIDE"
                reason = (
                    "Key attiva cambiata tra AGOT_OLD e AGOT_NEW; "
                    "AGOT_NEW è diverso anche da VANILLA_NEW, quindi candidata AGOT modifiche."
                )

            candidates.append(
                make_candidate(
                    kind=kind,
                    key=new_entry.key,
                    new_entry=new_entry,
                    old_entry=old_entry,
                    vanilla_entry=vanilla_entry,
                    reason=reason,
                )
            )

    # -------------------------------------------------------------------------
    # 2) Key mancanti in AGOT_NEW:
    #
    #    Regola semplice richiesta:
    #      - se manca in AGOT_NEW
    #      - e mancava anche in AGOT_OLD => niente
    #      - se invece c'era in AGOT_OLD
    #      - e c'è ancora in VANILLA_NEW
    #      => segnala
    #
    #    Implementazione: iteriamo le key attive di AGOT_OLD.
    # -------------------------------------------------------------------------
    if REPORT_DELETED_AGOT_KEYS:
        for rel_path in sorted(agot_old.files):
            old_entries = sorted(
                agot_old.entries_by_file.get(rel_path, []),
                key=lambda entry: (entry.lineno, entry.key),
            )

            file_deleted = rel_path in old_only_files

            for old_entry in old_entries:
                # Se in AGOT_NEW esiste ancora attiva, non è missing.
                if key_exists_active(agot_new, rel_path, old_entry.key):
                    continue

                # Segnala solo se esiste ancora nel VANILLA_NEW.
                # Se non esiste nel vanilla nuovo, non ci interessa per questo controllo.
                vanilla_entry = find_entry(vanilla_new, rel_path, old_entry.key)
                if vanilla_entry is None:
                    continue

                kind = "AGOT_DELETED_FILE_KEY" if file_deleted else "AGOT_DELETED_KEY"

                deleted_keys.append(
                    make_candidate(
                        kind=kind,
                        key=old_entry.key,
                        new_entry=None,
                        old_entry=old_entry,
                        vanilla_entry=vanilla_entry,
                        reason=(
                            "Key attiva presente in AGOT_OLD, non più presente attiva in AGOT_NEW, "
                            "ma ancora presente in VANILLA_NEW. Possibile override/modifica AGOT rimossa."
                        ),
                    )
                )

    return candidates, deleted_keys, new_only_files, old_only_files


# =============================================================================
# REPORT
# =============================================================================

def rel_display(path: Path | None) -> str:
    return str(path).replace("/", "\\") if path is not None else ""


def full_display(root: Path, rel_path: Path | None) -> str:
    if rel_path is None:
        return ""

    return str(root / rel_path)


def write_reports(
    *,
    candidates: list[Candidate],
    deleted_keys: list[Candidate],
    new_only_files: list[Path],
    old_only_files: list[Path],
    agot_old: LocIndex,
    agot_new: LocIndex,
    vanilla_new: LocIndex,
) -> None:
    OUTPUT_TXT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)

    if MAX_ITEMS_TO_WRITE > 0:
        candidates_to_write = candidates[:MAX_ITEMS_TO_WRITE]
        deleted_to_write = deleted_keys[:MAX_ITEMS_TO_WRITE]
    else:
        candidates_to_write = candidates
        deleted_to_write = deleted_keys

    counts_by_kind: dict[str, int] = defaultdict(int)
    for item in candidates:
        counts_by_kind[item.kind] += 1

    deleted_counts_by_kind: dict[str, int] = defaultdict(int)
    for item in deleted_keys:
        deleted_counts_by_kind[item.kind] += 1

    common_files = sorted(agot_old.files & agot_new.files)

    json_data = {
        "config": {
            "AGOT_OLD_EN": str(AGOT_OLD_EN),
            "AGOT_NEW_EN": str(AGOT_NEW_EN),
            "VANILLA_NEW_EN": str(VANILLA_NEW_EN),
            "IGNORED_TOP_LEVEL_DIRS": sorted(IGNORED_TOP_LEVEL_DIRS),
            "IGNORE_WHEN_NEW_AGOT_EQUALS_NEW_VANILLA": IGNORE_WHEN_NEW_AGOT_EQUALS_NEW_VANILLA,
            "REPORT_NEW_AGOT_KEYS": REPORT_NEW_AGOT_KEYS,
            "REPORT_NEW_AGOT_FILES": REPORT_NEW_AGOT_FILES,
            "REPORT_DELETED_AGOT_FILES": REPORT_DELETED_AGOT_FILES,
            "REPORT_DELETED_AGOT_KEYS": REPORT_DELETED_AGOT_KEYS,
            "SKIP_PLACEHOLDER_ONLY_VALUES": SKIP_PLACEHOLDER_ONLY_VALUES,
        },
        "summary": {
            "agot_old_files": len(agot_old.files),
            "agot_new_files": len(agot_new.files),
            "agot_common_files": len(common_files),
            "agot_new_only_files": len(new_only_files),
            "agot_deleted_files": len(old_only_files),
            "vanilla_new_files": len(vanilla_new.files),
            "candidates_total": len(candidates),
            "deleted_keys_total": len(deleted_keys),
            "counts_by_kind": dict(sorted(counts_by_kind.items())),
            "deleted_counts_by_kind": dict(sorted(deleted_counts_by_kind.items())),
        },
        "new_only_files": [rel_display(path) for path in new_only_files],
        "deleted_files": [rel_display(path) for path in old_only_files],
        "candidates": [
            {
                "kind": item.kind,
                "key": item.key,
                "new_path": full_display(AGOT_NEW_EN, item.new_file),
                "new_lineno": item.new_lineno,
                "old_path": full_display(AGOT_OLD_EN, item.old_file),
                "old_lineno": item.old_lineno,
                "vanilla_path": full_display(VANILLA_NEW_EN, item.vanilla_file),
                "vanilla_lineno": item.vanilla_lineno,
                "reason": item.reason,
            }
            for item in candidates
        ],
        "deleted_keys": [
            {
                "kind": item.kind,
                "key": item.key,
                "old_path": full_display(AGOT_OLD_EN, item.old_file),
                "old_lineno": item.old_lineno,
                "vanilla_path": full_display(VANILLA_NEW_EN, item.vanilla_file),
                "vanilla_lineno": item.vanilla_lineno,
                "reason": item.reason,
            }
            for item in deleted_keys
        ],
    }

    OUTPUT_JSON.write_text(
        json.dumps(json_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    sep = "═" * 120
    thin = "─" * 120

    with OUTPUT_TXT.open("w", encoding="utf-8") as f:
        f.write(sep + "\n")
        f.write("REPORT CANDIDATE #start AGOT modifiche\n")
        f.write(sep + "\n")
        f.write(f"AGOT_OLD_EN:     {AGOT_OLD_EN}\n")
        f.write(f"AGOT_NEW_EN:     {AGOT_NEW_EN}\n")
        f.write(f"VANILLA_NEW_EN:  {VANILLA_NEW_EN}\n")
        f.write(f"IGNORED_TOP_LEVEL_DIRS: {', '.join(sorted(IGNORED_TOP_LEVEL_DIRS)) or '—'}\n")
        f.write("\n")
        f.write("REGOLA:\n")
        f.write("  Guarda SOLO key attive normali. Le righe commentate con # sono ignorate.\n")
        f.write("  Il ciclo principale guarda SOLO i file AGOT OLD/NEW.\n")
        f.write("  Vanilla serve solo come filtro.\n")
        f.write("  Segnala se AGOT_NEW != AGOT_OLD e AGOT_NEW != VANILLA_NEW.\n")
        f.write("  Segnala key/file nuovi AGOT se non coincidono col VANILLA_NEW.\n")
        f.write("  Segnala key mancanti solo se c'erano in AGOT_OLD e ci sono ancora in VANILLA_NEW.\n")
        f.write("  Nel dettaglio stampa path completo + key, non la riga localization intera.\n")
        f.write("\n")
        f.write(f"File AGOT OLD:         {len(agot_old.files):,}\n")
        f.write(f"File AGOT NEW:         {len(agot_new.files):,}\n")
        f.write(f"File AGOT comuni:      {len(common_files):,}\n")
        f.write(f"File nuovi in AGOT:    {len(new_only_files):,}\n")
        f.write(f"File rimossi da AGOT:  {len(old_only_files):,}\n")
        f.write(f"File VANILLA NEW:      {len(vanilla_new.files):,}\n")
        f.write(f"Candidati totali:      {len(candidates):,}\n")
        f.write(f"Key AGOT mancanti:     {len(deleted_keys):,}\n")
        f.write("\n")

        if counts_by_kind:
            f.write("CANDIDATI PER TIPO:\n")
            for kind, count in sorted(counts_by_kind.items()):
                f.write(f"  - {kind}: {count:,}\n")
            f.write("\n")

        if deleted_counts_by_kind:
            f.write("KEY MANCANTI PER TIPO:\n")
            for kind, count in sorted(deleted_counts_by_kind.items()):
                f.write(f"  - {kind}: {count:,}\n")
            f.write("\n")

        if REPORT_NEW_AGOT_FILES:
            f.write(sep + "\n")
            f.write("0A) FILE PRESENTI IN AGOT_NEW MA NON IN AGOT_OLD\n")
            f.write(sep + "\n\n")
            if not new_only_files:
                f.write("— Nessun file nuovo AGOT.\n\n")
            else:
                for path in new_only_files:
                    f.write(f"- {full_display(AGOT_NEW_EN, path)}\n")
                f.write("\n")

        if REPORT_DELETED_AGOT_FILES:
            f.write(sep + "\n")
            f.write("0B) FILE PRESENTI IN AGOT_OLD MA NON IN AGOT_NEW\n")
            f.write(sep + "\n\n")
            if not old_only_files:
                f.write("— Nessun file rimosso da AGOT.\n\n")
            else:
                for path in old_only_files:
                    f.write(f"- {full_display(AGOT_OLD_EN, path)}\n")
                f.write("\n")

        f.write(sep + "\n")
        f.write("1) CANDIDATI DA CONTROLLARE / METTERE IN #start AGOT modifiche\n")
        f.write(sep + "\n\n")

        if not candidates_to_write:
            f.write("— Nessun candidato trovato.\n\n")
        else:
            for index, item in enumerate(candidates_to_write, start=1):
                f.write(f"[{index}] {item.kind}\n")
                f.write(f"KEY: {item.key}\n")

                if item.new_file is not None:
                    f.write(f"NEW AGOT PATH: {full_display(AGOT_NEW_EN, item.new_file)} | line {item.new_lineno}\n")
                else:
                    f.write("NEW AGOT PATH: <MISSING>\n")

                if item.old_file is not None:
                    f.write(f"OLD AGOT PATH: {full_display(AGOT_OLD_EN, item.old_file)} | line {item.old_lineno}\n")
                else:
                    f.write("OLD AGOT PATH: <MISSING>\n")

                if item.vanilla_file is not None:
                    f.write(f"VANILLA NEW PATH: {full_display(VANILLA_NEW_EN, item.vanilla_file)} | line {item.vanilla_lineno}\n")
                else:
                    f.write("VANILLA NEW PATH: <MISSING>\n")

                f.write(f"DETAILS: {item.reason}\n")
                f.write("\n" + thin + "\n\n")

        if REPORT_DELETED_AGOT_KEYS:
            f.write(sep + "\n")
            f.write("2) KEY ATTIVE PRESENTI IN AGOT_OLD MA NON PIÙ ATTIVE IN AGOT_NEW, E ANCORA PRESENTI IN VANILLA_NEW\n")
            f.write(sep + "\n\n")

            if not deleted_to_write:
                f.write("— Nessuna key AGOT mancante trovata.\n\n")
            else:
                for index, item in enumerate(deleted_to_write, start=1):
                    f.write(f"[{index}] {item.kind}\n")
                    f.write(f"KEY: {item.key}\n")
                    f.write(f"OLD AGOT PATH: {full_display(AGOT_OLD_EN, item.old_file)} | line {item.old_lineno}\n")

                    if item.vanilla_file is not None:
                        f.write(f"VANILLA NEW PATH: {full_display(VANILLA_NEW_EN, item.vanilla_file)} | line {item.vanilla_lineno}\n")
                    else:
                        f.write("VANILLA NEW PATH: <MISSING>\n")

                    f.write(f"DETAILS: {item.reason}\n")
                    f.write("\n" + thin + "\n\n")

        if agot_new.malformed or agot_old.malformed or vanilla_new.malformed:
            f.write(sep + "\n")
            f.write("3) RIGHE MALFORMATE TROVATE DURANTE IL PARSING\n")
            f.write(sep + "\n\n")

            for name, idx in (
                ("AGOT_OLD", agot_old),
                ("AGOT_NEW", agot_new),
                ("VANILLA_NEW", vanilla_new),
            ):
                if not idx.malformed:
                    continue

                f.write(f"{name}:\n")
                for rel_path, lineno, line in idx.malformed[:100]:
                    f.write(f"  {full_display(idx.root, rel_path)} | line {lineno}: {line}\n")
                f.write("\n")

    print(f"[OUT] TXT:  {OUTPUT_TXT}")
    print(f"[OUT] JSON: {OUTPUT_JSON}")


# =============================================================================
# MAIN
# =============================================================================

def main() -> None:
    print("═" * 120)
    print("[START] Trova candidate #start AGOT modifiche")
    print("═" * 120)
    print(f"[INFO] AGOT_OLD_EN:    {AGOT_OLD_EN}")
    print(f"[INFO] AGOT_NEW_EN:    {AGOT_NEW_EN}")
    print(f"[INFO] VANILLA_NEW_EN: {VANILLA_NEW_EN}")
    print(f"[INFO] IGNORED_TOP_LEVEL_DIRS: {', '.join(sorted(IGNORED_TOP_LEVEL_DIRS)) or '—'}")
    print("[INFO] Guarda SOLO key attive normali, righe # ignorate")
    print("[INFO] Ciclo principale: solo file AGOT OLD/NEW")
    print("[INFO] Vanilla: solo filtro per scartare righe uguali al vanilla nuovo")

    agot_old = build_index(AGOT_OLD_EN)
    agot_new = build_index(AGOT_NEW_EN)
    vanilla_new = build_index(VANILLA_NEW_EN)

    candidates, deleted_keys, new_only_files, old_only_files = find_candidates(
        agot_old=agot_old,
        agot_new=agot_new,
        vanilla_new=vanilla_new,
    )

    write_reports(
        candidates=candidates,
        deleted_keys=deleted_keys,
        new_only_files=new_only_files,
        old_only_files=old_only_files,
        agot_old=agot_old,
        agot_new=agot_new,
        vanilla_new=vanilla_new,
    )

    print("═" * 120)
    print(f"[DONE] File AGOT OLD:         {len(agot_old.files):,}")
    print(f"[DONE] File AGOT NEW:         {len(agot_new.files):,}")
    print(f"[DONE] File nuovi in AGOT:    {len(new_only_files):,}")
    print(f"[DONE] File rimossi da AGOT:  {len(old_only_files):,}")
    print(f"[DONE] File VANILLA NEW:      {len(vanilla_new.files):,}")
    print(f"[DONE] Candidati:             {len(candidates):,}")
    print(f"[DONE] Key AGOT mancanti:      {len(deleted_keys):,}")
    print("═" * 120)


if __name__ == "__main__":
    main()
