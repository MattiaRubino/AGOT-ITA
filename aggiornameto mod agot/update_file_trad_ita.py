#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
update_agot_translation.py  – directory version (no backup)

Aggiorna *in place* tutti i file `.yml` presenti in CURRENT_TRANSLATION_DIR
(raccolti ricorsivamente) fondendoli con l’omonimo file – stesso percorso relativo –
presente in ITALIAN_TRANSLATION_DIR.

✔ Ricerca ricorsiva con rglob('*.yml')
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
CURRENT_TRANSLATION_DIR = Path(r"D:\MY_PROG_PY\Check_traduzione\aggiornameto mod agot\current_trad_agot\spanish")
ITALIAN_TRANSLATION_DIR = Path(r"D:\MY_PROG_PY\Check_traduzione\aggiornameto mod agot\traduzione_ita\spanish")
# ------------------------------------------------------------------

# pattern chiave:0 "valore"
KEY_LINE_PATTERN = re.compile(r'^\s*([^:\s]+):\d+\s+"')
# header localizzazione (gestisce eventuale BOM e spazi)
HEADER_PATTERN   = re.compile(r'^[\ufeff\s]*l_[a-z]+:')

# ---------------------------------------------------------------
# CHIAVI DA IGNORARE SEMPRE (non saranno copiate nel merge)
EXCLUDED_KEYS: Set[str] = {
    "culture_parameter_silk_road_innovation_parameter",
    "tgp_dynastic_cycle_events.0040.t",
    "tgp_dynastic_cycle_events.0040.desc",
    "tgp_dynastic_cycle_events.0040.a",
    "tgp_dynastic_cycle_events.0040.b",
    "tgp_dynastic_cycle_events.0040.c",
    "tgp_silk_road_advancement_modifier",
    "tgp_silk_road_advancement_modifier_desc",
    "great_project_grand_campaign_project_contribution_name_attack_1",
    "great_project_grand_campaign_project_contribution_name_attack_2",
    "great_project_grand_campaign_project_contribution_name_attack_3",
    "great_project_grand_campaign_project_contribution_name_attack_4",
    "great_project_grand_campaign_project_contribution_name_attack_5",
    "great_project_grand_campaign_project_contribution_name_attack_6",
    "great_project_grand_campaign_project_contribution_name_attack_7",
    "great_project_grand_campaign_project_contribution_name_attack_8",
    "great_project_grand_campaign_project_contribution_name_attack_9",
    "great_project_grand_campaign_project_contribution_name_attack_10",
    "great_project_grand_campaign_project_contribution_name_attack_11",
    "great_project_grand_campaign_project_contribution_name_attack_12",
    "great_project_grand_campaign_project_contribution_name_attack_13",
    "great_project_grand_campaign_project_contribution_name_attack_14",
    "great_project_grand_campaign_project_contribution_name_attack_15",
    "great_project_grand_campaign_project_contribution_name_attack_16",
    "great_project_grand_campaign_project_contribution_name_attack_17",
    "great_project_grand_campaign_project_contribution_name_attack_18",
    "great_project_grand_campaign_project_contribution_name_attack_19",
    "great_project_grand_campaign_project_contribution_name_attack_20",

    "grand_campaign_attack_1",
    "grand_campaign_attack_2",
    "grand_campaign_attack_3",
    "grand_campaign_attack_4",
    "grand_campaign_attack_5",
    "grand_campaign_attack_6",
    "grand_campaign_attack_7",
    "grand_campaign_attack_8",
    "grand_campaign_attack_9",
    "grand_campaign_attack_10",
    "grand_campaign_attack_11",
    "grand_campaign_attack_12",
    "grand_campaign_attack_13",
    "grand_campaign_attack_14",
    "grand_campaign_attack_15",
    "grand_campaign_attack_16",
    "grand_campaign_attack_17",
    "grand_campaign_attack_18",
    "grand_campaign_attack_19",
    "grand_campaign_attack_20",

    "powder_magazine_1_effect_desc",
    "powder_magazine_2_effect_desc",
    "powder_magazine_3_effect_desc",
    "court_position_liege_is_advancement",
    "court_position_poet_is_advancement",
    "investiture_politics_yes_short",
    "investiture_politics_yes",
    "investiture_politics_yes_desc",
    "investiture_politics_no",
    "FRAME_MOVEMENT_COMMON",
    "FRAME_MOVEMENT_COMMON_WITH_LEADER",
    "FRAME_MOVEMENT_LEADER",
    "FRAME_ADVANCEMENT_MOVEMENT",
    "FRAME_EXPANSION_MOVEMENT",
    "FRAME_CONSERVATIVE_MOVEMENT",
    "FRAME_PRO_HEGEMON_MOVEMENT",
    "FRAME_UNDECIDED_MOVEMENT",
    "court_position_varangian_trait",
    "varangian_interesting_desc",
    "curse_gods_wounds",
    "fp2_yearly.4008.desc.basque.a",
    "fp2_yearly.4008.desc.basque.b",
    "fp2_yearly.4008.desc.galician.a",
    "fp2_yearly.4008.desc.galician.b",
    "fp2_yearly.4008.desc.castilian.a",
    "fp2_yearly.4008.desc.castilian.b",
    "fp2_yearly.4008.desc.catalan.a",
    "fp2_yearly.4008.desc.catalan.b",
    "fp2_yearly.4008.desc.aragonese.a",
    "fp2_yearly.4008.desc.aragonese.b",
    "fp2_yearly.4008.desc.spain.a",
    "fp2_yearly.4008.desc.spain.b",
    "fp2_yearly.4008.desc.spain.c",
"fp2_secure_mediterranean.t",
    "fp2_secure_mediterranean.desc",
    "fp2_secure_mediterranean.tip",
  "council_of_toledo_decision_title",
  "council_of_toledo_decision_desc_count",
  "council_of_toledo_decision_desc",
  "council_of_toledo_decision_tooltip",
  "council_of_toledo_decision_confirm",
  "council_of_toledo_decision_toledo_holder_trigger",
  "council_of_toledo_decision_toledo_faith_trigger",
  "council_of_toledo_decision_catalyst_tt",
  "council_of_toledo_decision_tt",
  "fp2_other_decisions.0700.council",
  "fp2_other_decisions.0700.t",
  "fp2_other_decisions.0700.19",
  "fp2_other_decisions.0700.desc",
  "fp2_other_decisions.0700.a",
  "fp2_other_decisions.0700.b",
  "fp2_other_decisions.0700.b.success",
  "fp2_other_decisions.0700.b.failure",
  "fp2_other_decisions.0700.tt",
  "fp2_other_decisions.0701.t",
  "fp2_other_decisions.0701.opening.success",
  "fp2_other_decisions.0701.opening.failure",
  "fp2_other_decisions.0701.opening.catastrophe",
  "fp2_other_decisions.0701.opening",
  "fp2_other_decisions.0701.religious_head_bishop",
  "fp2_other_decisions.0701.powerful_bishop",
  "fp2_other_decisions.0701.saint_bishop",
  "fp2_other_decisions.0701.theologian_bishop",
  "fp2_other_decisions.0701.bad_bishop",
  "fp2_other_decisions.0701.senior_bishop",
  "fp2_other_decisions.0701.failure",
  "fp2_other_decisions.0701.desc",
  "fp2_other_decisions.0701.a",
  "fp2_other_decisions.0701.b",
  "fp2_other_decisions.0701.c",
  "fp2_other_decisions.0701.tt",
  "fp2_other_decisions.0702.t",
  "fp2_other_decisions.0702.19",
  "fp2_other_decisions.0702.opening",
  "fp2_other_decisions.0702.present",
  "fp2_other_decisions.0702.second_hand",
  "fp2_other_decisions.0702.conversion",
  "fp2_other_decisions.0702.reform",
  "fp2_other_decisions.0702.tolerance",
  "fp2_other_decisions.0702.rights",
  "fp2_other_decisions.0702.hof",
  "fp2_other_decisions.0702.pope",
  "fp2_other_decisions.0702.heresy",
  "fp2_other_decisions.0702.closing",
  "fp2_other_decisions.0702.a",
  "fp2_other_decisions.0702.b.hof",
  "fp2_other_decisions.0702.b",
  "council_of_toledo_ruler_effect_tt",
  "fp2_other_decisions.0703.t",
  "fp2_other_decisions.0703.war",
  "fp2_other_decisions.0703.control",
  "fp2_other_decisions.0703.desc",
  "fp2_other_decisions.0703.a",
  "fp2_other_decisions.0704.t",
  "fp2_other_decisions.0704.success",
  "fp2_other_decisions.0704.failure",
  "fp2_other_decisions.0704.a",
  "council_toledo_landed_desc",
  "council_toledo_unlanded_desc",
  "fp2_council_culture_tt",
  "fp2_council_opinion_mozarabic_effect_tt",
  "fp2_council_opinion_other_effect_tt",
  "fp2_council_conversion_modifier_tt",
  "fp2_council_heresies_modifier_tt",
  "excluded_from_council_toledo_tt",
  "fp2_council_end_tt",
  "fp2_small_council_modifier",
  "fp2_small_council_modifier_desc",
  "fp2_big_council_modifier",
  "fp2_big_council_modifier_desc",
  "fp2_disappointing_council_modifier",
  "fp2_disappointing_council_modifier_desc",
  "fp2_stifled_council_modifier",
  "fp2_stifled_council_modifier_desc",
  "fp2_council_conversion_modifier",
  "fp2_council_conversion_modifier_desc",
  "fp2_council_tolerance_modifier",
  "fp2_council_tolerance_modifier_desc",
  "fp2_council_reform_modifier",
  "fp2_council_reform_modifier_desc",
  "fp2_council_rights_modifier",
  "fp2_council_rights_modifier_desc",
  "fp2_council_hof_modifier",
  "fp2_council_hof_modifier_desc",
  "fp2_council_pope_modifier",
  "fp2_council_pope_modifier_desc",
  "fp2_council_heresy_modifier",
  "fp2_council_heresy_modifier_desc",
  "fp2_council_toledo_opinion",
  "fp2_excluded_from_council_toledo_opinion",
  "fp2_council_toledo_new_hof_opinion",
  "fp2_council_toledo_pope_opinion",
  "council_toledo_conversion_task_desc",
  "council_toledo_heresies_task_desc",
  "fervor_gain_council_toledo",
  "fp2_council_toledo_culture_acceptance_desc",
  "found_kingdom_toledo_decision_title",
  "found_kingdom_toledo_decision_desc",
  "found_kingdom_toledo_decision_confirm",
  "found_kingdom_toledo_decision_tooltip",
  "found_kingdom_toledo_culture_tt",
  "found_kingdom_toledo_faith_tt",
  "found_kingdom_toledo_duchy_tt",
  "found_kingdom_toledo_capital_tt",
  "fp2_other_decisions.1100.t",
  "fp2_other_decisions.1100.desc",
  "fp2_other_decisions.1100.a",
  "fp2_other_decisions.1101.desc",
  "fp2_other_decisions.1101.stolen",
  "fp2_other_decisions.1101.mozarab",
  "fp2_other_decisions.1101.a",
  "fp2_other_decisions.1101.b",
  "fp2_other_decisions.1101.c",
  "fp2_form_kingdom_toledo_modifier",
  "fp2_form_kingdom_toledo_modifier_desc",
  "warhorse.0003.desc",
  "warhorse.0003.llamrei",
  "warhorse.0003.sleipnir",
  "warhorse.0003.uchchaihshravas",
  "warhorse.0003.dadhi_kra",
  "warhorse.0003.devadatta",
  "warhorse.0003.keshi",
  "warhorse.0003.kanthaka",
  "warhorse.0003.burko",
  "warhorse.0003.aranjagaan",
  "warhorse.0003.haizum",
  "warhorse.0003.buraq",
  "warhorse.0003.balius",
  "warhorse.0003.xanthos",
  "warhorse.0003.boreas",
  "warhorse.0003.khiimori",
  "warhorse.0003.rlung_rta",
  "warhorse.0003.jonon_khar",
  "warhorse.0003.tulpar",
  "warhorse.0003.aranzhale",
  "warhorse.0003.oyomaa",
  "warhorse.0003.rakhsh",
"studied_the_battle_of_gaixia",
"studied_the_battle_of_red_cliffs",
"studied_the_battle_of_thermopylae",
"studied_the_battle_of_teutoburg_forest",
}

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


