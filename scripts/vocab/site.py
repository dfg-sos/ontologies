"""The GitHub Pages site: per vocabulary the latest version and every release, as .owl, .ttl and HTML."""

from __future__ import annotations

import html
import re
import shutil
from itertools import groupby
from pathlib import Path

from rdflib import OWL, RDF, RDFS, Graph, URIRef
from rdflib.namespace import DCTERMS, SH
from rdflib.term import Node

from .model import ROOT, Vocabulary, load, local, pinned_release, to_rdf_xml, uris

SITE = ROOT / "_site"
STYLE = Path(__file__).with_name("style.css")
SECTIONS = [
    (OWL.Class, "Classes"),
    (OWL.ObjectProperty, "Properties"),
    (OWL.DatatypeProperty, "Properties (values)"),
    (OWL.AnnotationProperty, "Annotation properties"),
    (OWL.NamedIndividual, "Individuals"),
]


def esc(value: object) -> str:
    return html.escape(str(value))


def page(title: str, body: str, root: str, head: str = "") -> str:
    """`root` is the relative path from the page to the site root."""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>{head}
<link rel="stylesheet" href="{root}style.css"></head><body>
{body}
</body></html>
"""


def shapes_link(href: str) -> str:
    """` · SHACL shapes`, after the links to a vocabulary's files; nothing without `href`."""
    return f' · <a href="{esc(href)}">SHACL shapes</a>' if href else ""


def version_links(vocab: Vocabulary, root: str) -> str:
    links = [f'<a href="{root}releases/{vocab.name}/{v}/">{v}</a>' for v in vocab.releases]
    return ", ".join(links) or "none yet"


