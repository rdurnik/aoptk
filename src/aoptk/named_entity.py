from __future__ import annotations
from abc import ABC
from typing import ClassVar


class NamedEntity(ABC):
    """Base class for named entities that can act as statement subjects or objects.

    An entity is anything the pipeline can discover in a text and relate to other
    entities, e.g. a chemical, an effect or a gene. Instances are considered equal
    when their `name` values are equal, and they hash on their name so they can be
    used as dict keys or set members.

    Entity-specific capabilities such as chemical normalization (`heading`,
    `synonyms`, `similar`, `to_dict`) deliberately stay off this base class: keeping
    the base minimal is what makes it usable for both subject and object roles
    without forcing chemical semantics onto genes and effects.

    Class attributes:
        prompt_label: Label used to qualify the entity in the generic prompt
            templates, e.g. "chemical" so that prompts read "the chemical
            paracetamol". Deliberately a class attribute rather than derived from
            the class name, so the rendered text is a deliberate choice ("gene",
            not "Gene") and swappable during prompt tuning. Subclasses must set it.
        lowercase_names: Whether names of this entity type are expected in
            lowercase (chemicals) or keep their conventional capitalisation (gene
            symbols such as BRCA1). Controls both what the prompts ask for and
            how parsed responses are normalized.
        prompt_guidance: Entity-specific extraction rules rendered into the generic
            prompt templates. Empty for entity types without extra rules; concerns
            such as not expanding chemical formulas live here rather than in the
            shared templates, so they only apply to the entities they belong to.
    """

    prompt_label: ClassVar[str]
    lowercase_names: ClassVar[bool] = True
    prompt_guidance: ClassVar[str] = ""

    def __init__(self, name: str):
        """Create a `NamedEntity`.

        Args:
            name: The given name of the entity.
        """
        self._name = name

    @property
    def name(self) -> str:
        """Return the entity's name."""
        return self._name

    def __str__(self) -> str:
        """Return a human-friendly string for the entity (its name)."""
        return self._name

    def __eq__(self, other: object) -> bool:
        """Compare the entity to another entity or to a string, by name."""
        if isinstance(other, NamedEntity):
            return self.name == other.name
        return self.name == str(other)

    def __hash__(self) -> int:
        """Return a hash based on the entity name."""
        return hash(self.name)
