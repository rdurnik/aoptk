from dataclasses import dataclass
from aoptk.named_entity import NamedEntity


@dataclass
class Statement:
    """Data structure representing a statement about a subject and an object.

    A statement is the abstract subject - predicate - object - context quad: the
    `subject` acts on the `obj`, the `predicate` names how (the positive or
    negative label of a `RelationshipType`, e.g. "inhibition"), and the `context`
    is the verbatim text the statement was extracted from.
    """

    subject: NamedEntity
    predicate: str
    obj: NamedEntity
    context: str

    def __str__(self) -> str:
        """Return a human-friendly string for the statement."""
        return f"{self.subject} {self.predicate} {self.obj} (context={self.context})"
