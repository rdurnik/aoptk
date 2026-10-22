from aoptk.chemical import Chemical
from aoptk.effect import Effect
from aoptk.gene import Gene
from aoptk.relationships.relationship_type import Causation
from aoptk.relationships.relationship_type import Inhibition
from aoptk.statement import Statement


def test_statement_with_chemical_subject():
    """A statement holds a chemical subject, the predicate label, an effect object and the context."""
    statement = Statement(
        subject=Chemical("thioacetamide"),
        predicate=Inhibition().positive,
        obj=Effect("liver fibrosis"),
        context="Thioacetamide inhibits liver fibrosis.",
    )

    assert statement.subject == Chemical("thioacetamide")
    assert statement.predicate == "inhibition"
    assert statement.obj == Effect("liver fibrosis")
    assert statement.context == "Thioacetamide inhibits liver fibrosis."


def test_statement_with_gene_subject():
    """Genes act as subjects the same way chemicals do."""
    statement = Statement(
        subject=Gene("BRCA1"),
        predicate=Causation().positive,
        obj=Effect("cancer"),
        context="BRCA1 causes cancer.",
    )

    assert statement.subject == Gene("BRCA1")
    assert statement.predicate == "causation"
    assert statement.obj == Effect("cancer")


def test_statement_equality():
    """Statements are equal when subject, predicate, object and context are equal."""
    statement = Statement(
        subject=Chemical("thioacetamide"),
        predicate="inhibition",
        obj=Effect("liver fibrosis"),
        context="some context",
    )
    same = Statement(
        subject=Chemical("thioacetamide"),
        predicate="inhibition",
        obj=Effect("liver fibrosis"),
        context="some context",
    )
    different_object = Statement(
        subject=Chemical("thioacetamide"),
        predicate="inhibition",
        obj=Effect("cirrhosis"),
        context="some context",
    )

    assert statement == same
    assert statement != different_object


def test_statement_str():
    """The string form reads as subject, predicate, object plus the context."""
    statement = Statement(
        subject=Chemical("thioacetamide"),
        predicate="inhibition",
        obj=Effect("liver fibrosis"),
        context="some context",
    )

    assert str(statement) == "thioacetamide inhibition liver fibrosis (context=some context)"
