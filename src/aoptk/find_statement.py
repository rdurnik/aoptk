from __future__ import annotations
from abc import ABC
from abc import abstractmethod
from typing import TYPE_CHECKING
import pandas as pd
from aoptk.named_entity import NamedEntity
from aoptk.relationships.relationship_type import RelationshipType

if TYPE_CHECKING:
    from collections.abc import Sequence
    from aoptk.statement import Statement


class FindStatement(ABC):
    """Interface for finding statements in text, tables and images.

    Subjects are interchangeable but exclusive: one analysis run uses either
    chemicals or genes as subjects, never both. Methods that discover their
    subjects from the material itself (tables, images) therefore take the
    subject type explicitly.
    """

    @abstractmethod
    def find_statements(
        self,
        text: str,
        subjects: Sequence[NamedEntity],
        objects: Sequence[NamedEntity],
        relationship_types: list[RelationshipType],
    ) -> list[Statement]:
        """Find statements between subjects and objects in the given text.

        Args:
            text (str): The input text.
            subjects (Sequence[NamedEntity]): Subject entities, all of one type.
            objects (Sequence[NamedEntity]): Object entities.
            relationship_types (list[RelationshipType]): The relationship types to classify.
        """

    @abstractmethod
    def find_statements_in_table(
        self,
        table_df: pd.DataFrame,
        objects: Sequence[NamedEntity],
        relationship_types: list[RelationshipType],
        subject_type: type[NamedEntity],
    ) -> list[Statement]:
        """Find statements between subjects and objects in a table.

        Args:
            table_df (pd.DataFrame): Pandas DataFrame.
            objects (Sequence[NamedEntity]): Object entities.
            relationship_types (list[RelationshipType]): The relationship types to classify.
            subject_type (type[NamedEntity]): The type of subject entity to discover in the table.
        """

    @abstractmethod
    def find_statements_in_text_and_images(
        self,
        text: str,
        image_paths: list[str],
        objects: Sequence[NamedEntity],
        relationship_types: list[RelationshipType],
        subject_type: type[NamedEntity],
    ) -> list[Statement]:
        """Find statements between subjects and objects in the given text and images combined.

        Args:
            text (str): The input text.
            image_paths (list[str]): List of paths to images.
            objects (Sequence[NamedEntity]): Object entities.
            relationship_types (list[RelationshipType]): The relationship types to classify.
            subject_type (type[NamedEntity]): The type of subject entity to discover in the text and images.
        """
