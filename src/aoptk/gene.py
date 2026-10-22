from aoptk.named_entity import NamedEntity


class Gene(NamedEntity):
    """Data structure representing a gene.

    Genes are statement subjects complementary to chemicals: one analysis run
    uses either chemicals or genes as subjects, never both. Gene names keep
    their conventional capitalisation (e.g. BRCA1), unlike chemical names which
    are lowercased.
    """

    prompt_label = "gene"
    lowercase_names = False
