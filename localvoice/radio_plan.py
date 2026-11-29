from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True, slots=True)
class OrganizationKeyword:
    organization: str
    keyword: str


@dataclass(frozen=True, slots=True)
class TacticalIdentifier:
    scope: str
    number: str
    abbreviations: tuple[str, ...]
    description: str
    keywords: tuple[str, ...]


class RadioPlan:
    """Loadable, state-specific radio callsign knowledge from CSV files."""

    def __init__(self, keywords: list[OrganizationKeyword] | None = None,
                 tactical_identifiers: list[TacticalIdentifier] | None = None) -> None:
        self.keywords = sorted(keywords or [], key=lambda item: len(item.keyword), reverse=True)
        self.tactical_identifiers = tactical_identifiers or []

    @classmethod
    def load(cls, region: str, user_root: Path | None = None) -> "RadioPlan":
        candidates: list[Path] = []
        if user_root:
            candidates.append(user_root / region)
        candidates.append(Path(__file__).with_name("data") / "radio_plans" / region)
        root = next((candidate for candidate in candidates if candidate.is_dir()), None)
        if root is None:
            return cls()
        keywords: list[OrganizationKeyword] = []
        tactical_identifiers: list[TacticalIdentifier] = []
        try:
            files = sorted((root / "organizations").glob("*/keywords.csv"))
            if files:
                for keyword_file in files:
                    with keyword_file.open(encoding="utf-8-sig", newline="") as handle:
                        for row in csv.DictReader(handle):
                            organization = (row.get("organization") or keyword_file.parent.name.replace("_", " ").title()).strip()
                            for keyword in (row.get("keywords") or row.get("keyword") or "").split("|"):
                                if keyword.strip():
                                    keywords.append(OrganizationKeyword(organization, keyword.strip()))
            else:  # Legacy flat packages remain loadable.
                with (root / "organizations.csv").open(encoding="utf-8-sig", newline="") as handle:
                    for row in csv.DictReader(handle):
                        organization = (row.get("organization") or "").strip()
                        for keyword in (row.get("keywords") or "").split("|"):
                            if keyword.strip():
                                keywords.append(OrganizationKeyword(organization, keyword.strip()))
        except (OSError, csv.Error):
            return cls()
        tkz_path = root / "teilkennzahlen.csv"
        try:
            with tkz_path.open(encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    tactical_identifiers.append(TacticalIdentifier(
                        (row.get("scope") or "").strip(),
                        (row.get("tkz") or "").strip(),
                        tuple(value.strip() for value in (row.get("abbreviations") or "").split("|") if value.strip()),
                        (row.get("description") or "").strip(),
                        tuple(value.strip() for value in (row.get("keywords") or "").split("|") if value.strip()),
                    ))
        except (OSError, csv.Error):
            pass
        return cls(keywords, tactical_identifiers)

    def detect_organization(self, *callsigns: str) -> str:
        normalized = " ".join(callsigns).casefold()
        for entry in self.keywords:
            if re.search(rf"(?<!\w){re.escape(entry.keyword.casefold())}(?!\w)", normalized):
                return entry.organization
        return ""

    def hotwords(self) -> list[str]:
        """Return distinctive state-specific callsigns as ASR hints.

        Full organization names are deliberately excluded: long generic phrases
        can over-bias Whisper and cause repeated hallucinated output.
        """
        return [item.keyword for item in self.keywords if item.keyword]

    def find_tactical_identifiers(self, text: str) -> list[TacticalIdentifier]:
        normalized = text.casefold()
        return [
            item for item in self.tactical_identifiers
            if any(term.casefold() in normalized for term in (*item.abbreviations, *item.keywords))
        ]


def available_regions(user_root: Path | None = None) -> list[str]:
    roots = [Path(__file__).with_name("data") / "radio_plans"]
    if user_root:
        roots.insert(0, user_root)
    regions = {
        child.name
        for root in roots if root.is_dir()
        for child in root.iterdir()
        if child.is_dir() and ((child / "organizations.csv").is_file() or
                               any((child / "organizations").glob("*/keywords.csv")))
    }
    return sorted(regions)

