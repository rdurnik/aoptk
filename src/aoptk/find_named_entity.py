from __future__ import annotations
from abc import ABC
from abc import abstractmethod
from aoptk.named_entity import NamedEntity


class FindNamedEntity(ABC):
    """Interface for finding named entities in text."""

    @abstractmethod
    def find_named_entities(self, text: str, entity_type: type[NamedEntity]) -> list[NamedEntity]:
        """Find named entities of the given type in the given text.

        Args:
            text (str): The input text.
            entity_type (type[NamedEntity]): The type of entity to find, e.g. `Chemical` or `Gene`.
        """
