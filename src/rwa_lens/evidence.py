"""The evidence behind every address role, as structured records.

`rwa-liquidity` keeps its issuer and intermediary addresses in
`known_addresses.toml`. The parsed file carries the addresses and a free-text
note per asset; the label that justifies each address (an issuer's contract
name, an Etherscan tag) and the line naming where it is documented ("Listed by
Ondo Finance at docs.ondo.finance/addresses.") live in TOML comments, which the
pipeline does not read.

Comments are prose, not provenance. This module turns them into one record per
`(asset, address, role)` with an explicit `source_type`, a resolvable
`source_url` where one exists, and the window in which the registry was
checked, so the page can show *what kind* of evidence a role rests on and
*when* it was established. It never upgrades evidence: a third-party explorer
label stays an explorer label, an address with no comment is `not_known`, and
a role assigned in a synthetic scenario is `scenario_defined`, never
documentation.

Source types, strongest first:

* `official_issuer`: the issuer's own published list of contracts, current section.
* `official_issuer_deprecated`: the issuer's current page lists the contract in
  a section marked deprecated or legacy, usually with a deprecation date.
* `official_issuer_archived`: only an earlier version of that list (web archive).
* `explorer_label`: a public block-explorer label (third party, not issuer-signed).
* `scenario_defined`: assigned by the author of a synthetic dataset.
* `not_known`: listed without any recorded justification.

Roles carry no validity dates in the registry. Every record therefore states
that the role is applied to every observed month (`valid_from`/`valid_to` are
`None`), alongside the date range in which the registry says it was checked, so
that a reader can see the look-ahead.

Comments are only a starting point. A provenance manifest
(`data/evidence/address_evidence.csv`, one row per asset, address and role, each
checked against its primary page on a stated date) overrides what the comments
imply: its `evidence_type`, URLs, validity dates and `verification_status` win,
and a manifest row for an address the registry does not list is an error.
"""

from __future__ import annotations

import csv
import re
import tomllib
from dataclasses import dataclass, field, replace
from importlib import resources
from pathlib import Path
from typing import Final

__all__ = [
    "SOURCE_TYPES",
    "AssetEvidence",
    "LabelledAddress",
    "apply_manifest",
    "load_evidence",
    "load_evidence_file",
    "load_package_evidence",
]

#: Source types, strongest first.
SOURCE_TYPES: Final = (
    "official_issuer",
    "official_issuer_deprecated",
    "official_issuer_archived",
    "explorer_label",
    "scenario_defined",
    "not_known",
)

#: Where `rwa-liquidity` ships its address list.
_PACKAGE: Final = "rwa_liquidity.sources.data"
_FILE: Final = "known_addresses.toml"

#: A quoted address followed, on the same line, by a comment.
_COMMENTED: Final = re.compile(r'"(0x[0-9a-fA-F]{40})"\s*,?\s*#\s*(.+?)\s*$')

#: A quoted address with or without a comment.
_QUOTED: Final = re.compile(r'^\s*"(0x[0-9a-fA-F]{40})"')

#: A comment line naming where the addresses below it are documented.
_SOURCE_LINE: Final = re.compile(r"^\s*#\s*(Listed .+?)\s*$")

#: A bare domain-and-path inside a source line, such as `docs.ondo.finance/addresses`.
_URLISH: Final = re.compile(r"\b((?:[a-z0-9-]+\.)+[a-z]{2,}(?:/[^\s,;)]*)?)", re.IGNORECASE)

#: The registry's statement of when its labels were checked.
_CHECKED: Final = re.compile(r"checked\s+between\s+(.+?)\.", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True, slots=True)
class LabelledAddress:
    """One address in one role, with the evidence for that role."""

    address: str
    role: str
    label: str
    source: str
    source_type: str
    source_url: str | None = None
    checked: str | None = None
    valid_from: str | None = None
    valid_to: str | None = None
    archived_url: str | None = None
    accessed_at: str | None = None
    verification_status: str = "registry_comment_only"
    verification_note: str = ""


