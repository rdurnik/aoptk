import os
from pathlib import Path
import pandas as pd
from openai import APIError
from aoptk.chemical import Chemical
from aoptk.effect import Effect
from aoptk.relationships.relationship_type import Causation
from aoptk.relationships.relationship_type import Inhibition
from aoptk.statement import Statement
from aoptk.text_generation_api import LLMFailureError
from aoptk.text_generation_api import TextGenerationAPI

litellm_api_key = os.getenv("LITELLM_API_KEY")


def write_statements(publication_id: str, statements: list[Statement]) -> None:
    """Writes the statements, with their evidence, to a TSV file."""
    Path("relationships").mkdir(exist_ok=True)
    with Path(f"relationships/{publication_id}.tsv").open("w") as f_out:
        f_out.write("id\tchemical\teffect\trelationship\tsource\tsection\tsentence\treasoning\n")
        for statement in statements:
            values = statement.to_dict()
            row = [
                publication_id,
                values["subject"],
                values["object"],
                values["predicate"],
                values["source"],
                values["section"],
                values["sentence"],
                values["reasoning"],
            ]
            # Whitespace runs inside TSV cells would break the one-statement-per-row layout.
            f_out.write("\t".join("none" if value is None else " ".join(str(value).split()) for value in row) + "\n")


def write_chemicals(publication_id: str, chemicals: list[Chemical]) -> None:
    """Writes the chemicals to a TSV file."""
    Path("chemicals").mkdir(exist_ok=True)
    df = pd.DataFrame([chem.to_dict() for chem in chemicals])
    df.to_csv(f"chemicals/{publication_id}.tsv", sep="\t", index=False)


publications = list(Path("publications").iterdir())[:3]
effects = [Effect("liver fibrosis"), Effect("liver cell death")]
relationship_types = [Causation(), Inhibition()]

# TextGenerationAPI already retries transient failures of a single request, so a publication
# that still fails here is recorded and skipped rather than re-queued.
api = TextGenerationAPI(model="gpt-oss-120b", api_key=litellm_api_key)
failed = []

for publication in publications:
    with Path.open(publication) as f_in:
        text = f_in.read()

    publication_id = Path(publication).stem

    try:
        if not Path(f"chemicals/{publication_id}.tsv").exists():
            write_chemicals(publication_id, api.find_named_entities(text, Chemical))

        chemicals = pd.read_csv(f"chemicals/{publication_id}.tsv", sep="\t")["name"].tolist()
        statements = TextGenerationAPI(api_key=litellm_api_key).find_statements(
            text=text,
            subjects=[Chemical(name=name) for name in chemicals],
            objects=effects,
            relationship_types=relationship_types,
        )
        write_statements(publication_id, statements)
    except (LLMFailureError, APIError):
        failed.append(publication)
