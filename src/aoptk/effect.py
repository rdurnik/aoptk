from typing import ClassVar
from aoptk.named_entity import NamedEntity


class Effect(NamedEntity):
    """Data structure representing a biological effect (adverse outcome / key event)."""

    prompt_label: ClassVar[str] = "effect"

    def __init__(self, name: str):
        """Create an `Effect`.

        Args:
            name: The canonical name of the effect.
        """
        super().__init__(name)
