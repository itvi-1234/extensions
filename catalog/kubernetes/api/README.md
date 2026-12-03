# Kubernetes API extension

Use this extension when your workload talks to the Kubernetes API: it reads a
ConfigMap, watches Pods, creates Jobs, runs a command in a Pod, and so on. The
platform turns the declared operations into the Kubernetes permissions (RBAC)
that the workload needs.

## Usage

Declare the need in code, here with the Go package
`runtimeconditions.io/x/kubernetes/api`:

```go
p := func(value string) *string { return &value }
get := api.VerbGet
namespaced := api.ScopeNamespaced

var _ = api.KubernetesApi(api.Api{
	Operations: api.Operations{
		{Verb: &get, ApiGroup: p(""), ApiVersion: p("v1"), Resource: p("configmaps"), Scope: &namespaced},
	},
})
```

`rc profile generate` turns it into this Condition in the profile:

```yaml
kind: kubernetes.api
interface:
  type: api
  operations:
    - verb: get
      apiGroup: ""
      apiVersion: v1
      resource: configmaps
      scope: namespaced
```

This says that the workload reads ConfigMaps in its own namespace.

## Operations

Each operation has one of three forms:

| Form | Fields | Example |
| --- | --- | --- |
| Resource | verb, apiGroup, apiVersion, resource, scope, and optional subresource | list Deployments in every namespace |
| Connect | verb connect, method, apiGroup, apiVersion, resource, scope, and optional subresource | exec into a Pod |
| Non-resource | path and method | GET /healthz |

- **verb:** get, list, watch, create, update, patch, delete or deletecollection
  (or connect). List and watch are different permissions, so list both if the
  workload does both.
- **apiGroup:** an empty string for core resources such as pods and
  configmaps, or a group such as apps or batch.
- **resource:** the plural, lower-case name from the API URL, such as pods.
- **scope:** namespaced (one namespace), all_namespaces (every namespace at
  once) or cluster (a resource of the whole cluster, such as nodes).

The extension keeps no fixed list of resources. Custom resources (CRDs) use
the same fields, and new Kubernetes versions need no new release of this
extension.

## Releases

Releases live in [`releases/`](releases/) and are written by hand. Each
release is immutable: a change means a new version. 0.2.0 has the same
schema as 0.1.0, and adds plain-English descriptions and examples for every
field and value.

An example profile is in [`examples/`](examples/).

## What this extension does not say

It does not name the cluster, the namespace, a service account, credentials or
a kubeconfig. The platform decides those.
