# NATS service extension

Use this extension when your workload uses NATS, a messaging system, or its
JetStream storage. With NATS, one part of a system publishes messages on a
subject, such as `orders.created`, and other parts subscribe to it. JetStream
adds streams that keep messages, consumers that read them, and key/value
buckets and object stores that keep data. The platform turns the declared
operations into NATS permissions, and finds or creates streams and buckets.

## Usage

Declare the need in code, here with the Go package
`runtimeconditions.io/x/nats/service`:

```go
subject := "orders.created"

var _ = service.NatsService(service.Service{
	Operations: service.Operations{
		{Resource: service.ResourceConnection, Action: service.ActionConnect},
		{Resource: service.ResourceSubject, Action: service.ActionPublish, Subject: &subject},
	},
})
```

`rc profile generate` turns it into this Condition in the profile:

```yaml
kind: nats.service
interface:
  type: service
  operations:
    - resource: connection
      action: connect
    - resource: subject
      action: publish
      subject: orders.created
```

This says that the workload connects to NATS and publishes on
`orders.created`.

## Operations

Each operation names a resource and an action. Only these pairs are allowed:

| Resource | Actions | Also needs |
| --- | --- | --- |
| connection | connect | |
| subject | publish, subscribe, request | subject |
| stream | create, update, delete, inspect | name (and subjects for create and update) |
| stream | publish | subject |
| consumer | create, update, delete, inspect, consume | stream, and optionally the consumer name |
| key_value | create, delete, inspect, read, write, watch | bucket |
| object_store | create, delete, inspect, read, write, watch | bucket |

Request is separate from publish because it also needs a reply inbox.

## Configuration

The optional `configuration` field says which environment variables give the
workload its NATS settings, such as `NATS_URL`, a user name or a token. Use
`alternatives` when the workload accepts different sets, for example either
`NATS_URL`, or `NATS_HOST` and `NATS_PORT`.

## Releases

Releases live in [`releases/`](releases/) and are written by hand. Each
release is immutable: a change means a new version. 0.3.0 has the same
schema as 0.2.0, and adds plain-English descriptions and examples for every
operation, field and value.

## What this extension does not say

It does not name servers, accounts, clusters, credentials, retention, sizes or
timeouts. The platform decides those.
