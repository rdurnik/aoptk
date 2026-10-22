# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Changed

- Generalized the extraction model from "chemical - relationship - effect" to an abstract
  **subject - predicate - object - context** quad, and added genes as a second subject type
  ([#148](https://github.com/RECETOX/aoptk/issues/148)). Subject types are interchangeable
  but exclusive: one analysis run uses either chemicals or genes as subjects, never both.
  One generic prompt template covers all subject/object combinations, with entity-specific
  rules supplied by each entity type.

### Breaking changes

Rename mapping, to batch with the earlier `Inhibitive`/`Causative` renames:

| Before | After |
| --- | --- |
| `aoptk.relationships.relationship.Relationship` | `aoptk.statement.Statement`, with `subject`, `predicate`, `obj` (was `chemical`, `relationship_type`, `effect`) and `context` |
| `aoptk.find_chemical.FindChemical.find_chemicals(text)` | `aoptk.find_named_entity.FindNamedEntity.find_named_entities(text, entity_type)` |
| `aoptk.relationships.find_relationship.FindRelationship.find_relationships_in_text(text, chemicals, effects, relationship_types)` | `aoptk.find_statement.FindStatement.find_statements(text, subjects, objects, relationship_types)` |
| `find_relationships_in_table(table_df, effects, relationship_types)` | `find_statements_in_table(table_df, objects, relationship_types, subject_type)` |
| `find_relationships_in_text_and_images(text, image_paths, relationship_types, effects)` | `find_statements_in_text_and_images(text, image_paths, objects, relationship_types, subject_type)` |
| `TextGenerationAPI.normalize_chemical(chemical, chemical_list)` | `TextGenerationAPI.select_chemical(chemical, chemical_list)` |
| `TextGenerationAPI.specification_relationship_text_prompt` | `TextGenerationAPI.specification_statement_text_prompt` |
| `TextGenerationAPI.invalid_chemical_response_patterns` | `TextGenerationAPI.invalid_entity_response_patterns` |
| prompt templates `chemical_prompt.txt`, `relationship_text_prompt.txt`, `relationships_table_prompt.txt`, `relationship_text_images_prompt.txt` | `named_entity_prompt.txt`, `statement_text_prompt.txt`, `statements_table_prompt.txt`, `statement_text_images_prompt.txt` |

Notes for the renames:

- `TextGenerationAPI.normalize_chemical` moved out of the `NormalizeChemical` interface as
  `select_chemical`: the interface normalizes against an external resource (PubChem, MeSH)
  from the chemical alone, while the LLM variant matches against a caller-provided list, so
  the two were never substitutable for each other.
- `find_statements_in_table` and `find_statements_in_text_and_images` take the subject type
  explicitly (`subject_type=Chemical` or `subject_type=Gene`), because they discover their
  subjects from the material itself and the run must commit to one subject type.
- `find_statements_in_text_and_images` also fixes a historical parameter-order mismatch
  between the interface and its implementation (`relationship_types` and `effects` were
  reversed); pass `objects` before `relationship_types`.
- Statement predicates keep storing the positive/negative *label* of a
  `RelationshipType` (e.g. `"inhibition"`, `"no inhibition"`), as `Relationship` did before.

### Added

- `aoptk.named_entity.NamedEntity` as the shared base of `Chemical`, `Effect` and `Gene`,
  carrying the `prompt_label`, `lowercase_names` and `prompt_guidance` used by the generic
  prompt templates.
- `aoptk.gene.Gene` as a second statement subject type; gene names keep their conventional
  capitalisation (e.g. `BRCA1`).
- Interface-conformance tests that assert every ABC method is implemented with a matching
  signature, catching the two historical Liskov violations.
