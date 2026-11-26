from __future__ import annotations
import base64
import os
import typing
from itertools import product
from pathlib import Path
from typing import TYPE_CHECKING
from typing import Literal
import pandas as pd
from dotenv import load_dotenv
from jinja2 import Template
from openai import OpenAI
from openai.types.chat import ChatCompletionContentPartParam
from openai.types.chat import ChatCompletionUserMessageParam
from tenacity import Retrying
from tenacity import retry_if_exception_type
from tenacity import stop_after_attempt
from tenacity import wait_random_exponential
from aoptk.chemical import Chemical
from aoptk.evidence import Evidence
from aoptk.find_named_entity import FindNamedEntity
from aoptk.find_statement import FindStatement
from aoptk.literature.convert_image import ConvertImage
from aoptk.literature.convert_pdf_scan import ConvertPDFScan
from aoptk.literature.find_relevant_publication import FindRelevantPublication
from aoptk.named_entity import NamedEntity
from aoptk.relationships.relationship_type import Activation
from aoptk.relationships.relationship_type import Alleviation
from aoptk.relationships.relationship_type import Causation
from aoptk.relationships.relationship_type import Induction
from aoptk.relationships.relationship_type import Inhibition
from aoptk.relationships.relationship_type import Mitigation
from aoptk.relationships.relationship_type import Prevention
from aoptk.relationships.relationship_type import Promotion
from aoptk.relationships.relationship_type import Regulation
from aoptk.relationships.relationship_type import RelationshipType
from aoptk.statement import Statement

if TYPE_CHECKING:
    from collections.abc import Callable
    from collections.abc import Sequence
    from tenacity import RetryCallState

# Models used when the caller does not choose one. The e-infra endpoint retires models
# periodically, which used to mean grepping tests and examples for the retired name; both now
# refer to these constants, so a retirement is a one-line change here.
#
# `DEFAULT_VISION_MODEL` is what the image and scanned-PDF tasks use. There is no vision
# capability check in the library - the supported set is whatever the four `@pytest.mark.openai`
# vision tests accept, so verify those before changing this. Vision prompts are model-sensitive,
# and the endpoint reports a retired model as a bad-request error that the test suite classifies
# as an unavailable service and xfails; a retired value therefore silences those tests rather than
# failing them. `tests/test_llm_model_catalog.py` compares these two values against
# `models/llm_models.json` for that reason, and flags it in its output when either is archived.
DEFAULT_MODEL = "gpt-oss-120b"
# The model this named was reported archived by the provider, last seen 2026-08-26; the closest
# online model of the same family took its place. Vision capability of the replacement is not yet
# confirmed by a passing vision test.
DEFAULT_VISION_MODEL = "qwen3.5-int4"

topics = {
    Inhibition(),
    Causation(),
    Activation(),
    Promotion(),
    Prevention(),
    Induction(),
    Alleviation(),
    Mitigation(),
    Regulation(),
}


def other_topics_labels(relationship_type: RelationshipType) -> str:
    """Render the labels of all topics except the given one, in stable alphabetical order.

    Sorting is required for reproducibility: set iteration order depends on hashing and
    varies between processes, which would make rendered prompts (and thus LLM behavior)
    nondeterministic across runs.

    Args:
        relationship_type (RelationshipType): The relationship type to exclude.
    """
    remaining = {topic for topic in topics if topic != relationship_type}
    return ", ".join(sorted(topic.positive for topic in remaining))


class LLMFailureError(Exception):
    """Base class for capturing LLM failures."""

    def __init__(self):
        pass


class InvalidResponseError(Exception):
    """Raised when the LLM answers with content rejected by a task-supplied validator.

    Carries the rejected answer so the caller can still use it once the retry budget is
    exhausted. Deliberately not a subclass of LLMFailureError: exhausting the budget on
    rejected content still yields a (best effort) answer, unlike exhausting it on an empty one.
    """

    def __init__(self, response: str):
        super().__init__(f"LLM response rejected by validator: {response!r}")
        self.response = response


