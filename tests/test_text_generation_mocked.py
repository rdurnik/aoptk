from types import SimpleNamespace
import pandas as pd
import pytest
from pytest_mock import MockerFixture
from aoptk.chemical import Chemical
from aoptk.effect import Effect
from aoptk.evidence import Evidence
from aoptk.gene import Gene
from aoptk.relationships.relationship_type import Inhibition
from aoptk.text_generation_api import TextGenerationAPI

STATEMENT_TEXT = "Thioacetamide inhibits liver fibrosis. Ethanol was used as a control."
# Tables are rendered to the LLM as `to_csv(index=False)` text, so a claimed evidence sentence
# must occur in that CSV text; this frame's cells provide exactly the sentences quoted below.
TABLE_DF = pd.DataFrame(
    {
        "chemical": ["thioacetamide"],
        "observation": ["Thioacetamide inhibits liver fibrosis."],
    },
)
SENTENCE = "Thioacetamide inhibits liver fibrosis."
REASONING = "It states the inhibition directly."
# A sentence the source texts never contain; build-time validation must drop it.
UNVERIFIED_SENTENCE = "Ethanol inhibits liver fibrosis."
UNVERIFIED_REASONING = "The second sentence implies it."


@pytest.mark.parametrize(
    ("mock_prompt_response", "expected_entities"),
    [
        ("\n- thioacetamide", []),
        ("\n* methotrexate", []),
        ("\n1. acetaminophen", []),
        ("\nthioacetamide", []),
        ("- thioacetamide\n- methotrexate", []),
        ("1. numbered list\n2. item two", []),
        ("thioacetamide", [Chemical("thioacetamide")]),
        ("thioacetamide ; methotrexate", [Chemical("thioacetamide"), Chemical("methotrexate")]),
        ("acetaminophen", [Chemical("acetaminophen")]),
        ("PCB-123 ; thioacetamide", [Chemical("pcb-123"), Chemical("thioacetamide")]),
    ],
)
def test_find_chemicals_with_invalid_and_valid_responses(
    mocker: MockerFixture,
    mock_prompt_response: str,
    expected_entities: list[Chemical],
):
    """Test that find_named_entities returns empty list for invalid responses and chemicals for valid ones."""
    # The dummy key keeps this test independent of `CERIT_API_KEY`: `_prompt` is mocked, so
    # nothing here reaches the service and the test must not be skipped without the key.
    api = TextGenerationAPI(api_key="mock-api-key")
    mocker.patch.object(api, "_prompt", return_value=mock_prompt_response)

    result = api.find_named_entities("some input text", Chemical)

    if expected_entities:
        assert [chem.name for chem in result] == [chem.name for chem in expected_entities]
    else:
        assert result == []


@pytest.mark.parametrize(
    ("mock_prompt_response", "expected_genes"),
    [
        ("none", []),
        ("BRCA1", [Gene("BRCA1")]),
        ("BRCA1 ; TP53", [Gene("BRCA1"), Gene("TP53")]),
        ("None", []),
    ],
)
def test_find_genes_with_valid_responses(
    mocker: MockerFixture,
    mock_prompt_response: str,
    expected_genes: list[Gene],
):
    """Test that find_named_entities returns genes with their capitalisation kept."""
    api = TextGenerationAPI(api_key="mock-api-key")
    mocker.patch.object(api, "_prompt", return_value=mock_prompt_response)

    result = api.find_named_entities("some input text", Gene)

    assert [gene.name for gene in result] == [gene.name for gene in expected_genes]


def test_find_named_entities_renders_entity_specific_prompt(mocker: MockerFixture):
    """The generic entity prompt carries the entity label and its guidance, and none of another type's rules."""
    api = TextGenerationAPI(api_key="mock-api-key")
    create = mocker.patch.object(
        api.client.chat.completions,
        "create",
        side_effect=lambda **_: SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="none"))],
        ),
    )

    api.find_named_entities("some input text", Gene)

    prompt = create.call_args.kwargs["messages"][0]["content"]
    assert "Extract gene entities from the provided Context." in prompt
    # The chemical guidance (e.g. the broad-class exclusions that reject proteins) must not leak into gene prompts.
    assert "proteins" not in prompt
    assert "NaCl" not in prompt


def test_find_statements_prompt_qualifies_entities(mocker: MockerFixture):
    """The statement prompt qualifies subject and object with their entity labels."""
    api = TextGenerationAPI(api_key="mock-api-key")
    create = mocker.patch.object(
        api.client.chat.completions,
        "create",
        side_effect=lambda **_: SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="none"))],
        ),
    )

    api.find_statements(
        "some input text",
        subjects=[Gene("BRCA1")],
        objects=[Effect("liver fibrosis")],
        relationship_types=[Inhibition()],
    )

    prompt = create.call_args.kwargs["messages"][0]["content"]
    assert "the gene BRCA1" in prompt
    assert "the effect liver fibrosis" in prompt


def test_find_statements_rejects_mixed_subject_types():
    """A run must not mix subject types, e.g. chemicals and genes."""
    api = TextGenerationAPI(api_key="mock-api-key")

    with pytest.raises(ValueError, match="one type"):
        api.find_statements(
            "some input text",
            subjects=[Chemical("thioacetamide"), Gene("BRCA1")],
            objects=[Effect("liver fibrosis")],
            relationship_types=[Inhibition()],
        )


