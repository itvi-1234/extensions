# Go bindings

What this achieves: public Go modules that let a workload declare its runtime needs in source, so the
profilers can read the declarations and emit a Profile. Consumers install them with plain `go get`, no
GitHub credentials or private-module configuration. The modules require Go 1.25 or later (see each
`bindings/<package>/go/go.mod`).

Current published versions (all module paths, names and versions are declared in
[`tooling/extension-bindings/packages.yaml`](../tooling/extension-bindings/packages.yaml)):

```sh
go get runtimeconditions.io/x/rc/common@v0.4.0
go get runtimeconditions.io/x/rc/env@v0.3.0
```

The package names match the public paths, so aliases are optional:

```go
import (
	"runtimeconditions.io/x/rc/common"
	"runtimeconditions.io/x/rc/env"
)

func cache() common.Declaration {
	engine := common.KeyValueEngineRedis
	return common.Cache(
		common.KeyValue{Engine: &engine},
		env.KeyValueConfiguration{
			Env: env.KeyValueConfigurationEnv{
				{Name: "REDIS_URL", Property: env.KeyValueConfigurationEnvPropertyUrl},
			},
		},
	)
}
```

Future bindings use `runtimeconditions.io/x/<provider>/<extension>`, such as
`runtimeconditions.io/x/aws/s3` with package name `s3`.

The docs-site build invokes `tooling/common/build_extensions_site.py`, which publishes Go discovery pages
alongside the extension definitions. The Go source lives in `bindings/<package-key>/go` and is generated:
never edit it by hand. Versions are published through the **Publish Go bindings** GitHub Actions workflow;
see [the binding publication workflow](../tooling/extension-bindings/README.md#go-binding-publication).
