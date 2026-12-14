from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union

# ─────────────────────────────────────────────────────────────────────────────
# Costanti / Regex
# ─────────────────────────────────────────────────────────────────────────────
ENG_SUFFIX = "_l_english.yml"
SPA_SUFFIX = "_l_spanish.yml"
HEADER_SPA = "l_spanish:"

# Formato Paradox classico:
#   key:0 "Text"
#   key: "Text"
#   key:0 $other_key$
KEY_RE = re.compile(r'^\s*([A-Za-z0-9_.:\-]+)\s*:\s*(.*?)(\s+#.*)?\s*$')
PLACEHOLDER_ONLY_RE = re.compile(r"^\$[A-Za-z0-9_.:\-]+\$")
BAD_KEY_RE = re.compile(r'^\s*([^:#][^:]*)\s*:\s*')
EOL_RE = re.compile(r'\r\n|\n|\r')
NBSP = "\u00A0"


# ─────────────────────────────────────────────────────────────────────────────
# Helper testo
# ─────────────────────────────────────────────────────────────────────────────
def _normalize_spaces(text: str) -> str:
    return text.replace(NBSP, " ")


def _detect_eol(text: str) -> str:
    m = EOL_RE.search(text)
    return m.group(0) if m else "\n"


def _is_placeholder_only_line(line: str) -> bool:
    """
    True se la riga contiene solo un redirect tipo:
        some_key:0 "$other_key$"
        some_key:0 $other_key$
    In quel caso non la mando in to_translate.txt.
    """
    m = KEY_RE.match(line.strip())
    if not m:
        return False

    val = (m.group(2) or "").strip()

    # Rimuove il numero di versione Paradox: 0 / 1 / -1 ecc.
    val = re.sub(r'^(?:-?\d+)\s+(?=(["\']|\$))', "", val)

    # Rimuove virgolette esterne.
    if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
        val = val[1:-1].strip()

    return bool(PLACEHOLDER_ONLY_RE.fullmatch(val))


# ─────────────────────────────────────────────────────────────────────────────
# Helper filesystem
# ─────────────────────────────────────────────────────────────────────────────
def _scan(root: Path, pattern: str) -> Set[Path]:
    return set(root.rglob(pattern)) if root.is_dir() else set()


def _rel_set(files: Iterable[Path], root: Path) -> Set[Path]:
    return {f.relative_to(root) for f in files}


def _swap_suffix(path: Path, old: str, new: str) -> Path:
    if not path.name.endswith(old):
        return path
    return path.with_name(path.name[: -len(old)] + new)


def _eng_to_spa_rel(path: Path) -> Path:
    return _swap_suffix(path, ENG_SUFFIX, SPA_SUFFIX)


def _spa_to_eng_rel(path: Path) -> Path:
    return _swap_suffix(path, SPA_SUFFIX, ENG_SUFFIX)


def _ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def _path_win(path: Path) -> str:
    return str(path).replace("/", "\\")


def _with_root(prefix: str, rel: str) -> str:
    return f"{prefix}\\{rel}" if rel else prefix


def _group_contiguous(sorted_indexes: Sequence[int]) -> List[Tuple[int, int]]:
    if not sorted_indexes:
        return []

    out: List[Tuple[int, int]] = []
    start = end = sorted_indexes[0]

    for value in sorted_indexes[1:]:
        if value == end + 1:
            end = value
        else:
            out.append((start, end))
            start = end = value

    out.append((start, end))
    return out


def _safe_read_text(path: Path) -> str:
    return _normalize_spaces(path.read_text(encoding="utf-8-sig"))


# ─────────────────────────────────────────────────────────────────────────────
# Modelli parsing localization
# ─────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class LocEntry:
    key: str
    line: str
    lineno: int


