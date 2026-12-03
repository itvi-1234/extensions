# Extension release and compatibility contract

## Purpose

An extension release is an immutable semantic vocabulary artifact. Its Runtime Conditions `apiVersion` identifies the document schema understood by validators; it does not identify the extension's semantic release.

## Identity and versioning

- A published extension identifier MUST resolve permanently to the same semantic definition.
- A semantic change MUST produce a new extension identifier. Existing identifiers are never repointed or overwritten.
- Provider extensions SHOULD encode a Semantic Versioning 2.0.0 release in the identifier and repeat it as `metadata.version` so humans and automation can distinguish document schema version from extension semantic version.
- An additive vocabulary or validation change increments the minor version, a meaning-changing removal or incompatible reclassification increments the major version, and a correction that does not change accepted vocabulary or profile meaning increments the patch version.
- During pre-adoption development, `0.x.y` releases may replace earlier experimental conventions without compatibility promises. Before public adoption, the same immutability and compatibility rules apply to every published identifier.

The AWS S3 candidate therefore uses `https://runtimeconditions.io/aws/aws-s3:0.1.0` while retaining `apiVersion: runtimeconditions.io/v1alpha1` as the Runtime Conditions document schema version.

## Dependent releases

An extension release pins the exact releases it depends on. When an extension gets a new release, every extension whose newest release still depends on an older release of it gets its next release as well, depending on the newest releases. The new release copies the previous one and changes only its identifier, its `metadata.version` and the dependency identifiers; earlier releases are never changed.

`tooling/common/downstream_releases.py` finds such dependents and writes their next releases (`0.2.0` becomes `0.3.0`, `v1alpha3` becomes `v1alpha4`), repeating until no dependent is left behind. The **Release downstream extensions** workflow reports them on pull requests and, after a merge to `main`, opens a pull request with the new releases for review.

## How releases are written

Every extension release in this catalog is written by hand, as a YAML file under `releases/<version>/`.
When a provider publishes a machine-readable API model, such as AWS's Smithy models or the Kubernetes
OpenAPI document, maintainers read it while writing the release, but nothing is generated from it.

For AWS extensions, the daily **Watch AWS models for new operations** workflow compares the operations in
the AWS model with the newest release and opens an issue when AWS adds or removes one. The upstream model
revision is a reference, not the extension version: many model changes need no new release.

## One extension to many SDK mappings

The dependency is directional: an SDK mapping names the exact extension release it targets, while the extension does not enumerate every language or SDK version that consumes it. A mapping records its owning distribution version, mapping-contract version, target extension identifier, target extension semantic digest, and authoritative service-mapping digest.

An SDK mapping can use a subset of operations defined by its target extension. This allows an immutable additive extension release to support SDKs that have not yet exposed every authoritative API operation. An SDK operation absent from the selected extension, after applying reviewed SDK compatibility aliases, is an extension-alignment review event.

Ordinary package dependency resolution selects compatible SDK packages. Each installed package supplies metadata for the behavior it owns, and recursive mapping validation verifies the selected graph. No handwritten Cartesian compatibility matrix is maintained.

## Human review surface

Humans review the extension YAML itself: added or removed operations, fields and allowed values, their
descriptions and examples, dependencies, and what changes for adapters.

## HTTPS catalog lookup

A definition uses `metadata.uri` and `metadata.version`; its identifier is
`<uri>:<version>`. The canonical URI has `/<provider>/<service>` or `/<service>`.
The versioned artifact is retrieved from
`https://<domain>/extensions/<provider>/<service>/<version>/runtimeconditions.extension.yaml`.
Providerless identities use `rc` for lookup without changing the declared URI.
A missing definition is not found; no alternate path or provider is tried.
Only HTTPS retrieval is currently supported. `file:` and `oci:` are deferred.
