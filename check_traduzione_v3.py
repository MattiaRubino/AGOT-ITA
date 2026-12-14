from __future__ import annotations

import sys
import csv
from pathlib import Path
from dataclasses import dataclass, field
from typing import List, Tuple, Set, Iterable
import argparse
from functools import lru_cache

__all__ = ["LocalizationValidator"]

# ───────────────────────── helper ─────────────────────────

def _scan(root: Path, pattern: str) -> Set[Path]:
    return set(root.rglob(pattern))

# ───────────────────── validator class ────────────────────

@dataclass
class LocalizationValidator:
    span_dir: Path
    eng_dir: Path
    export_csv: Path | None = None

    report_spanish_orphans: bool = False  # if True, also report spanish files missing an english twin

    _span: Set[Path] = field(init=False, repr=False)
    _eng: Set[Path] = field(init=False, repr=False)

    # ───────────────────────── construction ─────────────────────────
    def __post_init__(self) -> None:
        self.span_dir = self.span_dir.expanduser().resolve()
        self.eng_dir = self.eng_dir.expanduser().resolve()
        if not self.span_dir.is_dir() or not self.eng_dir.is_dir():
            raise NotADirectoryError("Invalid directory paths provided")
        self._span = _scan(self.span_dir, "*_l_spanish.yml")
        self._eng = _scan(self.eng_dir, "*_l_english.yml")

    # ────────────────────── internals ──────────────────────
    @staticmethod
    def _swap(path: Path, old: str, new: str) -> Path:
        return path.with_name(path.name.replace(old, new))

    @staticmethod
    @lru_cache(maxsize=None)
    def _keys(path: Path, ignore: str) -> Tuple[str, ...]:
        keys: List[str] = []
        with path.open(encoding="utf-8") as fh:
            next(fh, None)  # skip first line
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if ':' in line:
                    k = line.split(':', 1)[0].strip()
                    if k != ignore:
                        keys.append(k)
        return tuple(keys)

    # ───────────────────── public helpers ─────────────────────
    def header_errors(self) -> List[Path]:
        return [p for p in self._span if "l_spanish:" not in p.open(encoding="utf-8").readline()]

    def twin_mismatch(self) -> Tuple[List[Path], List[Path]]:
        eng_rel = {e.relative_to(self.eng_dir) for e in self._eng}
        spa_rel = {s.relative_to(self.span_dir) for s in self._span}
        miss_eng = [e for e in self._eng if self._swap(e.relative_to(self.eng_dir), "_l_english.yml", "_l_spanish.yml") not in spa_rel]
        miss_spa = [s for s in self._span if self._swap(s.relative_to(self.span_dir), "_l_spanish.yml", "_l_english.yml") not in eng_rel]
        return miss_eng, miss_spa

    def key_diff(self) -> List[Tuple[Path, Path, List[str]]]:
        diffs: List[Tuple[Path, Path, List[str]]] = []
        for e in self._eng:
            rel = e.relative_to(self.eng_dir)
            spa_path = self.span_dir / self._swap(rel, "_l_english.yml", "_l_spanish.yml")
            if not spa_path.exists():
                continue
            miss = [k for k in self._keys(e, "l_english") if k not in self._keys(spa_path, "l_spanish")]
            if miss:
                diffs.append((e, spa_path, miss))
        return diffs

    # ───────────────────── summary / main ─────────────────────
    def summary(self) -> None:
        print("―" * 100)
        print("📂 English root:", self.eng_dir)
        print("📂 Spanish root:", self.span_dir)
        print("―" * 100)

        # ── header check ──
        bad_header = self.header_errors()
        if bad_header:
            print(f"❌ {len(bad_header)} spanish file(s) without header(non iniziano con spanish):")
            for p in bad_header:
                print("   •", p)
        else:
            print("✅ All spanish files have the correct header.")

        miss_eng, miss_spa = self.twin_mismatch()

        # By default we validate only that every English file has a Spanish twin.
        # Spanish-only files are ignored unless report_spanish_orphans=True.
        has_twin_errors = bool(miss_eng) or (self.report_spanish_orphans and bool(miss_spa))

        if has_twin_errors:
            print("❌ Twin-file mismatch:")
            if miss_eng:
                print(f"   • {len(miss_eng)} english without spanish twin")
                for p in miss_eng:
                    print("     –", p)
            if self.report_spanish_orphans and miss_spa:
                print(f"   • {len(miss_spa)} spanish without english twin")
                for p in miss_spa:
                    print("     –", p)
        else:
            print("✅ English twins OK (only english→spanish checked).")

        diffs = self.key_diff()
        if not diffs:
            print("✅ All keys present in spanish copies.")
            print("―" * 100)
            return

        print(f"❌ {len(diffs)} file(s) with missing keys.\n")

        # sort for deterministic order (by english path)
        diffs.sort(key=lambda t: str(t[0]))

        total = len(diffs)
        # optional CSV export
        if self.export_csv:
            with self.export_csv.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(["english_file", "spanish_file", "missing_key"])
                for e_path, s_path, miss in diffs:
                    for k in miss:
                        writer.writerow([str(e_path), str(s_path), k])
            print(f"📄 CSV diff written to {self.export_csv}\n")

        # pretty print with full paths
        for idx, (eng_full, spa_full, miss) in enumerate(diffs, 1):
            print("─" * 100)
            print(f"[{idx}/{total}] English: {eng_full}")
            print(f"           Spanish: {spa_full}")
            print("           Missing keys:")
            for k in miss:
                print(f"             • {k}")
        print("─" * 100)
        print("―" * 100)

    # iterator
    def __iter__(self) -> Iterable[Tuple[Path, Path, List[str]]]:
        yield from self.key_diff()