@dataclass(frozen=True, slots=True)
class AssetEvidence:
    """Every documented address for one asset."""

    uid: str
    issuers: tuple[LabelledAddress, ...] = ()
    intermediaries: tuple[LabelledAddress, ...] = ()
    notes: str = ""
    origin: str = ""
    provenance: str = "registry"
    labels: dict[str, LabelledAddress] = field(default_factory=dict)
    conflicts: tuple[str, ...] = ()

    @property
    def issuer_addresses(self) -> tuple[str, ...]:
        """Return the issuer addresses, lowercased."""
        return tuple(item.address for item in self.issuers)

    @property
    def intermediary_addresses(self) -> tuple[str, ...]:
        """Return the excluded intermediary contracts, lowercased."""
        return tuple(item.address for item in self.intermediaries)

    def issuer_source_type(self) -> str | None:
        """Return the issuers' shared source type, `mixed`, or `None` without issuers."""
        kinds = {item.source_type for item in self.issuers}
        if not kinds:
            return None
        return kinds.pop() if len(kinds) == 1 else "mixed"


#: The asset a block of the registry describes.
_UID: Final = re.compile(r'^\s*uid\s*=\s*"([^"]+)"')


def _comments(text: str) -> dict[tuple[str, str], tuple[str, str]]:
    """Return `(asset uid, address) -> (label, source line)` read from the comments in `text`.

    Keyed by asset as well as address: the same contract can be listed for two
    assets on different evidence (an issuer's vault for one, an explorer-labelled
    pool for another), and one must not overwrite the other.
    """
    found: dict[tuple[str, str], tuple[str, str]] = {}
    source = ""
    uid = ""
    for line in text.splitlines():
        heading = _SOURCE_LINE.match(line)
        if heading:
            source = heading.group(1).rstrip(".")
            continue
        if owner := _UID.match(line):
            uid = owner.group(1).lower()
        if line.strip().startswith(("[[", "uid", "excluded_contracts", "issuer_addresses")):
            source = ""
        match = _COMMENTED.search(line)
        if match:
            found[(uid, match.group(1).lower())] = (match.group(2), source)
        elif (bare := _QUOTED.match(line)) and source:
            found[(uid, bare.group(1).lower())] = ("unlabelled", source)
    return found


def _classify(label: str, source: str, address: str, *, scenario: bool) -> tuple[str, str, str | None]:
    """Return `(source description, source type, url)` for one labelled address."""
    if scenario:
        return (source or "assigned by the synthetic scenario", "scenario_defined", None)
    if source:
        urlish = _URLISH.search(source)
        url = f"https://{urlish.group(1).rstrip('.')}" if urlish else None
        archived = "earlier version" in source.lower() or "archive" in source.lower()
        return (source, "official_issuer_archived" if archived else "official_issuer", url)
    if label.startswith("Etherscan"):
        return ("Etherscan label", "explorer_label", f"https://etherscan.io/address/{address}")
    return ("no justification recorded", "not_known", None)


def _labelled(
    addresses: list[str],
    comments: dict[tuple[str, str], tuple[str, str]],
    *,
    uid: str,
    role: str,
    scenario: bool,
    checked: str | None,
) -> tuple[LabelledAddress, ...]:
    items = []
    official_url: str | None = None
    for raw in addresses:
        address = raw.lower()
        label, source_line = comments.get((uid, address), ("unlabelled", ""))
        source, kind, url = _classify(label, source_line, address, scenario=scenario)
        if kind == "official_issuer":
            official_url = url
        elif kind == "official_issuer_archived" and url is None and official_url:
            # "Earlier versions of the same page": point at the page's archive history.
            url = "https://web.archive.org/web/*/" + official_url.removeprefix("https://")
        label = label.removeprefix("Etherscan: ").strip('"')
        items.append(
            LabelledAddress(
                address=address,
                role=role,
                label=label,
                source=source,
                source_type=kind,
                source_url=url,
                checked=checked,
            )
        )
    return tuple(items)


