#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Set


ROOT_DIR = Path(r"D:\Traduzioni\AGOT-ITA\AGOT-ITA\localization\replace\spanish")

# Supporta sia:
#   key:0 "value"
# sia:
#   key: "value"
KEY_LINE_PATTERN = re.compile(r'^\s*([^:\s]+):\s*(?:\d+\s*)?"')


@dataclass(slots=True)
class FileStats:
    path: Path
    removed: int = 0
    changed: bool = False


def is_start(line: str) -> bool:
    normalized = line.strip().lower()
    return normalized.startswith("#start") and "agot" in normalized


def is_end(line: str) -> bool:
    normalized = line.strip().lower()
    return normalized.startswith("#end") and "agot" in normalized


def extract_key(line: str) -> str | None:
    match = KEY_LINE_PATTERN.match(line)
    return match.group(1) if match else None


def collect_custom_keys(lines: List[str]) -> Set[str]:
    custom_keys: Set[str] = set()
    in_block = False

    for line in lines:
        if is_start(line):
            in_block = True

        if in_block:
            key = extract_key(line)
            if key:
                custom_keys.add(key)

        if is_end(line):
            in_block = False

    return custom_keys


def remove_shadowed_outside_keys(lines: List[str]) -> tuple[List[str], int]:
    custom_keys = collect_custom_keys(lines)
    if not custom_keys:
        return lines, 0

    output: List[str] = []
    removed_count = 0
    in_block = False

    for line in lines:
        if is_start(line):
            in_block = True
            output.append(line if line.endswith("\n") else line + "\n")
            continue

        if is_end(line):
            output.append(line if line.endswith("\n") else line + "\n")
            in_block = False
            continue

        if in_block:
            output.append(line if line.endswith("\n") else line + "\n")
            continue

        key = extract_key(line)
        if key and key in custom_keys:
            removed_count += 1
            continue

        output.append(line if line.endswith("\n") else line + "\n")

    return output, removed_count


def process_file(path: Path) -> FileStats:
    original_lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    cleaned_lines, removed = remove_shadowed_outside_keys(original_lines)

    changed = cleaned_lines != original_lines
    if changed:
        path.write_text("".join(cleaned_lines), encoding="utf-8")

    return FileStats(path=path, removed=removed, changed=changed)


def main() -> None:
    if not ROOT_DIR.is_dir():
        raise NotADirectoryError(f"Cartella non valida: {ROOT_DIR}")

    yml_files = sorted(ROOT_DIR.rglob("*.yml"))
    if not yml_files:
        print("Nessun file .yml trovato.")
        return

    processed = 0
    changed_files = 0
    total_removed = 0
    changed_details: List[FileStats] = []

    print(f"Scansione cartella: {ROOT_DIR}")
    print(f"File trovati: {len(yml_files)}\n")

    for file_path in yml_files:
        try:
            stats = process_file(file_path)
            processed += 1
            total_removed += stats.removed

            if stats.changed:
                changed_files += 1
                changed_details.append(stats)
                rel = file_path.relative_to(ROOT_DIR)
                print(f"✓ Pulito: {rel} | righe rimosse: {stats.removed}")

        except Exception as exc:
            rel = file_path.relative_to(ROOT_DIR)
            print(f"⚠ Errore su {rel}: {exc}")

    print("\n" + "=" * 80)
    print("Operazione completata")
    print(f"File processati: {processed}")
    print(f"File modificati: {changed_files}")
    print(f"Righe duplicate fuori blocco rimosse: {total_removed}")
    print("=" * 80)

    if changed_details:
        print("\nDettaglio file modificati:")
        for stats in changed_details:
            rel = stats.path.relative_to(ROOT_DIR)
            print(f" - {rel} -> rimosse {stats.removed} righe")


if __name__ == "__main__":
    main()