class Renderer:
    """Renders one version of a vocabulary. `root` is the relative path to the site root."""

    def __init__(self, vocab: Vocabulary, vocabularies: dict[str, Vocabulary], root: str, shapes_href: str = "") -> None:
        """`shapes_href` links to the SHACL shapes of this version, if it has any."""
        self.vocab, self.vocabularies, self.root, self.shapes_href = vocab, vocabularies, root, shapes_href

    def link(self, value: Node) -> str:
        text, name = str(value), esc(local(value))
        if text.startswith(self.vocab.namespace):
            return f'<a href="#{name}">{name}</a>'
        for other in self.vocabularies.values():
            if text.startswith(other.namespace):
                return f'<a href="{self.root}{other.name}#{name}">{esc(other.name)}:{name}</a>'
        if text.startswith(("http://", "https://")):
            return f'<a href="{esc(text)}">{esc(text)}</a>'
        return esc(text)

    def label(self, pred: Node) -> str:
        for graph in (self.vocab.graph, *(v.graph for v in self.vocabularies.values())):
            found = graph.value(pred, RDFS.label)
            if found is not None:
                return str(found)
        try:
            return self.vocab.graph.qname(str(pred))
        except ValueError:
            return str(pred)

    def term(self, term: URIRef) -> str:
        graph = self.vocab.graph
        rows = [
            f"<dt>{esc(self.label(pred))}</dt><dd>{self.link(obj)}</dd>"
            for pred, obj in sorted(graph.predicate_objects(term), key=lambda po: (str(po[0]), str(po[1])))
            if pred not in (RDF.type, RDFS.label)
        ]
        classes = sorted((t for t in uris(graph.objects(term, RDF.type)) if not t.startswith(str(OWL))), key=local)
        if classes:
            rows.insert(0, "<dt>instance of</dt><dd>" + ", ".join(self.link(c) for c in classes) + "</dd>")
        children = sorted(uris(graph.subjects(RDFS.subClassOf, term)), key=local)
        if children:
            rows.append("<dt>subclasses</dt><dd>" + ", ".join(self.link(c) for c in children) + "</dd>")
        members = sorted(uris(graph.subjects(RDF.type, term)), key=local)
        if members:
            rows.append("<dt>individuals</dt><dd>" + ", ".join(self.link(m) for m in members) + "</dd>")
        # Links to this term from other terms, e.g. the measures that apply to a format.
        incoming: dict[str, list[URIRef]] = {}
        for subject, pred in graph.subject_predicates(term):
            if pred not in (RDF.type, RDFS.subClassOf) and isinstance(subject, URIRef):
                incoming.setdefault(self.label(pred), []).append(subject)
        for label, subjects in sorted(incoming.items()):
            links = ", ".join(self.link(s) for s in sorted(subjects, key=local))
            rows.append(f"<dt>{esc(label)} (inverse)</dt><dd>{links}</dd>")
        return (
            f'<section id="{esc(local(term))}"><h3>{esc(graph.value(term, RDFS.label) or local(term))}</h3>'
            f"<p><code>{esc(term)}</code></p><dl>{''.join(rows)}</dl></section>"
        )

    def sections(self) -> str:
        out = []
        for term_type, heading in SECTIONS:
            terms = sorted(uris(self.vocab.graph.subjects(RDF.type, term_type)), key=lambda t: local(t).lower())
            if terms:
                out.append(f"<h2>{heading}</h2>" + "".join(self.term(t) for t in terms))
        return "".join(out)

    def imports(self) -> str:
        links = []
        for iri in sorted(self.vocab.imports):
            pinned = pinned_release(iri)
            if pinned:
                links.append(f'<a href="{self.root}releases/{pinned[0]}/{pinned[1]}/">{pinned[0]} {pinned[1]}</a>')
            else:
                links.append(f'<a href="{esc(iri)}">{esc(iri)}</a>')
        return f"<p>Imports {', '.join(links)}.</p>" if links else ""

    def status(self, latest: Vocabulary) -> str:
        vocab, name, root = self.vocab, self.vocab.name, self.root
        if vocab.retired:
            fixed = f"{root}releases/{name}/{esc(latest.version)}/{name}.owl"
            return (
                f'<p class="note">{esc(vocab.retired)} <code>{name}.owl</code> keeps serving the last release, '
                f'{esc(latest.version)} (<a href="{fixed}">fixed copy</a>).</p>'
            )
        if root:
            return (
                f'<p class="note">Release {esc(vocab.version)}, fixed: this file never changes. '
                f'Latest version: <a href="{root}{name}">{esc(latest.version)}</a>.</p>'
            )
        fixed = (
            f'<a href="releases/{name}/{esc(vocab.version)}/{name}.owl">fixed copy</a>'
            if vocab.version in vocab.releases
            else "not released yet"
        )
        return (
            f'<p class="note">Latest version {esc(vocab.version)} ({fixed}). '
            f"<code>{name}.owl</code> always serves the latest version and only grows: terms are never "
            f"removed or moved. To pin a version, use its release copy.</p>"
        )

    def render(self, latest: Vocabulary) -> str:
        """`latest` is the current version of the vocabulary; a release page links to it."""
        vocab, name, root = self.vocab, self.vocab.name, self.root
        title = vocab.header(DCTERMS.title) or name
        body = f"""<h1>{esc(title)}</h1>
{self.status(latest)}
<p>{esc(vocab.header(DCTERMS.description))}</p>
<p>Namespace <code>{esc(vocab.namespace)}</code> · version {esc(vocab.version)} ·
<a href="{name}.owl">RDF/XML</a> · <a href="{name}.ttl">Turtle</a>{shapes_link(self.shapes_href)}</p>
<p>Releases: {version_links(latest, root)}</p>
{self.imports()}
{self.sections()}
<p><small>Generated by scripts/build.py. <a href="{root}">All vocabularies</a>.</small></p>"""
        head = (
            f'\n<link rel="alternate" type="application/rdf+xml" href="{name}.owl">'
            f'\n<link rel="alternate" type="text/turtle" href="{name}.ttl">'
        )
        return page(title, body, root, head)


