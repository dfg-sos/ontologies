"""The vocabularies of this repository: `<name>.ttl` (the source of the current version), optionally
`<name>-shapes.ttl` (SHACL shapes, released with it), and the release copies
`releases/<name>/<version>/<name>.owl` (RDF/XML, the published files). A retired vocabulary has no
source any more: its last release is its current version, and its releases stay published."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from rdflib import OWL, RDF, Graph, URIRef
from rdflib.term import Node

from . import rdf_xml

ROOT = Path(__file__).resolve().parents[2]
BASE = "https://dfg-sos.github.io/ontologies/"
VOCABULARIES = ["eo-formats", "resource-demand"]
# Retired vocabularies, with the note their pages show: no longer edited and without `<name>.ttl`. The site keeps
# serving every release and, as `<name>.owl`, the last one, so documents and releases that refer to them keep working.
RETIRED = {
    "cwl": "Retired since eo-formats 2.0.0, which declares these fields itself: use eo:crs instead of sos:expectedCRS "
    "and eo:geometryType instead of sos:expectedGeometryType. Documents using the sos: fields keep working:",
}
TERM_TYPES = [OWL.Class, OWL.DatatypeProperty, OWL.ObjectProperty, OWL.AnnotationProperty, OWL.NamedIndividual]
VERSION = re.compile(r"\d+\.\d+\.\d+")
RELEASE_IRI = re.compile(re.escape(BASE) + r"releases/([a-z0-9-]+)/(\d+\.\d+\.\d+)/\1\.owl")


FORMATS = {".ttl": "turtle", ".owl": "xml"}


def load(path: Path) -> Graph:
    """A Turtle or RDF/XML file. Only the file's own prefixes are bound, not rdflib's defaults."""
    graph = Graph(bind_namespaces="none")
    graph.parse(path, format=FORMATS[path.suffix])
    return graph


def to_rdf_xml(graph: Graph) -> str:
    """Deterministic RDF/XML with typed elements (<owl:Class>), as OWL tools write it."""
    return rdf_xml.serialize(graph)


def uris(nodes: Iterable[Node]) -> set[URIRef]:
    return {node for node in nodes if isinstance(node, URIRef)}


def declared(graph: Graph) -> set[URIRef]:
    """Classes, properties and individuals declared in `graph`."""
    return uris(s for t in TERM_TYPES for s in graph.subjects(RDF.type, t))


def local(term: Node) -> str:
    text = str(term)
    return text.rsplit("#", 1)[-1] if "#" in text else text


def pinned_release(iri: str) -> tuple[str, str] | None:
    """(name, version) if `iri` is the release copy of a vocabulary of this repository."""
    match = RELEASE_IRI.fullmatch(iri)
    return (match[1], match[2]) if match else None


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


@dataclass
class Vocabulary:
    """One version of a vocabulary."""

    name: str
    graph: Graph = field(repr=False)
    retired: str = ""  # the note of a retired vocabulary (RETIRED), else empty

    @property
    def iri(self) -> URIRef:
        return URIRef(BASE + self.name)

    @property
    def namespace(self) -> str:
        return f"{BASE}{self.name}#"

    def header(self, prop: URIRef) -> str:
        return str(self.graph.value(self.iri, prop) or "")

    @property
    def version(self) -> str:
        return self.header(OWL.versionInfo)

    @cached_property
    def terms(self) -> set[URIRef]:
        return declared(self.graph)

    @property
    def imports(self) -> set[str]:
        return {str(o) for o in self.graph.objects(self.iri, OWL.imports)}

    @property
    def source(self) -> Path:
        """The Turtle file that is edited."""
        return ROOT / f"{self.name}.ttl"

    def release_dir(self, version: str) -> Path:
        return ROOT / "releases" / self.name / version

    def release_source(self, version: str) -> Path:
        """The published RDF/XML copy of a release."""
        return self.release_dir(version) / f"{self.name}.owl"

    def release_turtle(self, version: str) -> Path:
        """The Turtle source of a release; releases before the switch to Turtle have none."""
        return self.release_dir(version) / f"{self.name}.ttl"

    def release_iri(self, version: str) -> URIRef:
        return URIRef(f"{BASE}releases/{self.name}/{version}/{self.name}.owl")

    @property
    def shapes_name(self) -> str:
        return f"{self.name}-shapes"

    @property
    def shapes_iri(self) -> URIRef:
        return URIRef(BASE + self.shapes_name)

    @property
    def shapes_source(self) -> Path:
        """SHACL shapes for the use of the vocabulary's terms (optional), released with the vocabulary."""
        return ROOT / f"{self.shapes_name}.ttl"

    @property
    def has_shapes(self) -> bool:
        return self.shapes_source.exists()

    def release_shapes(self, version: str) -> Path:
        """The shapes of a release; releases before the shapes were added have none."""
        return self.release_dir(version) / f"{self.shapes_name}.ttl"

    def release_shapes_iri(self, version: str) -> URIRef:
        return URIRef(f"{BASE}releases/{self.name}/{version}/{self.shapes_name}.ttl")

    @cached_property
    def releases(self) -> list[str]:
        """Released versions, newest first."""
        found = [p.parent.name for p in (ROOT / "releases" / self.name).glob(f"*/{self.name}.owl")]
        return sorted((v for v in found if VERSION.fullmatch(v)), key=version_key, reverse=True)

    def release(self, version: str) -> Vocabulary:
        return Vocabulary(self.name, load(self.release_source(version)), self.retired)


def load_all() -> dict[str, Vocabulary]:
    """The current version of every vocabulary, by name; of a retired one its last release."""
    vocabularies = {name: Vocabulary(name, load(ROOT / f"{name}.ttl")) for name in VOCABULARIES}
    for name, note in RETIRED.items():
        retired = Vocabulary(name, Graph(), note)
        vocabularies[name] = retired.release(retired.releases[0])
    return vocabularies
