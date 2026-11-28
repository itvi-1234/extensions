# Runtime Conditions Extensions

`extensions` is the vocabulary repository for
[Runtime Conditions](https://github.com/runtimeconditions). Every
[Runtime Conditions Profile](https://github.com/runtimeconditions/spec) names the extensions its
Conditions use, and the definitions in this repo own that vocabulary and its validation. The repo also
carries the generated language bindings (declaration packages) that profilers read, plus the tooling that
maintains both.

**Example scenario:** a workload declares that it needs a Redis cache bound to `REDIS_URL`, using the
published `env-configuration` binding. The profiler emits a Profile whose Conditions reference the
`env-configuration` extension identifier, and `rc profile validate` resolves that identifier to the definition
under `catalog/rc/env-configuration/` and checks the Profile against its kinds and interface fields. Adding
vocabulary means adding an extension release here; changing an existing one means a new identifier, never an
edit (see [EXTENSION_RELEASES.md](EXTENSION_RELEASES.md)).

- Guide and concepts: <https://runtimeconditions.io>
- Extension catalog site: <https://extensions.runtimeconditions.io/>
- Profile specification: <https://github.com/runtimeconditions/spec> defines the Profile and extension formats
- Tooling: [`rc-cli`](https://github.com/runtimeconditions/rc-cli) validates Profiles against the extensions they declare

## Quickstart

Clone the repo and run the catalog namespacing check (the same check CI runs):

```console
$ git clone https://github.com/runtimeconditions/extensions.git
$ cd extensions
$ python3 -m venv .venv && .venv/bin/pip install -r tooling/common/requirements.txt
$ .venv/bin/python tooling/common/check_kind_namespacing.py
All catalog extensions are namespaced correctly.
```

Next step: when you change an extension under `catalog/`, run the full check suite before opening a PR
(CI runs the same commands): the exact commands are in [CONTRIBUTING.md](CONTRIBUTING.md), with the
rationale in [local validation](docs/local-validation.md).

## What's here

| Path | What it is |
| --- | --- |
| [`catalog/`](catalog/) | Every extension definition, as `<namespace>/<name>/` with immutable releases under `releases/<version>/` |
| [`bindings/`](bindings/) | Generated language declaration packages (Go, Java, Python, TypeScript), written by CI, never by hand |
| [`tooling/`](tooling/) | Maintenance automation: shared checks and helpers (`common/`), binding generation and publication (`extension-bindings/`), the Smithy compiler (`smithy-runtime-conditions/`) |
| [`docs/`](docs/) | How-to guides: Go bindings, local validation |

## Extensions

Per the [spec](https://github.com/runtimeconditions/spec/blob/main/docs/sixth-draft.md#5-extensions),
first-party extensions are extensions like any other: no separate "core vocabulary" tier, and no notion of
an extension being owned by this project versus anyone else's. Every extension lives under `catalog/`,
declared and resolved the same way regardless of author. The table lists the current release of each
extension; all older releases remain in the tree, immutable:

| Extension | Current identifier | Path |
| --- | --- | --- |
| Common Integrations | `https://runtimeconditions.io/extensions/rc/common-integrations/v1alpha4/runtimeconditions.extension.yaml` | [`catalog/rc/common-integrations/`](catalog/rc/common-integrations/) |
| Env Configuration | `https://runtimeconditions.io/extensions/rc/env-configuration/v1alpha4/runtimeconditions.extension.yaml` | [`catalog/rc/env-configuration/`](catalog/rc/env-configuration/) |
| Source Control | `https://runtimeconditions.io/extensions/rc/source-control/0.2.0/runtimeconditions.extension.yaml` | [`catalog/rc/source-control/`](catalog/rc/source-control/) |
| File System | `https://runtimeconditions.io/extensions/rc/file-system/0.2.0/runtimeconditions.extension.yaml` | [`catalog/rc/file-system/`](catalog/rc/file-system/) |
| Amazon S3 | `https://runtimeconditions.io/extensions/aws/s3/0.2.0/runtimeconditions.extension.yaml` | [`catalog/aws/s3/`](catalog/aws/s3/) |
| Amazon SQS | `https://runtimeconditions.io/extensions/aws/sqs/0.2.0/runtimeconditions.extension.yaml` | [`catalog/aws/sqs/`](catalog/aws/sqs/) |
| Kubernetes API | `https://runtimeconditions.io/extensions/kubernetes/api/0.1.0/runtimeconditions.extension.yaml` | [`catalog/kubernetes/api/`](catalog/kubernetes/api/) |
| NATS | `https://runtimeconditions.io/extensions/nats/service/0.2.0/runtimeconditions.extension.yaml` | [`catalog/nats/service/`](catalog/nats/service/) |
| Kafka | `https://runtimeconditions.io/extensions/kafka/service/0.2.0/runtimeconditions.extension.yaml` | [`catalog/kafka/service/`](catalog/kafka/service/) |
| RabbitMQ | `https://runtimeconditions.io/extensions/rabbitmq/service/0.2.0/runtimeconditions.extension.yaml` | [`catalog/rabbitmq/service/`](catalog/rabbitmq/service/) |
| Google Analytics | `https://runtimeconditions.io/extensions/google/analytics/0.2.0/runtimeconditions.extension.yaml` | [`catalog/google/analytics/`](catalog/google/analytics/) |
| GPU Requirement | `https://runtimeconditions.io/extensions/rc/gpu/0.2.0/runtimeconditions.extension.yaml` | [`catalog/rc/gpu/`](catalog/rc/gpu/) |
| Observability | `https://runtimeconditions.io/extensions/rc/observability/0.2.0/runtimeconditions.extension.yaml` | [`catalog/rc/observability/`](catalog/rc/observability/) |

## Documentation

- [Extension release and compatibility contract](EXTENSION_RELEASES.md): how extension identifiers stay immutable
- [Service Operations Semantic Bridges](SERVICE_OPERATIONS_SEMANTIC_BRIDGES.md): the authoring contract for operation-oriented extensions
- [Go bindings](docs/go-bindings.md): published modules, import paths, versions
- [Local validation](docs/local-validation.md): run the checks and validate extensions locally
- [Extension binding tooling](tooling/extension-bindings/README.md): how bindings are generated and published
- Each extension has its own README under `catalog/<namespace>/<name>/`

## Ecosystem

The full list of Runtime Conditions repositories lives on the
[organization page](https://github.com/runtimeconditions) and in
[rc-cli's README](https://github.com/runtimeconditions/rc-cli#ecosystem). The repos connected to this one:

- [rc-cli](https://github.com/runtimeconditions/rc-cli): `rc profile validate` resolves the extension
  identifiers defined here when validating a Profile; `rc bindings` runs this repo's tooling pinned to an
  exact commit
- [spec](https://github.com/runtimeconditions/spec): the extension model these definitions follow
- [go-rc-profiler](https://github.com/runtimeconditions/go-rc-profiler),
  [ts-rc-profiler](https://github.com/runtimeconditions/ts-rc-profiler),
  [java-rc-profiler](https://github.com/runtimeconditions/java-rc-profiler) and
  [python-rc-profiler](https://github.com/runtimeconditions/python-rc-profiler): read the declaration
  packages published from `bindings/`
- [rc-demos](https://github.com/runtimeconditions/rc-demos): consumes the published Go, Java and Python
  bindings and validates Profiles that name these extension identifiers
- [service-operations-inventories](https://github.com/runtimeconditions/service-operations-inventories):
  fallback inventories that this repo's CI tests check out next to the repo

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[Apache-2.0](LICENSE)