class TextGenerationAPI(
    FindNamedEntity,
    FindStatement,
    ConvertPDFScan,
    ConvertImage,
    FindRelevantPublication,
):
    """Text generation API using OpenAI."""

    role: Literal["user"] = "user"
    temperature: float = 0
    top_p: float = 1
    load_dotenv()
    client: OpenAI
    max_retries: int = 3
    timeout: int = 120
    # Retrying of the answer, on top of the transport-level retrying of `max_retries`:
    # a request that succeeds technically but yields unusable content (empty, or rejected
    # by a task-supplied validator) is re-requested up to `prompt_attempts` times. The two
    # layers multiply - with `max_retries=3` inside `prompt_attempts=3` a single call makes
    # at most 3 x 3 = 9 requests - so keep both small.
    prompt_attempts: int = 3
    prompt_backoff_multiplier: float = 0.5
    prompt_backoff_max: float = 30
    prompts_dir: Path = Path(__file__).resolve().parent / "prompts"
    named_entity_prompt_template: str = "named_entity_prompt.txt"
    statement_text_prompt_template: str = "statement_text_prompt.txt"
    statement_text_images_prompt_template: str = "statement_text_images_prompt.txt"
    statements_table_prompt_template: str = "statements_table_prompt.txt"
    normalization_prompt_template: str = "normalization_prompt.txt"
    convert_pdf_scan_prompt_template: str = "convert_pdf_scan_prompt.txt"
    convert_image_prompt_template: str = "convert_image_prompt.txt"
    find_relevant_publications_prompt_template: str = "find_relevant_publications_prompt.txt"
    categorize_text_prompt_template: str = "categorize_text_prompt.txt"

    specification_statement_text_prompt: str = ""
    specification_categorization_prompt: str = ""

    invalid_entity_response_patterns: typing.ClassVar[list[str]] = ["\n-", "\n*", "\n1.", "\n"]
    invalid_normalization_response_patterns: typing.ClassVar[list[str]] = ["\n-", "\n*", "\n1.", "\n", " ; "]

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        url: str = "https://llm.ai.e-infra.cz/v1",
        api_key: str | None = os.environ.get("CERIT_API_KEY"),
    ):
        self.model = model
        self.url = url
        self.api_key = api_key
        self.client = OpenAI(
            base_url=self.url,
            api_key=self.api_key,
            max_retries=self.max_retries,
            timeout=self.timeout,
        )

    def find_statements(
        self,
        text: str,
        subjects: Sequence[NamedEntity],
        objects: Sequence[NamedEntity],
        relationship_types: list[RelationshipType],
    ) -> list[Statement]:
        """Find statements between subjects and objects.

        Args:
            text (str): The input text.
            subjects (Sequence[NamedEntity]): Subject entities, all of one type.
            objects (Sequence[NamedEntity]): Object entities.
            relationship_types (list[RelationshipType]): The relationship types to classify.
        """
        self._check_exclusive_subjects(subjects)
        statements = []
        for subject, obj, relationship_type in product(subjects, objects, relationship_types):
            response = self._statement_prompt(text, subject, obj, relationship_type)
            if not response:
                continue
            fields = [field.strip() for field in response.split(" : ", maxsplit=2)]
            if predicate := self._select_relationship_type(fields[0], relationship_type):
                statements.append(
                    Statement(
                        subject=subject,
                        predicate=predicate,
                        obj=obj,
                        context=text,
                        evidence=self._build_evidence(fields[1:], source_text=text),
                    ),
                )
        return statements

    @staticmethod
    def _check_exclusive_subjects(subjects: Sequence[NamedEntity]) -> None:
        """Reject mixed subject types, which one analysis run never combines.

        Subjects are interchangeable but exclusive: a run uses either chemicals
        or genes as subjects, never both, so mixing is a silent correctness bug
        rather than a supported query.

        Args:
            subjects (Sequence[NamedEntity]): The subject entities to check.
        """
        labels = {type(subject).prompt_label for subject in subjects}
        if len(labels) > 1:
            message = f"Subjects must all be of one type, got {sorted(labels)}."
            raise ValueError(message)

    def _statement_prompt(
        self,
        text: str,
        subject: NamedEntity,
        obj: NamedEntity,
        relationship_type: RelationshipType,
    ) -> str:
        """Classify the relationship between a subject and an object.

        Args:
            text (str): The input text.
            subject (NamedEntity): The subject entity.
            obj (NamedEntity): The object entity.
            relationship_type (RelationshipType): The relationship type to classify.
        """
        content = self._render_prompt(
            self.statement_text_prompt_template,
            text=text,
            subject=subject.name,
            subject_label=type(subject).prompt_label,
            object=obj.name,
            object_label=type(obj).prompt_label,
            rel_type=relationship_type,
            other_topics=other_topics_labels(relationship_type),
            specification_statement_text_prompt=self.specification_statement_text_prompt,
        )

        return self._prompt(content, self._response_sentence_validator(text, sentence_index=1))

    def _render_prompt(self, template_name: str, **context: object) -> str:
        template_path = self.prompts_dir / template_name
        with template_path.open(encoding="utf-8") as template_file:
            template_content = template_file.read()
        return str(Template(template_content).render(**context))

    def _prompt(
        self,
        content: str | list[ChatCompletionContentPartParam],
        validator: Callable[[str], bool] | None = None,
    ) -> str:
        """Request a completion, retrying answers the transport accepts but we cannot use.

        A completion counts as unusable when it is empty (`LLMFailureError`) or when
        `validator` rejects it (`InvalidResponseError`). Both are retried with jittered
        backoff. Once the budget is exhausted an empty answer keeps raising
        `LLMFailureError`, while a merely rejected answer is returned as a best effort - the
        caller's own validation still applies to it, so no task starts trusting it.

        Args:
            content (str | list[ChatCompletionContentPartParam]): Prompt text or content parts.
            validator (Callable[[str], bool] | None): Rejects an answer worth re-requesting.
        """
        retrying = Retrying(
            retry=retry_if_exception_type((LLMFailureError, InvalidResponseError)),
            wait=wait_random_exponential(multiplier=self.prompt_backoff_multiplier, max=self.prompt_backoff_max),
            stop=stop_after_attempt(self.prompt_attempts),
            retry_error_callback=self._exhausted,
        )
        return retrying(self._single_prompt, content, validator)

    @staticmethod
    def _exhausted(retry_state: RetryCallState) -> str:
        """Return the best effort answer after the retry budget ran out, or re-raise."""
        exception = retry_state.outcome.exception() if retry_state.outcome else None
        if isinstance(exception, InvalidResponseError):
            return exception.response
        raise exception if exception is not None else LLMFailureError()

    def _single_prompt(
        self,
        content: str | list[ChatCompletionContentPartParam],
        validator: Callable[[str], bool] | None,
    ) -> str:
        """Perform one completion request, rejecting empty or invalid answers."""
        messages: list[ChatCompletionUserMessageParam] = [
            {
                "role": self.role,
                "content": content,
            },
        ]
        completion = self.client.chat.completions.create(
            model=self.model,
            temperature=self.temperature,
            top_p=self.top_p,
            messages=messages,
        )

        if not (response := completion.choices[0].message.content):
            raise LLMFailureError
        response = response.strip()
        if not response:
            raise LLMFailureError
        if validator is not None and not validator(response):
            raise InvalidResponseError(response)
        return response

    def _select_relationship_type(self, response: str, relationship_type: RelationshipType) -> str | None:
        """Select the relationship type based on the response.

        Args:
            response (str): The response from the model indicating the relationship type.
            relationship_type (RelationshipType): The relationship type to classify.
        """
        if response == relationship_type.positive:
            return relationship_type.positive
        if response == relationship_type.negative:
            return relationship_type.negative
        return None

    def _response_sentences(self, response: str, sentence_index: int) -> list[str]:
        """Return the evidence sentences claimed in a statement response.

        Claims that are the literal "none" or empty make no assertion about the source
        and are left out.

        Args:
            response (str): The raw statement response, one line per claimed statement.
            sentence_index (int): The position of the claimed sentence in a colon-separated
                response line: 1 for the single-statement text path, 2 for the paths whose
                lines also name a subject.
        """
        sentences = []
        for raw_line in response.splitlines():
            fields = [field.strip() for field in raw_line.strip().split(" : ", maxsplit=3)]
            sentence = fields[sentence_index] if len(fields) > sentence_index else ""
            if sentence and sentence.lower() != "none":
                sentences.append(sentence)
        return sentences

    def _response_sentence_validator(self, source_text: str, sentence_index: int) -> Callable[[str], bool]:
        """Build a `_prompt` validator that rejects responses claiming unverifiable sentences.

        Every sentence a statement response claims as evidence must occur verbatim
        (whitespace-normalized) in `source_text`; a hallucinated quote is re-requested by
        the retry loop instead of entering the output.
        `InvalidResponseError` carries the rejected response, so the best-effort answer
        the retry budget leaves behind is re-checked at statement build time as well.

        Args:
            source_text (str): The text the claimed sentences must come from.
            sentence_index (int): The position of the claimed sentence in a response line.
        """
        return lambda response: all(
            self._is_verbatim(sentence, source_text)
            for sentence in self._response_sentences(response, sentence_index)
        )

    @staticmethod
    def _is_verbatim(sentence: str, text: str) -> bool:
        """Check that a claimed sentence occurs in a text, ignoring runs of whitespace.

        Args:
            sentence (str): The claimed verbatim sentence.
            text (str): The source text to find it in.
        """
        return " ".join(sentence.split()) in " ".join(text.split())

    @staticmethod
    def _normalize_evidence_field(value: str | None) -> str | None:
        """Treat a literal "none" or an empty response field as the absence of evidence.

        Args:
            value (str | None): The raw response field, or None when it was absent.
        """
        stripped = value.strip() if value is not None else ""
        if not stripped or stripped.lower() == "none":
            return None
        return stripped

    def _build_evidence(
        self,
        fields: Sequence[str],
        source_text: str,
        source: str | None = None,
    ) -> Evidence | None:
        """Build evidence from the `sentence : reasoning` tail fields of a response line.

        A claimed sentence that does not occur verbatim in `source_text` is dropped, so a
        quoted-but-unverified sentence never reaches a statement - not even when the retry
        budget was exhausted and `_prompt` returned the rejected answer best effort. The
        reasoning is model-generated by contract and kept as returned. When every field is
        None and no source is given - the model returned no evidence at all - no evidence
        object is created, so statements without provenance stay free of empty noise.

        Args:
            fields (Sequence[str]): The trailing response fields, the optional sentence and
                reasoning in that order; fewer fields than promised are tolerated.
            source_text (str): The text a claimed sentence must have come from.
            source (str | None): Origin label stored on the evidence, e.g. "table".
        """
        sentence = self._normalize_evidence_field(fields[0]) if len(fields) > 0 else None
        reasoning = self._normalize_evidence_field(fields[1]) if len(fields) > 1 else None
        if sentence is not None and not self._is_verbatim(sentence, source_text):
            sentence = None
        if sentence is None and reasoning is None and source is None:
            return None
        return Evidence(sentence=sentence, reasoning=reasoning, source=source)

    def find_named_entities(self, text: str, entity_type: type[NamedEntity]) -> list[NamedEntity]:
        """Find named entities of the given type in the given text.

        A response rejected by the entity validation rules is re-requested before it
        is parsed, and the last attempt is used if none of them is accepted.

        Args:
            text (str): The input text to search for entities.
            entity_type (type[NamedEntity]): The type of entity to find, e.g. `Chemical` or `Gene`.
        """
        validator = self._response_validator(self.invalid_entity_response_patterns)
        response = self._prompt(
            self._render_prompt(
                self.named_entity_prompt_template,
                text=text,
                entity_label=entity_type.prompt_label,
                prompt_guidance=entity_type.prompt_guidance,
            ),
            validator,
        )
        if entity_type.lowercase_names:
            response = response.lower()
        if response.strip().lower() == "none" or self.is_invalid_response(
            response,
            self.invalid_entity_response_patterns,
        ):
            return []
        return [entity_type(name=entity.strip()) for entity in response.split(" ; ")] if response.strip() else []

    def _response_validator(self, invalid_response_patterns: list[str]) -> Callable[[str], bool]:
        """Build a `_prompt` validator that rejects answers matching the given patterns.

        Args:
            invalid_response_patterns (list[str]): Patterns that mark a response as invalid.
        """
        return lambda response: not self.is_invalid_response(response, invalid_response_patterns)

    def is_invalid_response(self, response: str, invalid_response_patterns: list[str]) -> bool:
        r"""Check if the response from the model is invalid for chemical extraction.

        Args:
            response (str): The response from the model.
            invalid_response_patterns (list[str]): List of patterns that indicate an invalid response.
        """
        return bool(any(pattern in response.lower() for pattern in invalid_response_patterns))

    def _encode_image(self, image_path: str) -> tuple[str, str]:
        """Encode the image at the given path to a base64 string and return MIME type.

        Args:
            image_path (str): The path to the image to encode.

        Returns:
            tuple[str, str]: A tuple of (base64_encoded_image, mime_type).
        """
        ext = Path(image_path).suffix.lower()
        mime_type = f"image/{ext[1:]}"

        with Path(image_path).open("rb") as image_file:
            base64_image = base64.b64encode(image_file.read()).decode("utf-8")
        return base64_image, mime_type

    def _process_colon_separated_statements_response(  # noqa: PLR0913
        self,
        response: str,
        obj: NamedEntity,
        relationship_type: RelationshipType,
        subject_type: type[NamedEntity],
        context: str,
        source_text: str,
    ) -> list[Statement]:
        """Process the response from the model that is colon separated.

        Each line is `subject_name : relationship : sentence : reasoning`; lines with
        fewer fields than promised are tolerated and simply carry no evidence beyond
        the source.

        Args:
            response (str): The response from the model.
            obj (NamedEntity): The object entity.
            relationship_type (RelationshipType): The relationship type to classify.
            subject_type (type[NamedEntity]): The type of subject entity named in the response.
            context (str): The context stored on the created statements, e.g. "table"; it
                names exactly where these statements came from, so it is also recorded as
                the evidence source.
            source_text (str): The material the claimed sentences are validated against -
                the table text or the provided text, depending on the path.
        """
        statements = []
        for raw_line in response.splitlines():
            line = raw_line.strip()
            if " : " not in line:
                continue

            fields = [field.strip() for field in line.split(" : ", maxsplit=3)]
            subject_name = fields[0]
            if subject_type.lowercase_names:
                subject_name = subject_name.lower()
            classification = fields[1].lower()

            predicate = self._select_relationship_type(classification, relationship_type)
            if predicate is None:
                continue

            statements.append(
                Statement(
                    subject=subject_type(name=subject_name),
                    predicate=predicate,
                    obj=obj,
                    context=context,
                    evidence=self._build_evidence(fields[2:], source_text, context),
                ),
            )

        return statements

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
        statements = []
        for obj, relationship_type in product(objects, relationship_types):
            statements.extend(
                self._classify_statements_in_table(
                    table_df,
                    obj,
                    relationship_type,
                    subject_type,
                ),
            )
        return statements

    def _classify_statements_in_table(
        self,
        table_df: pd.DataFrame,
        obj: NamedEntity,
        relationship_type: RelationshipType,
        subject_type: type[NamedEntity],
    ) -> list[Statement]:
        """Classify statements between subjects and an object in a table.

        Args:
            table_df (pd.DataFrame): Pandas DataFrame.
            obj (NamedEntity): The object entity.
            relationship_type (RelationshipType): The relationship type to classify.
            subject_type (type[NamedEntity]): The type of subject entity to discover in the table.
        """
        table_text = table_df.to_csv(index=False)

        content = self._render_prompt(
            self.statements_table_prompt_template,
            object=obj.name,
            object_label=type(obj).prompt_label,
            subject_label=subject_type.prompt_label,
            prompt_guidance=subject_type.prompt_guidance,
            rel_type=relationship_type,
            table=table_text,
        )

        validator = self._response_sentence_validator(table_text, sentence_index=2)
        if response := self._prompt(content, validator):
            return self._process_colon_separated_statements_response(
                response,
                obj,
                relationship_type,
                subject_type,
                "table",
                table_text,
            )
        return []

    def select_chemical(self, chemical: Chemical, chemical_list: list[Chemical]) -> Chemical:
        """Normalize the chemical name by finding a matching name in the chemical list.

        This is a selection against a caller-provided list, not an implementation of
        the `NormalizeChemical` interface: that interface normalizes against an
        external resource (PubChem, MeSH) from the chemical alone, while this
        method needs the candidate list and is therefore deliberately not
        substitutable for it.

        Args:
            chemical (Chemical): The chemical to normalize.
            chemical_list (list[Chemical]): The list of chemicals to match against.

        Returns:
            Chemical: The normalized chemical.
        """
        if matching_name := self._find_matching_name(chemical, chemical_list):
            chemical.heading = matching_name.name
        return chemical

    def _find_matching_name(self, chemical: Chemical, chemical_list: list[Chemical]) -> Chemical | None:
        """Find a matching chemical name in the chemical list.

        A response rejected by the normalization validation rules is re-requested before it
        is used, and the last attempt is used if none of them is accepted.

        Args:
            chemical (Chemical): The chemical to find a match for.
            chemical_list (list[Chemical]): The list of chemicals to match against.

        Returns:
            Chemical: The matching chemical name, or None if no match is found.
        """
        content = self._render_prompt(
            self.normalization_prompt_template,
            chem=chemical.name,
            list_of_chemical_names="\n".join([chem.name for chem in chemical_list]),
        )
        validator = self._response_validator(self.invalid_normalization_response_patterns)

        response = self._prompt(content, validator).lower()
        if response == "none" or self.is_invalid_response(response, self.invalid_normalization_response_patterns):
            return chemical
        return Chemical(name=response)

    def convert_pdf_scan(
        self,
        img_base64: str,
        mime_type: str,
    ) -> str:
        """Extract text from a base64-encoded image.

        Args:
            img_base64 (str): Base64-encoded image data.
            mime_type (str): MIME type of the image. Defaults to "image/jpeg".

        Returns:
            str: Extracted text from the image.
        """
        content: list[ChatCompletionContentPartParam] = [
            {
                "type": "text",
                "text": self._render_prompt(self.convert_pdf_scan_prompt_template),
            },
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{img_base64.strip()}"}},
        ]

        if response := self._prompt(content):
            return response
        return ""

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
        statements = []
        for obj, relationship_type in product(objects, relationship_types):
            statements.extend(
                self._classify_statements_in_text_and_images(
                    text,
                    image_paths,
                    obj,
                    relationship_type,
                    subject_type,
                ),
            )
        return statements

    def _classify_statements_in_text_and_images(
        self,
        text: str,
        image_paths: list[str],
        obj: NamedEntity,
        relationship_type: RelationshipType,
        subject_type: type[NamedEntity],
    ) -> list[Statement]:
        """Classify statements between subjects and an object in the given text and images combined.

        Args:
            text (str): The input text.
            image_paths (list[str]): List of paths to images.
            obj (NamedEntity): The object entity.
            relationship_type (RelationshipType): The relationship type to classify.
            subject_type (type[NamedEntity]): The type of subject entity to discover in the text and images.
        """
        encoded_images = [self._encode_image(image_path) for image_path in image_paths]

        statements = []

        content: list[ChatCompletionContentPartParam] = [
            {
                "type": "text",
                "text": self._render_prompt(
                    self.statement_text_images_prompt_template,
                    text=text,
                    object=obj.name,
                    object_label=type(obj).prompt_label,
                    subject_label=subject_type.prompt_label,
                    prompt_guidance=subject_type.prompt_guidance,
                    rel_type=relationship_type,
                ),
            },
        ]

        content.extend(
            {
                "type": "image_url",
                "image_url": {"url": f"data:{mime_type};base64,{img}"},
            }
            for img, mime_type in encoded_images
        )

        validator = self._response_sentence_validator(text, sentence_index=2)
        response = self._prompt(content, validator)

        if response:
            statements.extend(
                self._process_colon_separated_statements_response(
                    response,
                    obj,
                    relationship_type,
                    subject_type,
                    "text and images",
                    text,
                ),
            )
        return statements

    def convert_image(
        self,
        image_path: str,
        text: str,
    ) -> str:
        """Convert an image to text.

        Args:
            image_path (str): Path to the image.
            text (str): The full text of the publication for context.
        """
        base64_image, mime_type = self._encode_image(image_path)

        content: list[ChatCompletionContentPartParam] = [
            {
                "type": "text",
                "text": self._render_prompt(self.convert_image_prompt_template, text=text),
            },
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{base64_image}"}},
        ]

        if response := self._prompt(content):
            return response
        return ""

    def find_relevant_publications(self, question: str, text: str) -> bool | None:
        """Answer the question based on a given text.

        Args:
            question (str): The question to search for relevant publications.
            text (str): The extracted text of the publication.
        """
        if response := self._prompt(
            self._render_prompt(self.find_relevant_publications_prompt_template, question=question, text=text),
        ).lower():
            if response == "yes":
                return True
            if response == "no":
                return False
        return None

    def categorize_text(self, text: str, categories: list[str]) -> str | None:
        """Categorize the given text into one of the specified categories.

        Args:
            text (str): The text to categorize.
            categories (list[str]): The list of available categories.

        Returns:
            str | None: The categorized label or None if no match is found.
        """
        if response := self._prompt(
            self._render_prompt(self.categorize_text_prompt_template, text=text, categories=", ".join(categories)),
        ).lower():
            if response == "none":
                return None
            return response
        return None
