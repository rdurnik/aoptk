from dataclasses import dataclass
from aoptk.evidence import Evidence
from aoptk.named_entity import NamedEntity


@dataclass
class Statement:
    """Data structure representing a statement about a subject and an object.

    A statement is the abstract subject - predicate - object - context quad: the
    `subject` acts on the `obj`, the `predicate` names how (the positive or
    negative label of a `RelationshipType`, e.g. "inhibition"), and the `context`
    is the verbatim text the statement was extracted from (or a literal naming
    the material, e.g. "table").

    The optional `evidence` carries auditable provenance for the extraction -
    the claimed source sentence, the model's reasoning and the origin - with its
    fields documented on `Evidence`.
    """

    subject: NamedEntity
    predicate: str
    obj: NamedEntity
    context: str
    evidence: Evidence | None = None

    def __str__(self) -> str:
        """Return a human-friendly string for the statement, including evidence when present."""
        parts = [f"context={self.context}"]
        if self.evidence is not None:
            if self.evidence.source is not None:
                parts.append(f"source={self.evidence.source}")
            if self.evidence.sentence is not None:
                parts.append(f"sentence={self.evidence.sentence}")
            if self.evidence.reasoning is not None:
                parts.append(f"reasoning={self.evidence.reasoning}")
        return f"{self.subject} {self.predicate} {self.obj} ({', '.join(parts)})"

    def to_dict(self) -> dict:
        """Convert the statement to a plain dictionary with the evidence fields flattened in.

        The four evidence keys (`source`, `section`, `sentence`, `reasoning`) are present
        even when there is no evidence, as None values.
        """
        if self.evidence is None:
            evidence = {"section": None, "sentence": None, "reasoning": None, "source": None}
        else:
            evidence = self.evidence.to_dict()
        return {
            "subject": str(self.subject),
            "predicate": self.predicate,
            "object": str(self.obj),
            **evidence,
        }