@dataclass
class LocFile:
    path: Path
    lang_header: str
    eol: str
    entries: Tuple[LocEntry, ...]
    index: Dict[str, int]
    malformed: Tuple[Tuple[int, str], ...]
    duplicates: Tuple[Tuple[str, Tuple[int, ...]], ...] = tuple()

    @staticmethod
    def _value_from_first_quote(line: str) -> str:
        """
        Per capire se una stringa inglese è cambiata, confronta la parte dal primo
        doppio apice in poi. Se non ci sono doppi apici, confronta la parte dopo ':'.
        """
        s = line.strip("\r\n")
        quote_pos = s.find('"')

        if quote_pos >= 0:
            return s[quote_pos:]

        colon_pos = s.find(":")
        return s[colon_pos + 1 :].strip() if colon_pos >= 0 else s

    @classmethod
    def load(cls, path: Path) -> "LocFile":
        if not path.exists():
            return cls(path, "", "\n", tuple(), {}, tuple(), tuple())

        text = _safe_read_text(path)
        eol = _detect_eol(text)
        lines = text.splitlines(keepends=True)

        if not lines:
            return cls(path, "", eol, tuple(), {}, tuple(), tuple())

        header = lines[0].strip()
        entries: List[LocEntry] = []
        index: Dict[str, int] = {}
        key_lines: Dict[str, List[int]] = {}
        malformed: List[Tuple[int, str]] = []

        for lineno, raw_line in enumerate(lines[1:], start=2):
            stripped = raw_line.strip()

            if not stripped or stripped.startswith("#"):
                continue

            match = KEY_RE.match(stripped)

            if match:
                key = match.group(1)
                entries.append(LocEntry(key=key, line=raw_line, lineno=lineno))
                # Se la key è duplicata nello stesso file, preserviamo l'ultima occorrenza.
                index[key] = len(entries) - 1
                key_lines.setdefault(key, []).append(lineno)
            elif BAD_KEY_RE.match(raw_line):
                malformed.append((lineno, raw_line.rstrip("\r\n")))

        duplicates = tuple(
            (key, tuple(lines_))
            for key, lines_ in sorted(key_lines.items())
            if len(lines_) > 1
        )

        return cls(
            path=path,
            lang_header=header,
            eol=eol,
            entries=tuple(entries),
            index=index,
            malformed=tuple(malformed),
            duplicates=duplicates,
        )

    def keys(self) -> Tuple[str, ...]:
        return tuple(entry.key for entry in self.entries)

    def unique_keys(self) -> Tuple[str, ...]:
        return tuple(dict.fromkeys(self.keys()))

    def line_for(self, key: str) -> Optional[str]:
        idx = self.index.get(key)
        return self.entries[idx].line if idx is not None else None

    def value_changed(self, other: "LocFile", key: str) -> bool:
        left = self.line_for(key)
        right = other.line_for(key)

        if left is None or right is None:
            return False

        return self._value_from_first_quote(left) != self._value_from_first_quote(right)


