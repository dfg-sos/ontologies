# SOS vocabularies

Vocabularies of the DFG project SOS, published with GitHub Pages at
**https://dfg-sos.github.io/ontologies/**.

| Vocabulary | Namespace (prefix) | Files |
|---|---|---|
| EO vocabulary | `https://dfg-sos.github.io/ontologies/eo-formats#` (`eo`) | [`eo-formats.ttl`](eo-formats.ttl) (source) · [`.owl`](https://dfg-sos.github.io/ontologies/eo-formats.owl) · [docs](https://dfg-sos.github.io/ontologies/eo-formats) |
| Resource demand | `https://dfg-sos.github.io/ontologies/resource-demand#` (`rd`) | [`resource-demand.ttl`](resource-demand.ttl) (source) · [`.owl`](https://dfg-sos.github.io/ontologies/resource-demand.owl) · [docs](https://dfg-sos.github.io/ontologies/resource-demand) |

The **EO vocabulary** covers Earth Observation and GIS files:
- **file formats**: a taxonomy of `GeoTIFF`, `COG`, `Shapefile`, `GeoJSON`, … under the abstract
  classes `Raster` and `Vector`. Format compatibility follows `rdfs:subClassOf`: a `COG` is a
  `GeoTIFF` is a `Raster`;
- **file metadata** (since 2.0.0): `crs` and `geometryType`, fields for CWL File ports that state
  the coordinate reference system and the geometry type a file must have beyond its format. They
  replace `sos:expectedCRS` and `sos:expectedGeometryType` of the retired CWL file metadata vocabulary
  (see [Retired vocabularies](#retired-vocabularies));
- **measures** (since 1.1.0): quantities probed from raster and vector files (`PixelCount`,
  `BandCount`, `ValidPixelCount`, `FeatureCount`, `VertexCount`), each tied with `rd:appliesToFormat`
  to the formats it can be taken from and marked with `rd:readsContent` if the probe reads the whole file.
  They are `rd:Measure`s, for use as complexity variables. Since 1.3.0, `rd:defaultProbe` links each
  measure to the CWL tool that takes it, a released version from
  [dfg-sos.github.io/parametric-dependency-probes](https://dfg-sos.github.io/parametric-dependency-probes/);
  the probes are not part of the vocabulary. Since 1.4.0, `rd:defaultAggregation` states how a
  measure's values over an array of files are combined.

The vocabulary keeps its published file `eo-formats.owl` and namespace `eo-formats#` from 1.0.0,
so existing references keep working.

The **resource demand** vocabulary states how the resource demand of a CWL tool grows with its
inputs (parametric dependencies). Input parameters declare `complexityVariables` (a symbol and a
`Measure`: `Value`, `ArrayLength`, `FileSize`, `DerivedMeasure` computed by a `probe` tool, or a
domain measure such as `eo:PixelCount`, taken by its `defaultProbe`); `ResourceRequirement` states `ramDemand` and `timeDemand`
as a sum of terms, each a mapping from variables to a `ComplexityClass` (`Constant`, `Logarithmic`,
`Linear`, `Linearithmic`, `Quadratic`, `Cubic`, `Polynomial`, `Exponential`) whose entries are multiplied. Only the shape is
annotated; coefficients come from measurements. `Exponential` is 2^x unless a factor states another
`base` (since 1.4.0): the base is part of the class, since 4^x and 2^x differ by more than a constant.
`Polynomial` is x^k with the `exponent` k the factor states (since 1.6.0), for classes between the named
ones such as n^1.5.

For an input that is an array of Files (`File[]`), a measure is taken from each File and the values
are combined by an `Aggregation` (since 1.5.0): `Sum`, `Max`, `Mean` or `Median`, 0 for an empty
array. A measure can state a `defaultAggregation`; a complexity variable can override it with the key
`aggregation`, and must state one if the measure has no default. `aggregation` is not allowed on inputs that are not arrays of Files, nor with `Value`, `ArrayLength` or
a `DerivedMeasure`, whose probe gets the whole array.

The rules for using these fields are also given as SHACL shapes (since 1.7.0), see
[Validating annotations](#validating-annotations).

## Use in CWL
```yaml
cwlVersion: v1.2
$namespaces:
  eo: "https://dfg-sos.github.io/ontologies/eo-formats#"
$schemas:
  - https://dfg-sos.github.io/ontologies/eo-formats.owl
class: CommandLineTool
inputs:
  roads: {type: File, format: eo:Vector}          # accepts Shapefile, GeoJSON, ...
outputs:
  raster: {type: File, format: eo:GeoTIFF, eo:crs: "EPSG:4326", outputBinding: {glob: out.tif}}
  lines: {type: File, format: eo:GeoPackage, eo:crs: "EPSG:4326", eo:geometryType: LineString, outputBinding: {glob: roads.gpkg}}
```

Resource demand (with `rd: "https://dfg-sos.github.io/ontologies/resource-demand#"` added to
`$namespaces`), here O(n + d log d) time for a raster with n pixels, d of them valid:
```yaml
hints:
  ResourceRequirement:
    rd:timeDemand:
      - n: rd:Linear
      - d: rd:Linearithmic
inputs:
  mask:
    type: File
    format: eo:GeoTIFF
    rd:complexityVariables:
      - {symbol: n, measure: eo:PixelCount}
      - {symbol: d, measure: eo:ValidPixelCount}
```
A factor with another base is a mapping, here O(f + 4^d) for splitting f features into 4^d tiles:
```yaml
    rd:timeDemand:
      - f: rd:Linear
      - d: {complexity: rd:Exponential, base: 4}
```
and one with an exponent, here O(n^1.5):
```yaml
    rd:timeDemand:
      - n: {complexity: rd:Polynomial, exponent: 1.5}
```
Measures over an array of Files:
```yaml
inputs:
  tiles:
    type: File[]
    format: eo:GeoPackage
    rd:complexityVariables:
      - {symbol: f, measure: eo:FeatureCount}                     # the measure's defaultAggregation
  rasters:
    type: File[]
    format: eo:GeoTIFF
    rd:complexityVariables:
      - {symbol: b, measure: eo:BandCount, aggregation: rd:Max}   # stated per variable
```
Keys inside these fields, including the symbols of variables, must not be `id`, `name`, `type` or
`format`: CWL's loader rewrites them.

`eo-formats.owl` is required in `$schemas`: CWL uses it for `format` checks, e.g. to accept a
`Shapefile` where a `Vector` is expected. CWL does not follow `owl:imports`, and it does not need
the other vocabularies: fields like `eo:crs` or `rd:timeDemand` are valid CWL as soon as
their prefix is declared in `$namespaces`; CWL ignores them and does not check them against a
schema. `$schemas` must point at the `.owl` files. The namespace IRI itself opens the HTML documentation.

## Validating annotations
[`resource-demand-shapes.ttl`](resource-demand-shapes.ttl)
([docs](https://dfg-sos.github.io/ontologies/resource-demand-shapes)) holds SHACL shapes for the
resource-demand annotations of a tool, released with the vocabulary. They validate an RDF form of the
tool, defined in the file's description, merged with the resource-demand vocabulary and the domain
vocabularies of the document. Some constraints are SPARQL-based (pySHACL: `advanced=True`).

## Versions
Each vocabulary is served in two ways:
- `https://dfg-sos.github.io/ontologies/<name>.owl` is the **latest version**. Within a major version
  it only grows: terms are not removed (only marked `owl:deprecated true`) and not moved in the class
  hierarchy, so documents that use it keep working. A new major version may remove or move terms;
  documents that must not break pin a release;
- `https://dfg-sos.github.io/ontologies/releases/<name>/<version>/<name>.owl` is a **fixed copy** of
  a release that never changes, e.g.
  `https://dfg-sos.github.io/ontologies/releases/eo-formats/1.0.0/eo-formats.owl`. Use it to pin a
  version. `releases/<name>/<version>/` opens the documentation of that version, and the index page
  lists all releases.

Each file states its own fixed copy in `owl:versionIRI`, and the one it replaces, if any, in
`owl:priorVersion`.
`owl:imports` points at the fixed copy of the imported vocabulary, e.g.
`…/releases/resource-demand/1.0.0/resource-demand.owl`: the vocabulary IRI serves HTML, so OWL tools
such as Protégé could not load it, and the fixed copy pins what a release depends on. To use a newer
release of an imported vocabulary, update the import and release the importing vocabulary too.
Term IRIs do not contain a version: `eo:GeoTIFF` is the same term in every release.

## Retired vocabularies
A retired vocabulary is no longer edited and has no `<name>.ttl`. Its releases stay published, and
`<name>.owl` keeps serving its last release, so documents and releases that refer to it keep working.
Retired vocabularies are listed in `RETIRED` in `scripts/vocab/model.py`, with the note their pages show.

| Vocabulary | Namespace (prefix) | Last release | Replaced by |
|---|---|---|---|
| CWL file metadata | `https://dfg-sos.github.io/ontologies/cwl#` (`sos`) | [1.0.0](https://dfg-sos.github.io/ontologies/releases/cwl/1.0.0/) | eo-formats 2.0.0: `eo:crs` replaces `sos:expectedCRS`, `eo:geometryType` replaces `sos:expectedGeometryType` |

eo-formats 1.1.0 to 1.4.0 import `cwl` 1.0.0. Since 2.0.0, the EO vocabulary declares the file
metadata fields itself and imports no retired vocabulary.

## Layout
```
<name>.ttl                           latest version (Turtle), edit this
<name>-shapes.ttl                    its SHACL shapes, if any, edit this
releases/<name>/<version>/           released copies (.owl, .ttl, -shapes.ttl), immutable
scripts/build.py                     command line: check, build, release
scripts/vocab/                       model.py, checks.py, site.py (+ style.css), rdf_xml.py
tests/test_shapes.py                 the shapes against valid and invalid annotations
.github/workflows/ci.yml             checks and tests on push/PR, Pages deploy from main
```
The vocabularies are written in Turtle. CI generates the latest `<name>.owl` (RDF/XML) and the HTML
docs from them and deploys them with the Turtle files and the release copies to GitHub Pages. The
RDF/XML is written by `scripts/vocab/rdf_xml.py`, which sorts everything, so the same graph always
gives the same file. Turtle comments are kept in the `.ttl` but not in the `.owl`.

Protégé opens and saves Turtle: save as "Turtle Syntax" to `<name>.ttl`. Protégé reorders the
file and drops the comments; `uv run scripts/build.py check` still checks it.

## Editing and releasing
```sh
uv run scripts/build.py check                # consistency checks
uv run scripts/build.py build                # checks, then build the site into _site/ (not committed)
uv run pytest                                # the shapes against valid and invalid annotations
```
The checks reject:
- terms outside the namespace;
- terms without `rdfs:label`;
- `rdfs:subClassOf` targets that are not defined here or in a vocabulary listed with `owl:imports`;
- references to terms of another SOS vocabulary that is not imported, or that do not exist there;
- an `owl:imports` of an SOS vocabulary that does not point at a release copy
  (`…/releases/<name>/<version>/<name>.owl`), or names a version that is neither released nor the
  current one being released (an import of an older release is only a warning);
- undeclared properties in the namespace;
- a header missing `owl:versionInfo`, `owl:versionIRI`, `dcterms:title` or `dcterms:license`, or an
  `owl:versionIRI` that does not match `owl:versionInfo`;
- a term of an earlier release of the same major version that was removed, or that lost an
  `rdfs:subClassOf` parent;
- a `<name>.ttl` that differs from the release copy of the same version (compared as graphs);
- shapes with another version than their vocabulary, changed after their release, referring to
  undeclared terms, or with SPARQL that does not parse;
- a `<name>.ttl` of a retired vocabulary;
- on pushes to `main` (`--require-releases`): a version without its release copy.

CI runs `build` and the tests on every push and pull request, rejects changes to existing files in `releases/`,
and deploys `_site/` to GitHub Pages on pushes to `main`.

To release a new version, for example `eo-formats` 1.2.0:
1. In `eo-formats.ttl`, set `owl:versionInfo` to `1.2.0`, `owl:versionIRI` to
   `https://dfg-sos.github.io/ontologies/releases/eo-formats/1.2.0/eo-formats.owl` and
   `owl:priorVersion` to the previous release copy.
2. Run `uv run scripts/build.py release eo-formats 1.2.0`. It writes
   `releases/eo-formats/1.2.0/eo-formats.owl` (RDF/XML) and a copy of `eo-formats.ttl` next to it,
   and of `<name>-shapes.ttl`, if any, which has the same version.
3. Commit and push to `main`. CI deploys the release copy with the site, at
   `https://dfg-sos.github.io/ontologies/releases/eo-formats/1.2.0/eo-formats.owl`.

## License
[CC BY 4.0](LICENSE).
