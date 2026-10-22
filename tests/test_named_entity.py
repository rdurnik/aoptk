from __future__ import annotations
import inspect
import pytest
from aoptk.chemical import Chemical
from aoptk.effect import Effect
from aoptk.find_named_entity import FindNamedEntity
from aoptk.find_statement import FindStatement
from aoptk.gene import Gene
from aoptk.named_entity import NamedEntity
from aoptk.normalization.mesh_terms import MeshTerms
from aoptk.normalization.normalize_chemical import NormalizeChemical
from aoptk.normalization.pubchem_api import PubChemAPI
from aoptk.normalization.pubchem_local import PubChemSynonyms
from aoptk.text_generation_api import TextGenerationAPI

ENTITY_TYPES = [Chemical, Effect, Gene]


@pytest.mark.parametrize("entity_type", ENTITY_TYPES)
def test_named_entity_contract(entity_type: type[NamedEntity]):
    """Every entity type satisfies the shared NamedEntity contract identically."""
    entity = entity_type("somename")
    same_name = entity_type("somename")

    assert isinstance(entity, NamedEntity)
    assert entity.name == "somename"
    assert str(entity) == "somename"
    assert entity == same_name
    assert entity != entity_type("othername")
    assert hash(entity) == hash(same_name)
    assert len({entity, same_name}) == 1


@pytest.mark.parametrize("entity_type", ENTITY_TYPES)
def test_named_entity_compares_to_string(entity_type: type[NamedEntity]):
    """Entities compare equal to their name given as a plain string."""
    assert entity_type("somename") == "somename"


def test_prompt_labels():
    """Each entity type declares a deliberate prompt label."""
    assert Chemical.prompt_label == "chemical"
    assert Effect.prompt_label == "effect"
    assert Gene.prompt_label == "gene"


def test_lowercase_names():
    """Chemical names are lowercased, gene names keep their conventional capitalisation."""
    assert Chemical.lowercase_names is True
    assert Effect.lowercase_names is True
    assert Gene.lowercase_names is False


def test_gene_prompt_guidance_is_empty():
    """Genes carry no entity guidance, so chemical rules (e.g. the protein exclusion) cannot leak into gene prompts."""
    assert Gene.prompt_guidance == ""


def test_chemical_prompt_guidance_carries_chemical_rules():
    """The chemical-specific extraction rules live on the entity, not in the shared templates."""
    for rule in ("NaCl", "lowercase", "pesticides", "abbreviations"):
        assert rule in Chemical.prompt_guidance


def assert_signature_conformance(abc: type, implementation: type) -> None:
    """Assert that every abstract method is implemented with the same signature.

    Compares parameter names, kinds and defaults (not annotations, whose
    string-vs-object representation differs between modules using
    `from __future__ import annotations` and those that do not). This is the
    check that would have caught both historical Liskov violations: an
    implementation adding a required parameter, and one reordering parameters.
    """
    for method_name in getattr(abc, "__abstractmethods__", frozenset()):
        abstract = inspect.signature(getattr(abc, method_name))
        implemented = inspect.signature(getattr(implementation, method_name))
        assert [p.name for p in abstract.parameters.values()] == [p.name for p in implemented.parameters.values()], (
            f"{implementation.__name__}.{method_name} parameter names do not match {abc.__name__}"
        )
        assert [p.kind for p in abstract.parameters.values()] == [p.kind for p in implemented.parameters.values()], (
            f"{implementation.__name__}.{method_name} parameter kinds do not match {abc.__name__}"
        )
        assert [p.default for p in abstract.parameters.values()] == [
            p.default for p in implemented.parameters.values()
        ], f"{implementation.__name__}.{method_name} parameter defaults do not match {abc.__name__}"


def test_text_generation_api_conforms_to_its_interfaces():
    """TextGenerationAPI implements FindNamedEntity and FindStatement with matching signatures."""
    assert issubclass(TextGenerationAPI, FindNamedEntity)
    assert issubclass(TextGenerationAPI, FindStatement)
    assert_signature_conformance(FindNamedEntity, TextGenerationAPI)
    assert_signature_conformance(FindStatement, TextGenerationAPI)


@pytest.mark.parametrize("implementation", [PubChemAPI, MeshTerms, PubChemSynonyms])
def test_normalize_chemical_implementations_conform(implementation: type):
    """Every NormalizeChemical implementation keeps the one-argument signature of the interface."""
    assert issubclass(implementation, NormalizeChemical)
    assert_signature_conformance(NormalizeChemical, implementation)


def test_text_generation_api_is_not_a_normalize_chemical():
    """The LLM's list-based selection is deliberately not substitutable for NormalizeChemical.

    `NormalizeChemical.normalize_chemical` normalizes against an external resource
    from the chemical alone; the LLM variant needs a candidate list, so it is a
    separate operation (`select_chemical`) instead of an interface violation.
    """
    assert not issubclass(TextGenerationAPI, NormalizeChemical)