# ─────────────────────────────────────────────────────────────────────────────
# Report
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class Report:
    new_files: Dict[str, List[str]] = field(default_factory=dict)
    moved_files: List[Tuple[str, str]] = field(default_factory=list)

    # File eliminati perché esistevano nella vecchia versione inglese ma non nella nuova.
    deleted_files: List[str] = field(default_factory=list)

    # File eliminati perché presenti solo nella traduzione, senza equivalente nel nuovo ENG.
    orphan_files_deleted: List[str] = field(default_factory=list)

    # file -> [posizione o "a-b"] nel nuovo ENG.
    added_keys: Dict[str, List[Union[int, str]]] = field(default_factory=dict)

    # file -> [key]
    deleted_keys: Dict[str, List[str]] = field(default_factory=dict)

    # file -> {key: linea_finale_1based}
    modified_keys: Dict[str, Dict[str, int]] = field(default_factory=dict)

    # file -> [{"line": int, "text": str}]
    removed_malformed: Dict[str, List[Dict[str, Union[int, str]]]] = field(default_factory=dict)

    # file -> {key: [righe_originali]}
    duplicate_keys_collapsed: Dict[str, Dict[str, List[int]]] = field(default_factory=dict)

    # key -> [file]
    duplicate_keys_across_files_in_original: Dict[str, List[str]] = field(default_factory=dict)
    unexpected_duplicate_keys_across_files_in_mod: Dict[str, List[str]] = field(default_factory=dict)

    # Lista file + key da mandare in to_translate.txt.
    translation_plan: List[Dict[str, Union[str, List[str]]]] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(
            {
                "new_files": self.new_files,
                "moved_files": self.moved_files,
                "deleted_files": self.deleted_files,
                "orphan_files_deleted": self.orphan_files_deleted,
                "added_keys": self.added_keys,
                "deleted_keys": self.deleted_keys,
                "modified_keys": self.modified_keys,
                "removed_malformed": self.removed_malformed,
                "duplicate_keys_collapsed": self.duplicate_keys_collapsed,
                "duplicate_keys_across_files_in_original": self.duplicate_keys_across_files_in_original,
                "unexpected_duplicate_keys_across_files_in_mod": self.unexpected_duplicate_keys_across_files_in_mod,
            },
            ensure_ascii=False,
            indent=2,
        )

    def to_text(self) -> str:
        sep = "―" * 100
        parts: List[str] = [sep, "1) Nuovi file creati:"]

        if not self.new_files:
            parts.append("   —")
        else:
            for directory, files in sorted(self.new_files.items()):
                parts.append(f"   {directory}:")
                for file_name in sorted(files):
                    parts.append(f"     • {file_name}")

        parts += [sep, "2) Key aggiunte (posizioni nel nuovo ENG):"]
        if not self.added_keys:
            parts.append("   —")
        else:
            for file_name, items in sorted(self.added_keys.items()):
                parts.append(f"   {file_name}: [{', '.join(str(x) for x in items)}]")

        parts += [sep, "3) File spostati:"]
        if not self.moved_files:
            parts.append("   —")
        else:
            for old, new in sorted(self.moved_files):
                parts.append(f"   {old}  →  {new}")

        parts += [sep, "4) File eliminati perché rimossi dal nuovo ENG:"]
        if not self.deleted_files:
            parts.append("   —")
        else:
            for file_name in sorted(self.deleted_files):
                parts.append(f"   {file_name}")

        parts += [sep, "5) File orfani eliminati da mod_spanish:"]
        if not self.orphan_files_deleted:
            parts.append("   —")
        else:
            for file_name in sorted(self.orphan_files_deleted):
                parts.append(f"   {file_name}")

        parts += [sep, "6) Key eliminate dai file:"]
        if not self.deleted_keys:
            parts.append("   —")
        else:
            for file_name, keys in sorted(self.deleted_keys.items()):
                parts.append(f"   {file_name}: {', '.join(keys)}")

        parts += [sep, "7) Key modificate tra vecchio ENG e nuovo ENG:"]
        if not self.modified_keys:
            parts.append("   —")
        else:
            for file_name, data in sorted(self.modified_keys.items()):
                values = ", ".join(
                    f"{key}:{line_no}"
                    for key, line_no in sorted(data.items(), key=lambda item: item[1])
                )
                parts.append(f"   {file_name}: {values}")

        parts += [sep, "8) Righe malformate rimosse:"]
        if not self.removed_malformed:
            parts.append("   —")
        else:
            for file_name, rows in sorted(self.removed_malformed.items()):
                for row in rows:
                    parts.append(f"   {file_name}: {row['line']}: {row['text']}")

        parts += [sep, "9) Key duplicate nello stesso file collassate:"]
        if not self.duplicate_keys_collapsed:
            parts.append("   —")
        else:
            for file_name, data in sorted(self.duplicate_keys_collapsed.items()):
                values = ", ".join(f"{key}:{lines}" for key, lines in sorted(data.items()))
                parts.append(f"   {file_name}: {values}")

        parts += [sep, "10) Key duplicate tra file diversi già presenti nel nuovo ENG:"]
        if not self.duplicate_keys_across_files_in_original:
            parts.append("   —")
        else:
            for key, files in sorted(self.duplicate_keys_across_files_in_original.items()):
                parts.append(f"   {key}: {', '.join(files)}")

        parts += [sep, "11) Key duplicate tra file diversi NON previste dal nuovo ENG:"]
        if not self.unexpected_duplicate_keys_across_files_in_mod:
            parts.append("   —")
        else:
            for key, files in sorted(self.unexpected_duplicate_keys_across_files_in_mod.items()):
                parts.append(f"   {key}: {', '.join(files)}")

        parts.append(sep)
        return "\n".join(parts)


