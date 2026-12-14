from __future__ import annotations

import csv
from dataclasses import dataclass
from enum import StrEnum, auto
from pathlib import Path
from typing import Iterable


# =============================================================================
# CONFIG SCHIANTATA
# =============================================================================

ROOT_PATH = Path(
    r"D:\Traduzioni\AGOT-ITA\AGOT-ITA"
)

PATTERN = "*_l_spanish.yml"

AUTO_FIX_UTF8_NO_BOM = False
EXPORT_CSV = True
CSV_PATH = ROOT_PATH / "bom_report.csv"

UTF8_BOM = b"\xef\xbb\xbf"


# =============================================================================
# MODELLI
# =============================================================================

class BomStatus(StrEnum):
    OK_UTF8_BOM = auto()
    UTF8_NO_BOM = auto()
    UTF16_LE = auto()
    UTF16_BE = auto()
    INVALID_UTF8 = auto()
    READ_ERROR = auto()


@dataclass(frozen=True, slots=True)
class FileBomResult:
    path: Path
    status: BomStatus
    message: str = ""

    @property
    def ok(self) -> bool:
        return self.status == BomStatus.OK_UTF8_BOM


# =============================================================================
# LOGICA
# =============================================================================

def scan_files(root: Path, pattern: str) -> list[Path]:
    if not root.is_dir():
        raise NotADirectoryError(f"Cartella non valida: {root}")

    return sorted(path for path in root.rglob(pattern) if path.is_file())


def check_file_bom(path: Path) -> FileBomResult:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return FileBomResult(
            path=path,
            status=BomStatus.READ_ERROR,
            message=str(exc),
        )

    if raw.startswith(UTF8_BOM):
        try:
            raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            return FileBomResult(
                path=path,
                status=BomStatus.INVALID_UTF8,
                message=str(exc),
            )

        return FileBomResult(
            path=path,
            status=BomStatus.OK_UTF8_BOM,
        )

    if raw.startswith(b"\xff\xfe"):
        return FileBomResult(
            path=path,
            status=BomStatus.UTF16_LE,
            message="File UTF-16 LE, non UTF-8 BOM",
        )

    if raw.startswith(b"\xfe\xff"):
        return FileBomResult(
            path=path,
            status=BomStatus.UTF16_BE,
            message="File UTF-16 BE, non UTF-8 BOM",
        )

    try:
        raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return FileBomResult(
            path=path,
            status=BomStatus.INVALID_UTF8,
            message=str(exc),
        )

    return FileBomResult(
        path=path,
        status=BomStatus.UTF8_NO_BOM,
        message="UTF-8 valido ma senza BOM",
    )


def fix_utf8_no_bom(path: Path) -> None:
    """
    Aggiunge il BOM solo ai file già UTF-8 validi.
    Non prova a convertire ANSI / cp1252 / UTF-16.
    """
    text = path.read_text(encoding="utf-8")
    path.write_text(text, encoding="utf-8-sig")


def write_csv(results: Iterable[FileBomResult], csv_path: Path, root: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)

    with csv_path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(["status", "file", "message"])

        for result in results:
            try:
                relative_path = result.path.relative_to(root)
            except ValueError:
                relative_path = result.path

            writer.writerow(
                [
                    result.status.value,
                    str(relative_path),
                    result.message,
                ]
            )


def print_summary(results: list[FileBomResult], root: Path) -> None:
    ok_files = [result for result in results if result.ok]
    bad_files = [result for result in results if not result.ok]

    print("―" * 100)
    print(f"Root: {root}")
    print(f"Pattern: {PATTERN}")
    print(f"File controllati: {len(results)}")
    print(f"OK UTF-8 BOM: {len(ok_files)}")
    print(f"Problemi: {len(bad_files)}")
    print("―" * 100)

    if not bad_files:
        print("✅ Tutti i file sono UTF-8 BOM.")
        return

    grouped: dict[BomStatus, list[FileBomResult]] = {}

    for result in bad_files:
        grouped.setdefault(result.status, []).append(result)

    for status, items in grouped.items():
        print()
        print(f"❌ {status.value}: {len(items)} file")

        for item in items:
            try:
                relative_path = item.path.relative_to(root)
            except ValueError:
                relative_path = item.path

            message = f" — {item.message}" if item.message else ""
            print(f"   • {relative_path}{message}")

    print()
    print("⚠️ Ci sono file NON UTF-8 BOM.")


def main() -> None:
    root = ROOT_PATH.expanduser().resolve()

    files = scan_files(root, PATTERN)
    results = [check_file_bom(path) for path in files]

    if AUTO_FIX_UTF8_NO_BOM:
        fixed_count = 0

        for result in results:
            if result.status == BomStatus.UTF8_NO_BOM:
                fix_utf8_no_bom(result.path)
                fixed_count += 1

        print(f"🔧 File convertiti in UTF-8 BOM: {fixed_count}")

        results = [check_file_bom(path) for path in files]

    print_summary(results, root)

    if EXPORT_CSV:
        write_csv(results, CSV_PATH, root)
        print()
        print(f"📄 Report CSV scritto in: {CSV_PATH}")


if __name__ == "__main__":
    main()