def load_evidence(text: str, *, origin: str) -> dict[str, AssetEvidence]:
    """Parse a known-addresses document into structured evidence records.

    A document whose top level sets `provenance = "scenario"` describes a
    synthetic dataset: every role in it is `scenario_defined`.

    Args:
        text: The TOML document, in `rwa-liquidity`'s `known_addresses` schema.
        origin: Where the document came from, recorded on every entry.

    Returns:
        Evidence per asset, keyed by lowercased uid.
    """
    document = tomllib.loads(text)
    scenario = document.get("provenance") == "scenario"
    checked_match = _CHECKED.search(text)
    checked = (
        " ".join(checked_match.group(1).replace("#", " ").split()) if checked_match and not scenario else None
    )
    comments = _comments(text)
    evidence: dict[str, AssetEvidence] = {}
    for raw in document.get("asset", []):
        uid = str(raw["uid"]).lower()
        options = {"scenario": scenario, "checked": checked, "uid": uid}
        issuers = _labelled(list(raw.get("issuer_addresses", [])), comments, role="issuer", **options)
        pools = _labelled(list(raw.get("excluded_contracts", [])), comments, role="intermediary", **options)
        # An address in both lists is a conflict the registry should not contain.
        # The classifier treats it as an issuer (issuer-linked takes precedence
        # over residual), so the page draws it as an issuer and flags it.
        both = sorted(set(a.address for a in issuers) & set(a.address for a in pools))
        evidence[uid] = AssetEvidence(
            uid=uid,
            issuers=issuers,
            intermediaries=tuple(p for p in pools if p.address not in both),
            notes=" ".join(str(raw.get("notes", "")).split()),
            origin=origin,
            provenance="scenario" if scenario else "registry",
            labels={item.address: item for item in (*pools, *issuers)},
            conflicts=tuple(both),
        )
    return evidence


def load_package_evidence() -> dict[str, AssetEvidence]:
    """Return the evidence in the installed `rwa-liquidity`'s address list."""
    text = resources.files(_PACKAGE).joinpath(_FILE).read_text(encoding="utf-8")
    return load_evidence(text, origin=f"rwa-liquidity {_FILE}")


def load_evidence_file(path: Path) -> dict[str, AssetEvidence]:
    """Return the evidence in a known-addresses file on disk."""
    return load_evidence(path.read_text(encoding="utf-8"), origin=path.name)


def _blank(value: str) -> str | None:
    value = (value or "").strip()
    return None if value in ("", "unknown") else value


def apply_manifest(evidence: dict[str, AssetEvidence], path: Path) -> dict[str, AssetEvidence]:
    """Return `evidence` with each role's provenance replaced by its manifest row.

    Raises:
        ValueError: A manifest row names an asset, address or role the registry
            does not contain, or an unknown evidence type.
    """
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    by_key = {}
    for row in rows:
        if row["evidence_type"] not in SOURCE_TYPES:
            raise ValueError(f"unknown evidence_type {row['evidence_type']!r} in {path}")
        key = (
            f"{row['chain']}:{row['token_contract']}".lower(),
            row["role_address"].lower(),
            row["claimed_role"],
        )
        by_key[key] = row
    seen = set()
    out = {}
    for uid, item in evidence.items():

        def update(entries: tuple[LabelledAddress, ...], uid: str = uid) -> tuple[LabelledAddress, ...]:
            result = []
            for entry in entries:
                row = by_key.get((uid, entry.address, entry.role))
                if row is None:
                    result.append(entry)
                    continue
                seen.add((uid, entry.address, entry.role))
                result.append(
                    replace(
                        entry,
                        source_type=row["evidence_type"],
                        source_url=_blank(row["primary_url"]),
                        archived_url=_blank(row["archived_url"]),
                        accessed_at=_blank(row["accessed_at"]),
                        valid_from=_blank(row["valid_from"]),
                        valid_to=_blank(row["valid_to"]),
                        verification_status=row["verification_status"],
                        verification_note=row["notes"],
                    )
                )
            return tuple(result)

        issuers, pools = update(item.issuers), update(item.intermediaries)
        out[uid] = replace(
            item,
            issuers=issuers,
            intermediaries=pools,
            labels={a.address: a for a in (*pools, *issuers)},
        )
    missing = set(by_key) - seen
    if missing:
        raise ValueError(f"manifest rows not in the registry: {sorted(missing)}")
    return out
