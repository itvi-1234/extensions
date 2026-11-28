# Local validation

What this achieves: confidence that a catalog change is well-formed before CI runs, using the same checks
CI uses.

## Quick check: catalog namespacing

From the repository root:

```sh
python3 -m venv .venv && .venv/bin/pip install -r tooling/common/requirements.txt
.venv/bin/python tooling/common/check_kind_namespacing.py
```

Expected output: `All catalog extensions are namespaced correctly.`

## Full check suite

Before opening a PR that touches `catalog/` or `tooling/`, run the full suite: CI runs the same commands in
`.github/workflows/tests.yml` and the emitter jobs, so a green local run means a green CI run. The exact
commands (Python 3.12 with the pinned tooling, Go as pinned in each `go.mod`) are listed in
[CONTRIBUTING.md](../CONTRIBUTING.md).

## Validating extensions with the profiler

To check the catalog with the profiler's own extension validator (in addition to the repo checks above),
run this from a sibling `go-rc-profiler` checkout:

```sh
cd ../go-rc-profiler
go run . validate-extensions -root ../extensions
```

## Immutability note

Published extension identifiers are immutable semantic releases: a new semantic definition receives a new
exact identifier, and Runtime Conditions document `apiVersion` changes are independent. See
[EXTENSION_RELEASES.md](../EXTENSION_RELEASES.md).
