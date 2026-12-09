"""Labels and sources are read from the comments beside each address."""

from __future__ import annotations

from rwa_lens.evidence import load_evidence, load_package_evidence

TOML = '''
schema_version = 1

[[asset]]
uid = "ethereum:0xAA"
excluded_contracts = [
    "0x1111111111111111111111111111111111111111", # Etherscan: "Some Pool"
]
issuer_addresses = [
    # Listed by Example at docs.example.com.
    "0x2222222222222222222222222222222222222222", # Manager
    "0x3333333333333333333333333333333333333333",
]
notes = """
Two lines
of notes.
"""
'''


def test_labels_and_sources():
    [item] = load_evidence(TOML, origin="test.toml").values()
    assert item.uid == "ethereum:0xaa"
    pool = item.intermediaries[0]
    assert (pool.label, pool.source, pool.source_type) == ("Some Pool", "Etherscan label", "explorer_label")
    assert pool.source_url == "https://etherscan.io/address/0x1111111111111111111111111111111111111111"
    manager, unlabelled = item.issuers
    assert manager.label == "Manager"
    assert manager.source == "Listed by Example at docs.example.com"
    assert manager.source_type == "official_issuer"
    assert manager.source_url == "https://docs.example.com"
    assert unlabelled.label == "unlabelled"
    # The source line covers every address below it in the same list.
    assert unlabelled.source_type == "official_issuer"
    assert item.notes == "Two lines of notes."


def test_source_line_does_not_leak_into_next_list():
    text = TOML.replace(
        "excluded_contracts = [\n",
        "excluded_contracts = [\n    # Listed by Pool Docs.\n",
    ).replace("    # Listed by Example at docs.example.com.\n", "")
    [item] = load_evidence(text, origin="t").values()
    assert item.intermediaries[0].source == "Listed by Pool Docs"
    assert item.issuers[0].source_type == "not_known"


def test_package_list_is_read():
    evidence = load_package_evidence()
    ousg = evidence["ethereum:0x1b19c19393e2d034d8ff31ff34c81252fcbbee92"]
    assert any(a.label == "OUSG_InstantManager" for a in ousg.issuers)
    assert ousg.issuers[0].source.startswith("Listed by Ondo Finance")


def test_scenario_roles_are_never_documentation():
    text = TOML.replace("schema_version = 1", 'schema_version = 1\nprovenance = "scenario"')
    [item] = load_evidence(text, origin="demo").values()
    assert {a.source_type for a in (*item.issuers, *item.intermediaries)} == {"scenario_defined"}
    assert item.provenance == "scenario"


def test_address_in_both_lists_is_an_issuer_and_flagged():
    text = TOML.replace(
        '"0x3333333333333333333333333333333333333333",',
        '"0x1111111111111111111111111111111111111111",',
    )
    [item] = load_evidence(text, origin="t").values()
    assert item.conflicts == ("0x1111111111111111111111111111111111111111",)
    assert "0x1111111111111111111111111111111111111111" in item.issuer_addresses
    assert "0x1111111111111111111111111111111111111111" not in item.intermediary_addresses


def test_archived_and_checked_window():
    evidence = load_package_evidence()
    usyc = evidence["ethereum:0x136471a34f6ef19fe571effc1ca711fdb8e49f2b"]
    kinds = {a.source_type for a in usyc.issuers}
    assert "official_issuer_archived" in kinds
    assert all(a.checked == "August and October 2026" for a in usyc.issuers)
    assert all(a.valid_from is None and a.valid_to is None for a in usyc.issuers)


def test_same_address_keeps_its_own_evidence_per_asset():
    text = """
[[asset]]
uid = "ethereum:0x00000000000000000000000000000000000000a1"
issuer_addresses = [
    # Listed by Example at docs.example.com/contracts.
    "0x00000000000000000000000000000000000000c1", # Vault
]

[[asset]]
uid = "ethereum:0x00000000000000000000000000000000000000a2"
excluded_contracts = [
    "0x00000000000000000000000000000000000000c1", # Etherscan: "Example: Vault"
]
"""
    evidence = load_evidence(text, origin="test")
    first = evidence["ethereum:0x00000000000000000000000000000000000000a1"].issuers[0]
    second = evidence["ethereum:0x00000000000000000000000000000000000000a2"].intermediaries[0]
    assert first.source_type == "official_issuer"
    assert second.source_type == "explorer_label"
    assert second.label == "Example: Vault"
