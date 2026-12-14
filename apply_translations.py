from __future__ import annotations
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, DefaultDict
from collections import defaultdict

SPA_SUFFIX = "_l_spanish.yml"
KEY_RE = re.compile(r'^\s*([A-Za-z0-9_.:\-]+)\s*:\s*(.*?)(\s+#.*)?\s*$')
EOL_RE = re.compile(r'\r\n|\n|\r')


@dataclass
class Config:
    mod_spanish: Path

    @classmethod
    def load(cls, cfg_path: Path) -> "Config":
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        return cls(
            mod_spanish=Path(data["mod_spanish"]).expanduser().resolve()
        )


def _detect_eol(text: str) -> str:
    m = EOL_RE.search(text)
    return m.group(0) if m else "\n"


def _load_plan(path: Path) -> List[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_translations(path: Path) -> List[str]:
    # ogni riga opzionale: key: 0 "traduzione" [#comment]
    return path.read_text(encoding="utf-8").splitlines()


def _build_key_to_files(cfg: Config, plan: List[dict]) -> Dict[str, List[Path]]:
    """
    key -> [file _l_spanish.yml da aggiornare]
    """
    mod_root = cfg.mod_spanish.name
    key_to_files: DefaultDict[str, List[Path]] = defaultdict(list)

    for entry in plan:
        file_key = entry["file"]  # es: "mod_spanish\\path\\foo_l_spanish.yml"
        added = entry.get("added_keys", []) or []
        modified = entry.get("modified_keys", []) or []

        prefix = mod_root + "\\"
        if str(file_key).startswith(prefix):
            rel_spa = str(file_key)[len(prefix):]
        else:
            rel_spa = str(file_key)

        spa_path = (cfg.mod_spanish / rel_spa).resolve()

        for k in added:
            key_to_files[k].append(spa_path)
        for k in modified:
            key_to_files[k].append(spa_path)

    return key_to_files


def _build_updates(
    key_to_files: Dict[str, List[Path]],
    ita_lines: List[str],
) -> Dict[Path, Dict[str, str]]:
    """
    Ritorna: file -> { key -> nuovo_tail }.
    Nuovo_tail = tutto dopo 'key:' preso dalla riga tradotta.
    Righe non valide o con key non nel plan vengono ignorate.
    """
    updates: DefaultDict[Path, Dict[str, str]] = defaultdict(dict)

    for raw in ita_lines:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue

        m = KEY_RE.match(line)
        if not m:
            # formato non conforme: ignora
            continue

        key = m.group(1)
        value_part = m.group(2) or ""
        comment = m.group(3) or ""
        new_tail = f"{value_part}{comment}".rstrip()

        target_files = key_to_files.get(key)
        if not target_files:
            # key non prevista dal piano: ignora
            continue

        for spa_path in target_files:
            updates[spa_path][key] = new_tail

    return updates


def _apply_to_file(spa_path: Path, key_to_tail: Dict[str, str]) -> int:
    if not spa_path.exists():
        return 0

    raw = spa_path.read_text(encoding="utf-8-sig")
    eol = _detect_eol(raw)
    lines = raw.splitlines(keepends=True)

    out: List[str] = []
    changed = 0

    for ln in lines:
        m_eol = EOL_RE.search(ln)
        line_eol = m_eol.group(0) if m_eol else ""
        content = ln[: -len(line_eol)] if line_eol else ln

        m = KEY_RE.match(content)
        if not m:
            out.append(ln)
            continue

        key = m.group(1)
        new_tail = key_to_tail.get(key)

        if new_tail is None:
            out.append(ln)
            continue

        new_line = f"{key}: {new_tail}"
        out.append(new_line + (line_eol or eol))
        changed += 1

    if changed:
        spa_path.write_text("".join(out), encoding="utf-8-sig")

    return changed


def main() -> None:
    script_dir = Path(__file__).resolve().parent
    cfg_path = script_dir / "config.json"
    plan_path = script_dir / "translation_plan.json"
    ita_path = script_dir / "translate_ita.txt"

    if not cfg_path.exists():
        raise FileNotFoundError(f"config.json non trovato in {script_dir}")
    if not plan_path.exists():
        raise FileNotFoundError(f"translation_plan.json non trovato in {script_dir}")
    if not ita_path.exists():
        raise FileNotFoundError(f"translate_ita.txt non trovato in {script_dir}")

    cfg = Config.load(cfg_path)
    plan = _load_plan(plan_path)
    ita_lines = _load_translations(ita_path)

    key_to_files = _build_key_to_files(cfg, plan)
    updates_by_file = _build_updates(key_to_files, ita_lines)

    total = 0
    for spa_path, key_map in updates_by_file.items():
        total += _apply_to_file(spa_path, key_map)

    print(f"Righe aggiornate: {total}")


if __name__ == "__main__":
    main()