@pytest.mark.parametrize(
    ("mock_prompt_response", "expected_predicate", "expected_sentence", "expected_reasoning"),
    [
        (f"inhibition : {SENTENCE} : {REASONING}", "inhibition", SENTENCE, REASONING),
        ("inhibition", "inhibition", None, None),
        (f"inhibition : {SENTENCE}", "inhibition", SENTENCE, None),
        (
            "inhibition : none : The classification rests on the text as a whole.",
            "inhibition",
            None,
            "The classification rests on the text as a whole.",
        ),
        (f"inhibition : {SENTENCE} : none", "inhibition", SENTENCE, None),
        ("inhibition : none : none", "inhibition", None, None),
        ("no inhibition", "no inhibition", None, None),
        ("none", None, None, None),
        ("activation", None, None, None),
        (f"inhibition : {UNVERIFIED_SENTENCE} : {UNVERIFIED_REASONING}", "inhibition", None, UNVERIFIED_REASONING),
    ],
)
def test_find_statements_parses_evidence_from_the_response(
    mocker: MockerFixture,
    mock_prompt_response: str,
    expected_predicate: str | None,
    expected_sentence: str | None,
    expected_reasoning: str | None,
):
    """The text response carries `relationship : sentence : reasoning`, and fewer fields are tolerated.

    A quoted sentence the source does not contain is dropped while the statement and its
    reasoning survive: `_prompt` is mocked here, so no retry can repair the answer and the
    build-time re-check is what keeps the unverified quote out of the statement.
    """
    api = TextGenerationAPI(api_key="mock-api-key")
    mocker.patch.object(api, "_prompt", return_value=mock_prompt_response)

    statements = api.find_statements(
        STATEMENT_TEXT,
        subjects=[Chemical("thioacetamide")],
        objects=[Effect("liver fibrosis")],
        relationship_types=[Inhibition()],
    )

    assert len(statements) == (1 if expected_predicate else 0)
    if not expected_predicate:
        return
    statement = statements[0]
    assert statement.predicate == expected_predicate
    assert statement.context == STATEMENT_TEXT
    if expected_sentence is None and expected_reasoning is None:
        assert statement.evidence is None
        return
    assert statement.evidence is not None
    assert statement.evidence.section is None
    assert statement.evidence.source is None
    assert statement.evidence.sentence == expected_sentence
    assert statement.evidence.reasoning == expected_reasoning


@pytest.mark.parametrize(
    ("mock_prompt_response", "expected_evidence"),
    [
        (
            f"thioacetamide : inhibition : {SENTENCE} : {REASONING}",
            Evidence(sentence=SENTENCE, reasoning=REASONING, source="table"),
        ),
        ("thioacetamide : inhibition", Evidence(source="table")),
        (
            f"thioacetamide : inhibition : {UNVERIFIED_SENTENCE} : {UNVERIFIED_REASONING}",
            Evidence(reasoning=UNVERIFIED_REASONING, source="table"),
        ),
        ("thioacetamide : inhibition : none : none", Evidence(source="table")),
    ],
)
def test_find_statements_in_table_populates_evidence(
    mocker: MockerFixture,
    mock_prompt_response: str,
    expected_evidence: Evidence,
):
    """Every table statement carries evidence naming the table as its source, plus whatever the line quoted."""
    api = TextGenerationAPI(api_key="mock-api-key")
    mocker.patch.object(api, "_prompt", return_value=mock_prompt_response)

    statements = api.find_statements_in_table(
        table_df=TABLE_DF,
        objects=[Effect("liver fibrosis")],
        relationship_types=[Inhibition()],
        subject_type=Chemical,
    )

    assert len(statements) == 1
    statement = statements[0]
    assert statement.context == "table"
    assert statement.evidence == expected_evidence


def test_find_statements_in_table_skips_lines_without_a_relationship(mocker: MockerFixture):
    """Lines without a separator or with an unrecognized relationship are skipped, evidence or not."""
    api = TextGenerationAPI(api_key="mock-api-key")
    mocker.patch.object(
        api,
        "_prompt",
        return_value=f"narration about the table\nthioacetamide : activation : {SENTENCE} : Wrong type.",
    )

    statements = api.find_statements_in_table(
        table_df=TABLE_DF,
        objects=[Effect("liver fibrosis")],
        relationship_types=[Inhibition()],
        subject_type=Chemical,
    )

    assert statements == []


def test_find_statements_in_text_and_images_populates_evidence(mocker: MockerFixture):
    """Statements from the text and images path carry evidence naming that source."""
    api = TextGenerationAPI(api_key="mock-api-key")
    mocker.patch.object(
        api,
        "_prompt",
        return_value="thioacetamide : inhibition : none : The figure shows the inhibition.",
    )

    statements = api.find_statements_in_text_and_images(
        text=STATEMENT_TEXT,
        image_paths=["tests/test_data/test_figures/gjic.jpeg"],
        objects=[Effect("liver fibrosis")],
        relationship_types=[Inhibition()],
        subject_type=Chemical,
    )

    assert len(statements) == 1
    statement = statements[0]
    assert statement.context == "text and images"
    assert statement.evidence == Evidence(reasoning="The figure shows the inhibition.", source="text and images")
