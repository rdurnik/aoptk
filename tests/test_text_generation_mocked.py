from types import SimpleNamespace
import pytest
from pytest_mock import MockerFixture
from aoptk.chemical import Chemical
from aoptk.effect import Effect
from aoptk.gene import Gene
from aoptk.relationships.relationship_type import Inhibition
from aoptk.text_generation_api import TextGenerationAPI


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