def render_index(vocabularies: dict[str, Vocabulary]) -> str:
    rows = []
    for vocab in vocabularies.values():
        name = vocab.name
        shapes = shapes_link(vocab.shapes_name if vocab.has_shapes else "")
        retired = "<br><em>retired</em>" if vocab.retired else ""
        rows.append(
            f'<tr><td><a href="{name}">{esc(vocab.header(DCTERMS.title) or name)}</a><br>'
            f"<code>{esc(vocab.namespace)}</code>{retired}</td>"
            f'<td>{esc(vocab.version)}<br><a href="{name}.owl">RDF/XML</a> · <a href="{name}.ttl">Turtle</a>{shapes}</td>'
            f"<td>{version_links(vocab, '')}</td></tr>"
        )
    body = f"""<h1>SOS vocabularies</h1>
<p>Vocabularies of the DFG project SOS. Source: <a href="https://github.com/dfg-sos/ontologies">github.com/dfg-sos/ontologies</a>.</p>
<p><code>&lt;name&gt;.owl</code> is the latest version. Each release has a fixed copy at
<code>releases/&lt;name&gt;/&lt;version&gt;/&lt;name&gt;.owl</code> that never changes.</p>
<table><thead><tr><th>Vocabulary</th><th>Latest</th><th>Releases</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>"""
    return page("SOS vocabularies", body, "")


SEVERITIES = {SH.Violation: "violation", SH.Warning: "warning", SH.Info: "info"}
PLACEHOLDER = re.compile(r"\{\?(\w+)\}")  # {?value} in a message


def render_shapes(vocab: Vocabulary) -> str:
    """The latest SHACL shapes of a vocabulary: the description, then per shape its target, severity and messages."""
    graph, name, iri = load(vocab.shapes_source), vocab.shapes_name, vocab.shapes_iri
    title = str(graph.value(iri, DCTERMS.title) or name)
    version = str(graph.value(iri, OWL.versionInfo) or "")
    shapes = sorted(uris(graph.subjects(RDF.type, SH.NodeShape)), key=local)
    releases = [v for v in vocab.releases if vocab.release_shapes(v).exists()]
    release_links = ", ".join(f'<a href="releases/{vocab.name}/{v}/{name}.ttl">{v}</a>' for v in releases) or "none yet"
    fixed_copy = (
        f'<a href="releases/{vocab.name}/{esc(version)}/{name}.ttl">fixed copy</a>' if version in releases else "not released yet"
    )
    body = f"""<h1>{esc(title)}</h1>
<p class="note">Latest version {esc(version)} ({fixed_copy}), released with
<a href="{vocab.name}">{vocab.name}</a> {esc(version)}. To pin a version, use its release copy.</p>
{description_html(str(graph.value(iri, DCTERMS.description) or ""))}
<p><a href="{name}.ttl">Turtle</a> · Releases: {release_links}</p>
<h2>Shapes</h2>
{"".join(shape_section(graph, shape, vocab) for shape in shapes)}
<p><small>Generated by scripts/build.py. <a href="./">All vocabularies</a>.</small></p>"""
    return page(title, body, "", f'\n<link rel="alternate" type="text/turtle" href="{name}.ttl">')


def description_html(text: str) -> str:
    """Paragraphs, with the lines of Turtle (those starting with `<`) as code."""
    parts = []
    for is_code, group in groupby(map(esc, text.splitlines()), key=lambda line: line.startswith("&lt;")):
        lines = list(group)
        parts.append(f"<pre>{'\n'.join(lines)}</pre>" if is_code else "".join(f"<p>{line}</p>" for line in lines if line))
    return "\n".join(parts)