# ─────────────────────────────────────────────────────────────────────────────
# Merger / Sync
# ─────────────────────────────────────────────────────────────────────────────
@dataclass
class LocalizationMerger:
    mod_spanish: Path
    base_old_eng: Path
    base_new_eng: Path
    protected_files: Set[str] = field(default_factory=set)
    strict_sync_files: bool = True

    report: Report = field(default_factory=Report, init=False)
    mod_root: str = field(init=False)

    def run(self) -> Report:
        self.mod_spanish = self.mod_spanish.expanduser().resolve()
        self.base_old_eng = self.base_old_eng.expanduser().resolve()
        self.base_new_eng = self.base_new_eng.expanduser().resolve()
        self.mod_root = self.mod_spanish.name

        self._validate_roots()

        old_files = _scan(self.base_old_eng, f"*{ENG_SUFFIX}")
        new_files = _scan(self.base_new_eng, f"*{ENG_SUFFIX}")

        old_rel = _rel_set(old_files, self.base_old_eng)
        new_rel = _rel_set(new_files, self.base_new_eng)
        expected_spa_rel = {_eng_to_spa_rel(path) for path in new_rel}

        common = old_rel & new_rel
        new_only = set(new_rel - old_rel)
        deleted_eng_rel = set(old_rel - new_rel)

        moved_pairs = self._detect_moved_pairs(old_rel=old_rel, new_rel=new_rel, common=common)
        moved_new_to_old = {new: old for old, new in moved_pairs}
        moved_old_to_new = {old: new for old, new in moved_pairs}

        # Prima sposta eventuali file tradotti corrispondenti a file spostati nell'originale.
        self._apply_moved_pairs(moved_pairs)

        # I file spostati non sono nuovi file da creare da zero.
        for _, new_path in moved_pairs:
            new_only.discard(new_path)

        # Sincronizza ogni file previsto dal nuovo ENG.
        for rel in sorted(new_rel):
            self._sync_one_file(
                rel=rel,
                old_rel=old_rel,
                new_only=new_only,
                moved_new_to_old=moved_new_to_old,
            )

        # Pulizia rigida: elimina da mod_spanish qualunque file non previsto dal nuovo ENG.
        if self.strict_sync_files:
            self._delete_orphan_spanish_files(
                expected_spa_rel=expected_spa_rel,
                deleted_eng_rel=deleted_eng_rel,
                moved_old_to_new=moved_old_to_new,
            )

        self._report_cross_file_duplicates(new_rel=new_rel, expected_spa_rel=expected_spa_rel)
        return self.report

    def _validate_roots(self) -> None:
        missing: List[str] = []

        if not self.mod_spanish.is_dir():
            missing.append(f"mod_spanish non esiste o non è una cartella: {self.mod_spanish}")

        if not self.base_old_eng.is_dir():
            missing.append(f"base_old_english non esiste o non è una cartella: {self.base_old_eng}")

        if not self.base_new_eng.is_dir():
            missing.append(f"base_new_english non esiste o non è una cartella: {self.base_new_eng}")

        if missing:
            raise FileNotFoundError("\n".join(missing))

    def _is_protected(self, spa_rel: Path) -> bool:
        # Compatibilità: puoi proteggere solo il nome file oppure il path relativo Windows/Linux.
        rel_win = _path_win(spa_rel)
        rel_posix = str(spa_rel).replace("\\", "/")
        return spa_rel.name in self.protected_files or rel_win in self.protected_files or rel_posix in self.protected_files

    def _detect_moved_pairs(
        self,
        old_rel: Set[Path],
        new_rel: Set[Path],
        common: Set[Path],
    ) -> List[Tuple[Path, Path]]:
        """
        Rileva file spostati usando il basename.
        È intenzionalmente conservativo: se ci sono più file con lo stesso nome, accoppia in ordine.
        """
        old_by_name: Dict[str, List[Path]] = {}
        new_by_name: Dict[str, List[Path]] = {}

        for path in old_rel:
            old_by_name.setdefault(path.name, []).append(path)

        for path in new_rel:
            new_by_name.setdefault(path.name, []).append(path)

        moved_pairs: List[Tuple[Path, Path]] = []

        for file_name in sorted(set(old_by_name) & set(new_by_name)):
            old_candidates = sorted(path for path in old_by_name[file_name] if path not in common)
            new_candidates = sorted(path for path in new_by_name[file_name] if path not in common)

            for old_path, new_path in zip(old_candidates, new_candidates):
                moved_pairs.append((old_path, new_path))

        self.report.moved_files = [
            (
                _with_root(self.mod_root, _path_win(_eng_to_spa_rel(old_path))),
                _with_root(self.mod_root, _path_win(_eng_to_spa_rel(new_path))),
            )
            for old_path, new_path in moved_pairs
        ]

        return moved_pairs

    def _apply_moved_pairs(self, moved_pairs: Sequence[Tuple[Path, Path]]) -> None:
        for old_eng_rel, new_eng_rel in moved_pairs:
            old_spa_rel = _eng_to_spa_rel(old_eng_rel)
            new_spa_rel = _eng_to_spa_rel(new_eng_rel)

            if self._is_protected(old_spa_rel):
                continue

            old_spa_path = self.mod_spanish / old_spa_rel
            new_spa_path = self.mod_spanish / new_spa_rel

            if not old_spa_path.exists():
                continue

            _ensure_parent(new_spa_path)

            # Se il nuovo percorso non esiste, sposta la traduzione vecchia.
            # Se esiste già, non sovrascrive: il vecchio verrà eliminato come orfano/rimosso.
            if not new_spa_path.exists():
                old_spa_path.replace(new_spa_path)

    def _sync_one_file(
        self,
        rel: Path,
        old_rel: Set[Path],
        new_only: Set[Path],
        moved_new_to_old: Dict[Path, Path],
    ) -> None:
        new_eng_path = self.base_new_eng / rel
        new_eng = LocFile.load(new_eng_path)

        old_candidate_rel = moved_new_to_old.get(rel, rel)
        old_eng = LocFile.load(self.base_old_eng / old_candidate_rel) if old_candidate_rel in old_rel else None

        template_text = _safe_read_text(new_eng_path)
        template_eol = _detect_eol(template_text)
        template_lines = template_text.splitlines(keepends=True)

        key_linenos = self._extract_key_linenos(template_lines)

        spa_rel = _eng_to_spa_rel(rel)
        spa_path = self.mod_spanish / spa_rel
        file_key = _with_root(self.mod_root, _path_win(spa_rel))

        spa = LocFile.load(spa_path)

        if rel in new_only:
            self._register_new_file(spa_rel)

        added_keys = [key for key in new_eng.unique_keys() if key not in spa.index]
        deleted_keys = [key for key in spa.unique_keys() if key not in new_eng.index]

        modified_keys: List[str] = []
        if old_eng is not None:
            modified_keys = [
                key
                for key in new_eng.unique_keys()
                if key in old_eng.index and old_eng.value_changed(new_eng, key)
            ]

        self._register_key_reports(
            file_key=file_key,
            added_keys=added_keys,
            deleted_keys=deleted_keys,
            modified_keys=modified_keys,
            new_eng=new_eng,
            key_linenos=key_linenos,
        )

        if spa.malformed:
            self.report.removed_malformed[file_key] = [
                {"line": line_no, "text": text}
                for line_no, text in spa.malformed
            ]

        if spa.duplicates:
            self.report.duplicate_keys_collapsed[file_key] = {
                key: list(lines)
                for key, lines in spa.duplicates
            }

        if spa_path.exists():
            self._rewrite_spanish_using_template(
                spa_path=spa_path,
                template_lines=template_lines,
                template_eol=template_eol,
            )
        else:
            self._create_from_english(new_eng_path, spa_path)

    @staticmethod
    def _extract_key_linenos(template_lines: Sequence[str]) -> Dict[str, int]:
        key_linenos: Dict[str, int] = {}

        for line_no, raw_line in enumerate(template_lines, start=1):
            stripped = raw_line.strip()
            match = KEY_RE.match(stripped) if stripped and not stripped.startswith("#") else None
            if match:
                key_linenos[match.group(1)] = line_no

        return key_linenos

    def _register_new_file(self, spa_rel: Path) -> None:
        dir_rel = "" if str(spa_rel.parent) == "." else _path_win(spa_rel.parent)
        dir_key = _with_root(self.mod_root, dir_rel)
        self.report.new_files.setdefault(dir_key, []).append(spa_rel.name)

    def _register_key_reports(
        self,
        file_key: str,
        added_keys: Sequence[str],
        deleted_keys: Sequence[str],
        modified_keys: Sequence[str],
        new_eng: LocFile,
        key_linenos: Dict[str, int],
    ) -> None:
        positions = sorted(
            line_no
            for key in added_keys
            if (line_no := key_linenos.get(key)) is not None
        )

        compact_positions: List[Union[int, str]] = []
        for start, end in _group_contiguous(positions):
            compact_positions.append(start if start == end else f"{start}-{end}")

        if compact_positions:
            self.report.added_keys[file_key] = compact_positions

        if deleted_keys:
            self.report.deleted_keys[file_key] = list(deleted_keys)

        if modified_keys:
            self.report.modified_keys[file_key] = {
                key: key_linenos.get(key, new_eng.index[key] + 1)
                for key in modified_keys
            }

        added_for_plan = [
            key
            for key in added_keys
            if not _is_placeholder_only_line(new_eng.line_for(key) or "")
        ]

        modified_for_plan = [
            key
            for key in modified_keys
            if not _is_placeholder_only_line(new_eng.line_for(key) or "")
        ]

        if added_for_plan or modified_for_plan:
            self.report.translation_plan.append(
                {
                    "file": file_key,
                    "added_keys": added_for_plan,
                    "modified_keys": modified_for_plan,
                }
            )

    def _delete_orphan_spanish_files(
        self,
        expected_spa_rel: Set[Path],
        deleted_eng_rel: Set[Path],
        moved_old_to_new: Dict[Path, Path],
    ) -> None:
        """
        Punto fondamentale per il tuo problema:
        elimina da mod_spanish tutti i *_l_spanish.yml che non hanno equivalente
        *_l_english.yml nella nuova versione inglese.
        """
        mod_files = _scan(self.mod_spanish, f"*{SPA_SUFFIX}")
        mod_rel = _rel_set(mod_files, self.mod_spanish)

        orphan_rel = sorted(mod_rel - expected_spa_rel)

        for spa_rel in orphan_rel:
            if self._is_protected(spa_rel):
                continue

            spa_path = self.mod_spanish / spa_rel
            spa_path.unlink(missing_ok=True)

            file_key = _with_root(self.mod_root, _path_win(spa_rel))
            eng_rel = _spa_to_eng_rel(spa_rel)

            if eng_rel in deleted_eng_rel or eng_rel in moved_old_to_new:
                self.report.deleted_files.append(file_key)
            else:
                self.report.orphan_files_deleted.append(file_key)

        self._delete_empty_dirs(self.mod_spanish)

    @staticmethod
    def _delete_empty_dirs(root: Path) -> None:
        for path in sorted((p for p in root.rglob("*") if p.is_dir()), reverse=True):
            try:
                path.rmdir()
            except OSError:
                pass

    def _report_cross_file_duplicates(self, new_rel: Set[Path], expected_spa_rel: Set[Path]) -> None:
        original_dupes = self._collect_cross_file_duplicates(
            root=self.base_new_eng,
            rel_files=new_rel,
            root_name="NEW_ENG",
        )

        final_mod_rel = {
            spa_rel
            for spa_rel in expected_spa_rel
            if (self.mod_spanish / spa_rel).exists()
        }

        mod_dupes = self._collect_cross_file_duplicates(
            root=self.mod_spanish,
            rel_files=final_mod_rel,
            root_name=self.mod_root,
        )

        self.report.duplicate_keys_across_files_in_original = original_dupes
        original_duplicate_keys = set(original_dupes)

        self.report.unexpected_duplicate_keys_across_files_in_mod = {
            key: files
            for key, files in sorted(mod_dupes.items())
            if key not in original_duplicate_keys
        }

    @staticmethod
    def _collect_cross_file_duplicates(
        root: Path,
        rel_files: Set[Path],
        root_name: str,
    ) -> Dict[str, List[str]]:
        key_to_files: Dict[str, Set[str]] = {}

        for rel in sorted(rel_files):
            loc = LocFile.load(root / rel)
            file_key = _with_root(root_name, _path_win(rel))

            for key in loc.unique_keys():
                key_to_files.setdefault(key, set()).add(file_key)

        return {
            key: sorted(files)
            for key, files in sorted(key_to_files.items())
            if len(files) > 1
        }

    # ─────────────────────────────────────────────────────────────────────────
    # Writer
    # ─────────────────────────────────────────────────────────────────────────
    def _create_from_english(self, eng_path: Path, spa_path: Path) -> None:
        src = _safe_read_text(eng_path)
        eol = _detect_eol(src)
        lines = src.splitlines(keepends=True)

        if not lines:
            return

        lines[0] = HEADER_SPA + (eol if lines[0].endswith(("\r", "\n")) else "")

        _ensure_parent(spa_path)
        spa_path.write_text("".join(lines), encoding="utf-8-sig")

    def _rewrite_spanish_using_template(
        self,
        spa_path: Path,
        template_lines: Sequence[str],
        template_eol: str,
    ) -> None:
        spa = LocFile.load(spa_path)

        out: List[str] = [HEADER_SPA + template_eol]

        # Copia SOLO il template del nuovo ENG.
        # Risultato: qualunque file/key extra non prevista dall'originale nuovo sparisce.
        for raw_line in template_lines[1:]:
            stripped = raw_line.strip()
            match = KEY_RE.match(stripped) if stripped and not stripped.startswith("#") else None

            if not match:
                out.append(self._normalize_output_line(raw_line, template_eol))
                continue

            key = match.group(1)
            source_line = spa.line_for(key) or raw_line
            out.append(self._normalize_output_line(source_line, template_eol))

        _ensure_parent(spa_path)
        spa_path.write_text("".join(out), encoding="utf-8-sig")

    @staticmethod
    def _normalize_output_line(line: str, eol: str) -> str:
        return line.rstrip("\r\n") + eol


