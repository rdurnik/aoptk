from dataclasses import dataclass


@dataclass
class Evidence:
    """Auditable provenance attached to an extracted `Statement`.

    The evidence records what the model claimed as support for a statement, so a
    reader can audit the extraction without re-running it. A quoted `sentence`
    has been verified to occur verbatim in the source text before it is stored:
    a claimed sentence that does not match the source is dropped (`None`), so a
    hallucinated quote never reaches a statement.

    Attributes:
        section: Structural provenance (e.g. the publication section the
            statement came from). Reserved for future use and currently always
            None; structural parsing is a deliberate follow-up.
        sentence: The verbatim sentence (or, for tables, row/cell text) from the
            source that the model claims as support, validated to be a substring
            of the source text, or None when the model returned none or the
            claim could not be verified.
        reasoning: The model's own short justification for the classification.
            Model-generated, not verified against the source, and capped at two
            sentences by the prompt contract.
        source: Names where the statement came from, e.g. "table" or
            "text and images"; None for statements extracted from plain text.
    """

    section: str | None = None
    sentence: str | None = None
    reasoning: str | None = None
    source: str | None = None

    def to_dict(self) -> dict:
        """Convert the evidence to a plain dictionary."""
        return {
            "section": self.section,
            "sentence": self.sentence,
            "reasoning": self.reasoning,
            "source": self.source,
        }