def shape_section(graph: Graph, shape: URIRef, vocab: Vocabulary) -> str:
    def term(node: Node) -> str:
        """A term of the vocabulary linked to its page, e.g. rd:complexityVariables; other terms as code."""
        text = esc(graph.qname(str(node)))
        if str(node).startswith(vocab.namespace):
            return f'<a href="{vocab.name}#{esc(local(node))}">{text}</a>'
        return f"<code>{text}</code>"

    targets = [f"objects of {term(o)}" for o in graph.objects(shape, SH.targetObjectsOf)]
    targets += [f"instances of {term(o)}" for o in graph.objects(shape, SH.targetClass)]
    constraints = [*graph.objects(shape, SH.property), *graph.objects(shape, SH.sparql)]
    messages = sorted(str(m) for c in constraints for m in graph.objects(c, SH.message))
    items = "".join(f"<li>{PLACEHOLDER.sub(r'<var>\1</var>', esc(m))}</li>" for m in messages)
    rows = [
        f"<dt>target</dt><dd>{', '.join(targets)}</dd>",
        f"<dt>severity</dt><dd>{SEVERITIES[graph.value(shape, SH.severity, default=SH.Violation)]}</dd>",
        *(["<dt>closed</dt><dd>other keys are not allowed</dd>"] if graph.value(shape, SH.closed) else []),
        f"<dt>messages</dt><dd><ul>{items}</ul></dd>",
    ]
    return (
        f'<section id="{esc(local(shape))}"><h3>{esc(graph.value(shape, RDFS.label) or local(shape))}</h3>'
        f"<p><code>{esc(shape)}</code></p><p>{esc(graph.value(shape, RDFS.comment) or '')}</p>"
        f"<dl>{''.join(rows)}</dl></section>"
    )


def write(target: Path, content: Path | str) -> None:
    """Copy a file or write a text to `target`."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, Path):
        shutil.copy2(content, target)
    else:
        target.write_text(content)


def turtle(vocab: Vocabulary, path: Path) -> Path | str:
    """The Turtle file at `path`, or the graph as Turtle if there is none (releases before the switch to Turtle)."""
    return path if path.exists() else vocab.graph.serialize(format="turtle")


def build_site(vocabularies: dict[str, Vocabulary], site: Path = SITE) -> None:
    """Write the site (default _site/): per vocabulary its latest version as <name>.owl (generated), <name>.ttl (the
    source; of a retired vocabulary its last release) and <name>.html, its shapes as <name>-shapes.ttl and
    <name>-shapes.html, and per release releases/<name>/<version>/ with the committed .owl, its .ttl, its shapes and
    index.html; plus index.html and style.css."""
    if site.exists():
        shutil.rmtree(site)
    site.mkdir()
    write(site / "style.css", STYLE)
    for vocab in vocabularies.values():
        name = vocab.name
        write(site / f"{name}.owl", to_rdf_xml(vocab.graph))
        write(site / f"{name}.ttl", turtle(vocab, vocab.release_turtle(vocab.version) if vocab.retired else vocab.source))
        shapes_href = vocab.shapes_name if vocab.has_shapes else ""
        write(site / f"{name}.html", Renderer(vocab, vocabularies, "", shapes_href).render(vocab))
        if vocab.has_shapes:
            write(site / f"{vocab.shapes_name}.ttl", vocab.shapes_source)
            write(site / f"{vocab.shapes_name}.html", render_shapes(vocab))
        for version in vocab.releases:
            released, target = vocab.release(version), site / "releases" / name / version
            shapes = vocab.release_shapes(version)
            write(target / f"{name}.owl", vocab.release_source(version))
            write(target / f"{name}.ttl", turtle(released, vocab.release_turtle(version)))
            if shapes.exists():
                write(target / shapes.name, shapes)
            shapes_href = shapes.name if shapes.exists() else ""
            write(target / "index.html", Renderer(released, vocabularies, "../../../", shapes_href).render(vocab))
    (site / "index.html").write_text(render_index(vocabularies))
    print(f"wrote   {site.relative_to(ROOT) if site.is_relative_to(ROOT) else site}/")