# ─────────────────────────────────────────────────────────────────────────────
# Config
# ─────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Config:
    mod_spanish: Path
    base_old_english: Path
    base_new_english: Path
    report_format: str = "json"
    protected_files: List[str] = field(default_factory=list)
    strict_sync_files: bool = True

    @classmethod
    def load(cls, cfg_path: Path) -> "Config":
        data = json.loads(cfg_path.read_text(encoding="utf-8"))

        return cls(
            mod_spanish=Path(data["mod_spanish"]),
            base_old_english=Path(data["base_old_english"]),
            base_new_english=Path(data["base_new_english"]),
            report_format=str(data.get("report_format", "json")).lower(),
            protected_files=list(data.get("protected_files", [])),
            strict_sync_files=bool(data.get("strict_sync_files", True)),
        )


def _write_outputs(cfg_path: Path, cfg: Config, report: Report) -> None:
    report_path = cfg_path.with_name(
        "merge_report.txt" if cfg.report_format == "txt" else "merge_report.json"
    )

    report_path.write_text(
        report.to_text() if cfg.report_format == "txt" else report.to_json(),
        encoding="utf-8",
    )

    print(f"Report: {report_path}")

    plan_path = cfg_path.with_name("translation_plan.json")
    plan_path.write_text(
        json.dumps(report.translation_plan, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(f"Piano traduzioni: {plan_path}")

    to_translate_path = cfg_path.with_name("to_translate.txt")
    to_translate_lines = _build_to_translate_lines(cfg=cfg, report=report)
    to_translate_path.write_text("\n".join(to_translate_lines), encoding="utf-8")

    print(f"Stringhe inglesi da tradurre: {to_translate_path}")


def _build_to_translate_lines(cfg: Config, report: Report) -> List[str]:
    mod_root = cfg.mod_spanish.name
    output: List[str] = []

    for entry in report.translation_plan:
        file_key = str(entry["file"])
        added_keys = list(entry.get("added_keys", []))
        modified_keys = list(entry.get("modified_keys", []))

        prefix = mod_root + "\\"
        rel_spa_raw = file_key[len(prefix) :] if file_key.startswith(prefix) else file_key

        spa_rel = Path(rel_spa_raw)
        eng_rel = _spa_to_eng_rel(spa_rel)
        eng_path = cfg.base_new_english / eng_rel
        eng_loc = LocFile.load(eng_path)

        # Ordine deterministico: prima le nuove, poi quelle modificate.
        for key in added_keys + modified_keys:
            line = eng_loc.line_for(str(key))
            if line and not _is_placeholder_only_line(line):
                output.append(line.rstrip("\r\n"))

    return output


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────
def main() -> None:
    script_dir = Path(__file__).resolve().parent
    cfg_path = script_dir / "config.json"

    if not cfg_path.exists():
        example = {
            "mod_spanish": r"D:\Traduzioni\AGOT-ITA\AGOT-ITA\localization\replace\spanish\agot",
            "base_old_english": r"D:\Traduzioni\AGOT-ITA\agot_VERSIONE_VECCHIA\replace\english\agot",
            "base_new_english": r"D:\Traduzioni\AGOT-ITA\agot_VERSIONE_NUOVA\replace\english\agot",
            "report_format": "json",
            "strict_sync_files": True,
            "protected_files": ["it_custom_loc_l_spanish.yml"],
        }

        raise FileNotFoundError(
            f"config.json non trovato in {script_dir}.\n"
            f"Esempio:\n{json.dumps(example, ensure_ascii=False, indent=2)}"
        )

    cfg = Config.load(cfg_path)

    merger = LocalizationMerger(
        mod_spanish=cfg.mod_spanish,
        base_old_eng=cfg.base_old_english,
        base_new_eng=cfg.base_new_english,
        protected_files=set(cfg.protected_files),
        strict_sync_files=cfg.strict_sync_files,
    )

    report = merger.run()
    _write_outputs(cfg_path=cfg_path, cfg=cfg, report=report)


if __name__ == "__main__":
    main()
