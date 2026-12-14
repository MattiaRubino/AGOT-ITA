#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
update_agot_translation.py – directory sync version (no backup)

Sincronizza *in place* i file `.yml` prendendo come sorgente ITALIAN_TRANSLATION_DIR
(raccolti ricorsivamente) e scrivendoli in CURRENT_TRANSLATION_DIR mantenendo lo stesso
percorso relativo.

- Se il file esiste già in CURRENT_TRANSLATION_DIR: viene *fuso* con l’omonimo file ufficiale
  preservando i blocchi custom fra #start …agot… e #end …agot….
- Se il file NON esiste in CURRENT_TRANSLATION_DIR: viene *creato* copiando il contenuto
  ufficiale (filtrato da EXCLUDED_KEYS).

✔ Ricerca ricorsiva con rglob('*.yml') su ITALIAN_TRANSLATION_DIR
✔ Mantiene i blocchi fra #start …agot… e #end …agot…
✔ Inserisce i blocchi custom subito dopo l’intestazione l_xxx:
✔ Chiavi da escludere sempre definite in EXCLUDED_KEYS
✔ Sovrascrive senza backup
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, List, Set, Tuple

# ------------------------------------------------------------------
# PERCORSI DELLE CARTELLE
# ------------------------------------------------------------------
CURRENT_TRANSLATION_DIR = Path(r"D:\Traduzioni\AGOT-ITA\aggiornameto mod agot\current_trad_agot\spanish")
ITALIAN_TRANSLATION_DIR = Path(r"D:\Traduzioni\AGOT-ITA\aggiornameto mod agot\traduzione_ita\spanish")
# ------------------------------------------------------------------

# pattern chiave:0 "valore"
KEY_LINE_PATTERN = re.compile(r'^\s*([^:\s]+):\d+\s+\"')
# header localizzazione (gestisce eventuale BOM e spazi)
HEADER_PATTERN = re.compile(r'^[\ufeff\s]*l_[a-z]+:')

# ---------------------------------------------------------------
# CHIAVI DA IGNORARE SEMPRE (non saranno copiate nel merge)
EXCLUDED_KEYS: Set[str] = {}

# ---------------------------------------------------------------


def is_start(line: str) -> bool:
    l = line.strip().lower()
    return l.startswith('#start') and 'agot' in l


def is_end(line: str) -> bool:
    l = line.strip().lower()
    return l.startswith('#end') and 'agot' in l


def extract_custom(lines: List[str]) -> Tuple[List[str], Set[str]]:
    """Restituisce (righe custom indentate, set di chiavi custom)."""
    custom_lines: List[str] = []
    keys: Set[str] = set()
    in_block = False
    for ln in lines:
        if is_start(ln):
            in_block = True
        if in_block:
            indented = ' ' + ln.lstrip('\ufeff ').rstrip('\n')
            custom_lines.append(indented + '\n')
            m = KEY_LINE_PATTERN.match(ln)
            if m:
                keys.add(m.group(1))
            if is_end(ln):
                in_block = False
    return custom_lines, keys


def split_header_and_body(lines: List[str]) -> Tuple[str, List[str]]:
    """Divide header l_xxx: e resto del file."""
    for idx, ln in enumerate(lines):
        if HEADER_PATTERN.match(ln):
            return ln.rstrip('\n') + '\n', lines[idx + 1 :]
    # Fallback: prima riga considerata header
    return lines[0].rstrip('\n') + '\n', lines[1:]


def filter_body(body: Iterable[str], excluded: Set[str]) -> List[str]:
    """Rimuove dal corpo ufficiale le chiavi dei blocchi custom o in EXCLUDED_KEYS."""
    out: List[str] = []
    for ln in body:
        m = KEY_LINE_PATTERN.match(ln)
        if m:
            key = m.group(1)
            if key in excluded or key in EXCLUDED_KEYS:
                continue
        out.append(ln if ln.endswith('\n') else ln + '\n')
    return out


def merge_single_file(current: Path, official: Path) -> None:
    """Fonde e sovrascrive il file current con il contenuto di official."""
    cur_lines = current.read_text(encoding='utf-8').splitlines(keepends=True)
    custom_lines, custom_keys = extract_custom(cur_lines)

    off_lines = official.read_text(encoding='utf-8').splitlines(keepends=True)
    header, body = split_header_and_body(off_lines)
    body_filtered = filter_body(body, custom_keys)

    current.write_text(''.join([header] + custom_lines + ['\n'] + body_filtered), encoding='utf-8')


def create_from_official(dest: Path, official: Path) -> None:
    """Crea dest copiando official (filtrato da EXCLUDED_KEYS) e creando le directory."""
    off_lines = official.read_text(encoding='utf-8').splitlines(keepends=True)
    header, body = split_header_and_body(off_lines)
    body_filtered = filter_body(body, excluded=set())

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(''.join([header, '\n'] + body_filtered), encoding='utf-8')


def main() -> None:
    if not CURRENT_TRANSLATION_DIR.is_dir():
        raise NotADirectoryError(CURRENT_TRANSLATION_DIR)
    if not ITALIAN_TRANSLATION_DIR.is_dir():
        raise NotADirectoryError(ITALIAN_TRANSLATION_DIR)

    official_yml_files = list(ITALIAN_TRANSLATION_DIR.rglob('*.yml'))
    if not official_yml_files:
        print('Nessun file .yml trovato in ITALIAN_TRANSLATION_DIR')
        return

    updated = 0
    created = 0

    for off in official_yml_files:
        rel_path = off.relative_to(ITALIAN_TRANSLATION_DIR)
        cur = CURRENT_TRANSLATION_DIR / rel_path

        try:
            if cur.exists():
                merge_single_file(cur, off)
                updated += 1
                print(f'✓ Aggiornato {rel_path}')
            else:
                create_from_official(cur, off)
                created += 1
                print(f'+ Creato {rel_path}')
        except Exception as exc:
            print(f'⚠ Errore su {rel_path}: {exc}')

    # report file extra presenti in CURRENT ma non in ITALIAN (non vengono toccati)
    current_yml_files = set(CURRENT_TRANSLATION_DIR.rglob('*.yml'))
    official_rel = {p.relative_to(ITALIAN_TRANSLATION_DIR) for p in official_yml_files}
    extras = sorted(p.relative_to(CURRENT_TRANSLATION_DIR) for p in current_yml_files if p.relative_to(CURRENT_TRANSLATION_DIR) not in official_rel)
    if extras:
        print(f'• Extra in CURRENT non presenti in ITALIAN: {len(extras)} (non modificati)')
        for rp in extras:
            print(f'  - {rp}')

    print(f'\nDone. Aggiornati: {updated} | Creati: {created}')


if __name__ == '__main__':
    main()
