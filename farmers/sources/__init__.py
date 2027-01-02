"""Registry of official primary-source legal farmer connectors."""

from __future__ import annotations

from farmers.sources.base import BaseSource
from farmers.sources.canlii import CanLiiSource
from farmers.sources.courtlistener import CourtListenerSource
from farmers.sources.eurlex import EurLexSource
from farmers.sources.fcfcoa import FcfcoaSource
from farmers.sources.helm_bundle import HelmBundleSource
from farmers.sources.hudoc import HudocSource
from farmers.sources.juportal import JuportalSource
from farmers.sources.legiscan import LegiScanSource
from farmers.sources.openstates import OpenStatesSource
from farmers.sources.uk_legislation import UkLegislationSource
from farmers.sources.uk_tna import UkTnaSource

SOURCE_CLASSES: dict[str, type[BaseSource]] = {
    # Zero-key official primary sources
    "uk_tna": UkTnaSource,
    "uk_leg": UkLegislationSource,
    "hudoc": HudocSource,
    "eurlex": EurLexSource,
    "juportal": JuportalSource,
    "fcfcoa": FcfcoaSource,
    # Key-gated official APIs (skip gracefully with "missing_api_key" when unset)
    "courtlistener": CourtListenerSource,
    "legiscan": LegiScanSource,
    "openstates": OpenStatesSource,
    "canlii": CanLiiSource,
    # Config-gated curated legal bundles (skip gracefully with "missing_config" when unset)
    "helm_bundle": HelmBundleSource,
}

FREE_SOURCE_IDS: tuple[str, ...] = (
    "uk_tna",
    "uk_leg",
    "hudoc",
    "eurlex",
    "juportal",
    "fcfcoa",
)

KEYED_SOURCE_IDS: tuple[str, ...] = (
    "courtlistener",
    "legiscan",
    "openstates",
    "canlii",
)

BUNDLE_SOURCE_IDS: tuple[str, ...] = ("helm_bundle",)

ALL_SOURCE_IDS: tuple[str, ...] = FREE_SOURCE_IDS + KEYED_SOURCE_IDS + BUNDLE_SOURCE_IDS


def resolve_sources(spec: str) -> list[BaseSource]:
    """Resolve a `--sources` CLI specification (`all`, `free`, `keyed`, or comma list)."""
    raw = (spec or "all").strip().lower()
    if raw == "all":
        ids = list(ALL_SOURCE_IDS)
    elif raw == "free":
        ids = list(FREE_SOURCE_IDS)
    elif raw == "keyed":
        ids = list(KEYED_SOURCE_IDS)
    else:
        ids = [part.strip() for part in raw.split(",") if part.strip()]

    unknown = [sid for sid in ids if sid not in SOURCE_CLASSES]
    if unknown:
        valid = ", ".join(ALL_SOURCE_IDS)
        raise ValueError(f"Unknown source(s): {', '.join(unknown)}. Valid sources: {valid}")

    # Preserve order without duplicates
    deduped = list(dict.fromkeys(ids))
    return [SOURCE_CLASSES[sid]() for sid in deduped]