def merge_single_file(current: Path, official: Path):
    """Fonde e sovrascrive il file current con il contenuto di official."""
    cur_lines = current.read_text(encoding='utf-8').splitlines(keepends=True)
    custom_lines, custom_keys = extract_custom(cur_lines)

    off_lines = official.read_text(encoding='utf-8').splitlines(keepends=True)
    header, body = split_header_and_body(off_lines)
    body_filtered = filter_body(body, custom_keys)

    current.write_text(''.join([header] + custom_lines + ['\n'] + body_filtered),
                       encoding='utf-8')
    print(f'✓ Aggiornato {current.relative_to(CURRENT_TRANSLATION_DIR)}')


def main():
    if not CURRENT_TRANSLATION_DIR.is_dir():
        raise NotADirectoryError(CURRENT_TRANSLATION_DIR)
    if not ITALIAN_TRANSLATION_DIR.is_dir():
        raise NotADirectoryError(ITALIAN_TRANSLATION_DIR)

    yml_files = list(CURRENT_TRANSLATION_DIR.rglob('*.yml'))
    if not yml_files:
        print('Nessun file .yml trovato in CURRENT_TRANSLATION_DIR')
        return

    for cur in yml_files:
        rel_path = cur.relative_to(CURRENT_TRANSLATION_DIR)
        off = ITALIAN_TRANSLATION_DIR / rel_path
        if off.exists():
            try:
                merge_single_file(cur, off)
            except Exception as exc:
                print(f'⚠ Errore su {rel_path}: {exc}')
        else:
            print(f'• Nessun equivalente ufficiale per {rel_path}, saltato')


if __name__ == '__main__':
    main()
