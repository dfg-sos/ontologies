"""The SHACL shapes of resource-demand (resource-demand-shapes.ttl): which annotations they accept.

Each case is a tool annotation in CWL notation (as Python data) and the messages the shapes report for
it: none if it is accepted. `tool()` writes the annotation in the RDF form the shapes validate.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import pytest
from pyshacl import validate
from rdflib import RDF, RDFS, Graph, Literal, Namespace, URIRef
from rdflib.namespace import SH
from rdflib.term import Node

ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = "file:///tool.cwl"
TOOL = Namespace(DOCUMENT + "#")
CWL = Namespace("https://w3id.org/cwl/cwl#")
PREFIXES = {
    "rd": Namespace("https://dfg-sos.github.io/ontologies/resource-demand#"),
    "eo": Namespace("https://dfg-sos.github.io/ontologies/eo-formats#"),
    "ex": Namespace("https://example.org/measures#"),  # ex:Area, a derived measure for the tests
}
RD = PREFIXES["rd"]


# --- The annotation in RDF form ---


def tool(inputs: dict[str, dict], ram: list | None = None, time: list | None = None) -> Graph:
    """A CommandLineTool with `inputs` ({name: {type, format, rd:complexityVariables}}) and the demands
    rd:ramDemand `ram` and rd:timeDemand `time` in its hints, in the RDF form of resource-demand-shapes.ttl."""
    graph, tool_node = Graph(), TOOL.tool
    graph.add((tool_node, RDF.type, CWL.CommandLineTool))
    for name, parameter in inputs.items():
        add_input(graph, tool_node, name, parameter)
    requirement = TOOL.requirement
    for demand, terms in (("ramDemand", ram), ("timeDemand", time)):
        if terms is None:
            continue
        graph.add((tool_node, CWL.hints, requirement))
        graph.add((requirement, RDF.type, CWL.ResourceRequirement))
        for index, term in enumerate(terms):
            term_node = TOOL[f"{demand}/{index}"]
            graph.add((requirement, RD[demand], term_node))
            for symbol, factor in term.items():  # {n: rd:Linear} or {n: {complexity: ..., base: ...}}
                factor_node = TOOL[f"{demand}/{index}/{symbol}"]
                graph.add((term_node, RD.factors, factor_node))
                graph.add((factor_node, RD.variable, Literal(symbol)))
                for key, value in (factor if isinstance(factor, dict) else {"complexity": factor}).items():
                    graph.add((factor_node, RD[key], node(value)))
    return graph


def add_input(graph: Graph, tool_node: URIRef, name: str, parameter: dict) -> None:
    input_node = TOOL[name]
    graph.add((tool_node, CWL.inputs, input_node))
    cwl_type = parameter["type"].removesuffix("?")  # File? is File
    if cwl_type.endswith("[]"):
        graph.add((input_node, CWL.type, Literal("array")))
        graph.add((input_node, CWL["items"], Literal(cwl_type.removesuffix("[]"))))
    else:
        graph.add((input_node, CWL.type, Literal(cwl_type)))
    if "format" in parameter:
        graph.add((input_node, CWL["format"], node(parameter["format"])))
    for index, variable in enumerate(parameter.get("rd:complexityVariables", [])):
        variable_node = TOOL[f"{name}/complexityVariables/{index}"]
        graph.add((input_node, RD.complexityVariables, variable_node))
        for key, value in variable.items():
            graph.add((variable_node, RD[key], URIRef(urljoin(DOCUMENT, value)) if key == "probe" else node(value)))


def node(value: Any) -> Node:
    """`rd:Linear` as an IRI; anything else, such as a symbol, a number or an expression, as a literal."""
    prefix, _, name = str(value).partition(":")
    if isinstance(value, str) and prefix in PREFIXES:
        return PREFIXES[prefix][name]
    return Literal(value)


# --- Shorthands for the cases ---

PIXELS = {"symbol": "n", "measure": "eo:PixelCount"}
RASTER = {"type": "File", "format": "eo:GeoTIFF", "rd:complexityVariables": [PIXELS]}


def variable_on(cwl_type: str, variable: dict, format: str | None = "eo:GeoTIFF") -> Graph:
    """A tool with one input `x` of `cwl_type` that declares `variable`, and a time demand linear in it."""
    parameter = {"type": cwl_type, "rd:complexityVariables": [variable]} | ({"format": format} if format else {})
    return tool({"x": parameter}, time=[{variable.get("symbol", "n"): "rd:Linear"}])


def factor(value: str | dict) -> Graph:
    """A tool with a GeoTIFF input that declares n (its pixel count), and the time demand [{n: value}]."""
    return tool({"x": RASTER}, time=[{"n": value}])


# --- Cases: (annotation, the messages of the shapes) ---

CASES = {
    # complexity variables
    "pixel count of a GeoTIFF": (variable_on("File", PIXELS), []),
    "symbol not a name": (
        variable_on("File", {"symbol": "1n", "measure": "eo:PixelCount"}),
        ["violation: a complexity variable needs one symbol, a name matching [A-Za-z_][A-Za-z0-9_]*"],
    ),
    "no symbol": (
        variable_on("File", {"measure": "eo:PixelCount"}),
        [
            "violation: a complexity variable needs one symbol, a name matching [A-Za-z_][A-Za-z0-9_]*",
            "violation: variable n is not declared: add it to rd:complexityVariables of an input of this tool",
        ],
    ),
    "no measure": (
        variable_on("File", {"symbol": "n"}),
        ["violation: a complexity variable needs one measure, the IRI of a rd:Measure, e.g. rd:FileSize"],
    ),
    "unexpected key": (
        variable_on("File", PIXELS | {"colour": "red"}),
        ['violation: Node <file:///tool.cwl#x/complexityVariables/0> is closed. It cannot have value: Literal("red")'],
    ),
    "not a measure": (
        variable_on("File", {"symbol": "n", "measure": "eo:GeoTIFF"}),
        [
            "violation: measure eo:GeoTIFF is not a rd:Measure "
            "(e.g. rd:Value, rd:ArrayLength, rd:FileSize, or a measure of a vocabulary in $schemas)"
        ],
    ),
    "same symbol on two inputs": (
        tool({"x": RASTER, "y": RASTER}, time=[{"n": "rd:Linear"}]),
        ["violation: symbol n is declared more than once in this tool"] * 2,
    ),
    # probes
    "derived measure with a probe": (variable_on("File", {"symbol": "n", "measure": "ex:Area", "probe": "area.cwl"}), []),
    "derived measure without a probe": (
        variable_on("File", {"symbol": "n", "measure": "ex:Area"}),
        ["violation: derived measure ex:Area needs a probe: the CWL tool that computes it"],
    ),
    "probe for a measure that is not derived": (
        variable_on("File", PIXELS | {"probe": "pixels.cwl"}),
        ["violation: a probe is only allowed for a rd:DerivedMeasure, not for eo:PixelCount"],
    ),
    # type of the input
    "value of an int": (variable_on("int", {"symbol": "n", "measure": "rd:Value"}, format=None), []),
    "value of a string": (
        variable_on("string", {"symbol": "n", "measure": "rd:Value"}, format=None),
        ["violation: measure rd:Value needs a numeric input (int, long, float, double), not string"],
    ),
    "array length of an array": (variable_on("File[]", {"symbol": "n", "measure": "rd:ArrayLength"}), []),
    "array length of an int": (
        variable_on("int", {"symbol": "n", "measure": "rd:ArrayLength"}, format=None),
        ["violation: measure rd:ArrayLength needs an array input, not int"],
    ),
    "file size of a File without format": (variable_on("File", {"symbol": "n", "measure": "rd:FileSize"}, format=None), []),
    "file size of an int": (
        variable_on("int", {"symbol": "n", "measure": "rd:FileSize"}, format=None),
        ["violation: measure rd:FileSize needs a File input or an array of Files, not int"],
    ),
    "optional File": (variable_on("File?", PIXELS), []),
    # format of the input
    "pixel count of a COG, a GeoTIFF": (variable_on("File", PIXELS, format="eo:COG"), []),
    "pixel count without format": (
        variable_on("File", PIXELS, format=None),
        ["violation: measure eo:PixelCount depends on the file format: declare a format on the input"],
    ),
    "pixel count of a GeoJSON": (
        variable_on("File", PIXELS, format="eo:GeoJSON"),
        ["violation: measure eo:PixelCount cannot be taken from format eo:GeoJSON"],
    ),
    "format expression": (
        variable_on("File", PIXELS, format="$(inputs.format)"),
        ["warning: the format of the input is an expression; cannot check that measure eo:PixelCount applies to it"],
    ),
    # aggregation
    "pixel count of File[], its default aggregation": (variable_on("File[]", PIXELS), []),
    "pixel count of File[], another aggregation": (variable_on("File[]", PIXELS | {"aggregation": "rd:Max"}), []),
    "band count of File[] with an aggregation": (
        variable_on("File[]", {"symbol": "n", "measure": "eo:BandCount", "aggregation": "rd:Max"}),
        [],
    ),
    "band count of File[] without an aggregation": (
        variable_on("File[]", {"symbol": "n", "measure": "eo:BandCount"}),
        ["violation: measure eo:BandCount has no default aggregation: on an array of Files, state one, e.g. aggregation: rd:Max"],
    ),
    "aggregation that is not one": (
        variable_on("File[]", PIXELS | {"aggregation": "rd:Linear"}),
        ["violation: aggregation rd:Linear is not a rd:Aggregation, e.g. rd:Sum or rd:Max"],
    ),
    "aggregation on a File": (
        variable_on("File", PIXELS | {"aggregation": "rd:Sum"}),
        ["violation: aggregation is only allowed on an input that is an array of Files (File[])"],
    ),
    "aggregation of the array length": (
        variable_on("File[]", {"symbol": "n", "measure": "rd:ArrayLength", "aggregation": "rd:Sum"}),
        ["violation: measure rd:ArrayLength is not taken per File: no aggregation"],
    ),
    # factors
    "complexity that is not one": (
        factor("rd:Max"),
        ["violation: complexity rd:Max is not a rd:ComplexityClass, e.g. rd:Linear"],
    ),
    "factor without complexity": (
        factor({"base": 4}),
        ["violation: a factor needs one complexity, the IRI of a rd:ComplexityClass, e.g. rd:Linear"],
    ),
    "unexpected key in a factor": (
        factor({"complexity": "rd:Linear", "colour": "red"}),
        ['violation: Node <file:///tool.cwl#timeDemand/0/n> is closed. It cannot have value: Literal("red")'],
    ),
    "exponential": (factor("rd:Exponential"), []),
    "exponential with base 4": (factor({"complexity": "rd:Exponential", "base": 4}), []),
    "exponential with base 1": (
        factor({"complexity": "rd:Exponential", "base": 1}),
        ["violation: base 1 must be a number greater than 1, e.g. {d: {complexity: rd:Exponential, base: 4}}"],
    ),
    "exponential with base four": (
        factor({"complexity": "rd:Exponential", "base": "four"}),
        ["violation: base four must be a number greater than 1, e.g. {d: {complexity: rd:Exponential, base: 4}}"],
    ),
    "base on linear": (
        factor({"complexity": "rd:Linear", "base": 3}),
        ["violation: base is only allowed with rd:Exponential, not with rd:Linear"],
    ),
    "polynomial with exponent 1.5": (factor({"complexity": "rd:Polynomial", "exponent": 1.5}), []),
    "polynomial with exponent 0, the same as constant": (factor({"complexity": "rd:Polynomial", "exponent": 0}), []),
    "polynomial with exponent 2, the same as quadratic": (factor({"complexity": "rd:Polynomial", "exponent": 2}), []),
    "polynomial with exponent -1": (
        factor({"complexity": "rd:Polynomial", "exponent": -1}),
        ["violation: exponent -1 must be a number of at least 0, e.g. {n: {complexity: rd:Polynomial, exponent: 1.5}}"],
    ),
    "polynomial without exponent": (
        factor("rd:Polynomial"),
        ["violation: rd:Polynomial needs an exponent, e.g. {n: {complexity: rd:Polynomial, exponent: 1.5}}"],
    ),
    "exponent on linear": (
        factor({"complexity": "rd:Linear", "exponent": 2}),
        ["violation: exponent is only allowed with rd:Polynomial, not with rd:Linear"],
    ),
    # demands of the tool
    "constant term": (tool({"x": RASTER}, ram=[{}], time=[{"n": "rd:Linear"}]), []),
    "undeclared variable": (
        tool({"x": RASTER}, time=[{"n": "rd:Linear", "m": "rd:Linear"}]),
        ["violation: variable m is not declared: add it to rd:complexityVariables of an input of this tool"],
    ),
    "unused variable": (
        tool({"x": RASTER}, time=[{}]),
        ["warning: variable n is declared but not used by any demand"],
    ),
}


# --- The test ---


@cache
def vocabularies() -> Graph:
    """The current resource-demand and eo-formats vocabularies, and ex:Area, a derived measure."""
    graph = Graph()
    for name in ("resource-demand", "eo-formats"):
        graph.parse(ROOT / f"{name}.ttl")
    graph.add((PREFIXES["ex"].Area, RDFS.subClassOf, RD.DerivedMeasure))
    return graph


@cache
def shapes() -> Graph:
    return Graph().parse(ROOT / "resource-demand-shapes.ttl")


def messages(annotation: Graph) -> list[str]:
    """The messages of the shapes for an annotation, sorted, each with its severity, e.g. `violation: ...`."""
    _conforms, report, _text = validate(
        annotation + vocabularies(), shacl_graph=shapes(), inference="none", advanced=True, allow_warnings=True
    )
    found = []
    for result in report.subjects(RDF.type, SH.ValidationResult):
        message = str(report.value(result, SH.resultMessage))
        for prefix, namespace in PREFIXES.items():
            message = message.replace(str(namespace), f"{prefix}:")
        found.append(f"{report.value(result, SH.resultSeverity).fragment.lower()}: {message}")
    return sorted(found)


@pytest.mark.parametrize("annotation, expected", CASES.values(), ids=CASES.keys())
def test_shapes(annotation: Graph, expected: list[str]) -> None:
    assert messages(annotation) == expected