# ───────────────────────────── CLI ───────────────────────────

def _main(argv: List[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Compare CK3 localisation folders (english vs spanish).")
    p.add_argument("--check-spanish-orphans", action="store_true", help="also report spanish files missing an english twin")
    p.add_argument("spanish", nargs="?", type=Path)
    p.add_argument("english", nargs="?", type=Path)
    p.add_argument("--csv", type=Path, help="export missing keys to CSV file")
    ns = p.parse_args(argv)

    # default paths (edit as needed)
    span_default = Path(r"D:\Traduzioni\AGOT-ITA\AGOT-ITA\localization\spanish\agot")
    eng_default = Path(r"D:\Traduzioni\AGOT-ITA\AGOT_files_0_5_2_1\english\agot")

    span_default = Path(r"D:\Traduzioni\AGOT-ITA\AGOT-ITA\localization\replace\spanish")
    eng_default = Path(r"D:\Traduzioni\AGOT-ITA\AGOT_files_0_5_2_1\replace\english")

    # span_default = Path(r"D:\Traduzioni\AGOT-ITA\AGOT-ITA\localization\replace\spanish")
    # eng_default = Path(r"D:\Traduzioni\AGOT-ITA\agot_0_4_37\replace\english")

    #span_default = Path(r"D:\Program Files (x86)\Steam\steamapps\workshop\content\1158310\2262243033\localization\spanish")
    #span_default = Path(r"D:\MY_PROG_PY\CK3_ITA\ck3_traduzione\localization\spanish")
    #span_default = Path(r"D:\Traduzioni\CK3-traduzione-ita\localization\spanish")

    #eng_default = Path(r"D:\Program Files (x86)\Steam\steamapps\common\Crusader Kings III\game\localization\english")
    # 
    ####agot+
    # span_default = Path(r"D:\Traduzioni\AGOT+\AGOT+\localization\spanish")
    # eng_default = Path(r"D:\Program Files (x86)\Steam\steamapps\workshop\content\1158310\2950245430\localization\english")
    # 
    # span_default = Path(r"D:\Traduzioni\AGOT+\AGOT+\localization\replace")
    # eng_default = Path(r"D:\Program Files (x86)\Steam\steamapps\workshop\content\1158310\2950245430\localization\\replace")
    # 
    #######
    # span_default = Path(r"D:\Traduzioni\CK3-traduzione-ita\localization\spanish")
    # eng_default = Path(r"D:\Program Files (x86)\Steam\steamapps\common\Crusader Kings III\game\localization\english")

    span = ns.spanish or span_default
    eng = ns.english or eng_default

    LocalizationValidator(span, eng, export_csv=ns.csv, report_spanish_orphans=ns.check_spanish_orphans).summary()


if __name__ == "__main__":
    _main()
