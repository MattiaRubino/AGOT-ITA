from __future__ import annotations

import argparse
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


KEY_RE = re.compile(r"^\s*([^:#\s][^:]*)\s*:\s*(.*)$")
DOLLAR_RE = re.compile(r"\$[^$\r\n]+\$")
SIMPLE_CONCEPT_RE = re.compile(r"\[([A-Za-z_][A-Za-z0-9_]*)\|([EeLl])\]")
AI_ARTIFACT_RE = re.compile(r"oaicite|contentReference", re.IGNORECASE)
BRACKET_EXPR_RE = re.compile(r"\[[^\]\r\n]+\]")


@dataclass(frozen=True)
class PairConfig:
    name: str
    english_root: Path
    spanish_root: Path


@dataclass(frozen=True)
class Entry:
    line_no: int
    value: str


@dataclass(frozen=True)
class Finding:
    kind: str
    severity: str
    path: Path
    line_no: int
    key: str
    detail: str


DEFAULT_PAIRS = [
    PairConfig(
        name="agot",
        english_root=Path(r"D:\Traduzioni\AGOT-ITA\agot_0_4_37\english\agot"),
        spanish_root=Path(r"D:\Traduzioni\AGOT-ITA\AGOT-ITA\localization\spanish\agot"),
    ),
    PairConfig(
        name="replace_agot",
        english_root=Path(r"D:\Traduzioni\AGOT-ITA\agot_0_4_37\replace\english\agot"),
        spanish_root=Path(r"D:\Traduzioni\AGOT-ITA\AGOT-ITA\localization\replace\spanish\agot"),
    ),
]


def parse_file(path: Path) -> dict[str, Entry]:
    entries: dict[str, Entry] = {}
    text = path.read_text(encoding="utf-8-sig")
    for line_no, line in enumerate(text.splitlines()[1:], start=2):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = KEY_RE.match(line)
        if not match:
            continue
        entries[match.group(1).strip()] = Entry(line_no=line_no, value=match.group(2).rstrip())
    return entries


def english_to_spanish_rel(english_relative: Path) -> Path:
    return Path(str(english_relative).replace("_l_english.yml", "_l_spanish.yml"))


def compare_pair(pair: PairConfig) -> list[Finding]:
    findings: list[Finding] = []
    english_files = sorted(pair.english_root.rglob("*_l_english.yml"))

    for english_path in english_files:
        rel = english_path.relative_to(pair.english_root)
        spanish_path = pair.spanish_root / english_to_spanish_rel(rel)
        if not spanish_path.exists():
            findings.append(
                Finding(
                    kind="missing_file",
                    severity="error",
                    path=spanish_path,
                    line_no=1,
                    key="*file*",
                    detail=f"Missing twin for {rel}",
                )
            )
            continue

        english_entries = parse_file(english_path)
        spanish_entries = parse_file(spanish_path)

        for key, english_entry in english_entries.items():
            spanish_entry = spanish_entries.get(key)
            if spanish_entry is None:
                findings.append(
                    Finding(
                        kind="missing_key",
                        severity="error",
                        path=spanish_path,
                        line_no=1,
                        key=key,
                        detail=f"Missing key present in english file {rel}",
                    )
                )
                continue

            eng_value = english_entry.value
            spa_value = spanish_entry.value

            if AI_ARTIFACT_RE.search(spa_value):
                findings.append(
                    Finding(
                        kind="ai_artifact",
                        severity="error",
                        path=spanish_path,
                        line_no=spanish_entry.line_no,
                        key=key,
                        detail=spa_value,
                    )
                )

            broken_bracket_expr = next(
                (
                    expr
                    for expr in BRACKET_EXPR_RE.findall(spa_value)
                    if expr.count("$") % 2 == 1
                ),
                None,
            )
            if broken_bracket_expr:
                findings.append(
                    Finding(
                        kind="broken_placeholder_syntax",
                        severity="error",
                        path=spanish_path,
                        line_no=spanish_entry.line_no,
                        key=key,
                        detail=broken_bracket_expr,
                    )
                )

            eng_dollars = Counter(DOLLAR_RE.findall(eng_value))
            spa_dollars = Counter(DOLLAR_RE.findall(spa_value))
            if eng_dollars != spa_dollars:
                if eng_dollars and not spa_dollars:
                    severity = "warning"
                else:
                    severity = "warning"
                findings.append(
                    Finding(
                        kind="changed_dollar_refs",
                        severity=severity,
                        path=spanish_path,
                        line_no=spanish_entry.line_no,
                        key=key,
                        detail=f"ENG={dict(eng_dollars)} SPA={dict(spa_dollars)}",
                    )
                )

            if eng_value.count("#!") != spa_value.count("#!"):
                findings.append(
                    Finding(
                        kind="format_tag_mismatch",
                        severity="warning",
                        path=spanish_path,
                        line_no=spanish_entry.line_no,
                        key=key,
                        detail=f"ENG closes={eng_value.count('#!')} SPA closes={spa_value.count('#!')}",
                    )
                )

            eng_concepts = Counter(
                f"{name}|{mode}" for name, mode in SIMPLE_CONCEPT_RE.findall(eng_value)
            )
            spa_concepts = Counter(
                f"{name}|{mode}" for name, mode in SIMPLE_CONCEPT_RE.findall(spa_value)
            )
            if eng_concepts != spa_concepts:
                if spa_concepts and eng_concepts:
                    findings.append(
                        Finding(
                            kind="changed_concept_links",
                            severity="warning",
                            path=spanish_path,
                            line_no=spanish_entry.line_no,
                            key=key,
                            detail=f"ENG={dict(eng_concepts)} SPA={dict(spa_concepts)}",
                        )
                    )
                elif eng_concepts and not spa_concepts:
                    findings.append(
                        Finding(
                            kind="removed_concept_links",
                            severity="warning",
                            path=spanish_path,
                            line_no=spanish_entry.line_no,
                            key=key,
                            detail=f"ENG={dict(eng_concepts)} SPA={dict(spa_concepts)}",
                        )
                    )

    return findings


def print_summary(findings: list[Finding], limit: int) -> None:
    if not findings:
        print("No findings.")
        return

    by_severity = {"error": [], "warning": []}
    for finding in findings:
        by_severity[finding.severity].append(finding)

    print(f"Total findings: {len(findings)}")
    for severity in ("error", "warning"):
        group = by_severity[severity]
        if not group:
            continue
        counts = Counter(f.kind for f in group)
        print(f"\n[{severity.upper()}] {len(group)}")
        for kind, count in sorted(counts.items()):
            print(f"  {kind}: {count}")

        print("  examples:")
        for finding in group[:limit]:
            print(
                f"  - {finding.path}:{finding.line_no} [{finding.key}] "
                f"{finding.kind}: {finding.detail}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Audit CK3/AGOT localization files for risky translation issues."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=20,
        help="Maximum examples to print per severity.",
    )
    args = parser.parse_args()

    all_findings: list[Finding] = []
    for pair in DEFAULT_PAIRS:
        print(f"\n== {pair.name} ==")
        findings = compare_pair(pair)
        print_summary(findings, args.limit)
        all_findings.extend(findings)

    print(f"\nGrand total: {len(all_findings)} finding(s)")


if __name__ == "__main__":
    main()
