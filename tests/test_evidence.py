from aoptk.evidence import Evidence


def test_evidence_fields_default_to_none():
    """Every evidence field is optional, so partial provenance is constructible."""
    evidence = Evidence()

    assert evidence.section is None
    assert evidence.sentence is None
    assert evidence.reasoning is None
    assert evidence.source is None


def test_evidence_equality():
    """Evidence objects are equal when all four fields are equal."""
    evidence = Evidence(sentence="Thioacetamide inhibits liver fibrosis.", reasoning="Stated directly.", source="table")
    same = Evidence(sentence="Thioacetamide inhibits liver fibrosis.", reasoning="Stated directly.", source="table")
    different = Evidence(sentence="Another sentence.", reasoning="Stated directly.", source="table")

    assert evidence == same
    assert evidence != different


def test_evidence_to_dict():
    """The dictionary holds exactly the four provenance fields."""
    evidence = Evidence(
        section=None,
        sentence="Thioacetamide inhibits liver fibrosis.",
        reasoning="The row states inhibition.",
        source="table",
    )

    assert evidence.to_dict() == {
        "section": None,
        "sentence": "Thioacetamide inhibits liver fibrosis.",
        "reasoning": "The row states inhibition.",
        "source": "table",
    }
