# AWS Secrets Manager extension

Use this extension for applications and platform tools that call the AWS
Secrets Manager API directly. Each Condition declares the operations its
workload needs.

| Interface | Use it for |
| --- | --- |
| `secret` | Operations on one existing secret, such as `GetSecretValue`, `RotateSecret`, or `DeleteSecret`. Use the Condition name as the logical secret reference the platform resolves. |
| `service` | `CreateSecret`, `GetRandomPassword`, `ListSecrets`, and `ValidateResourcePolicy`. These calls can run without binding the Condition to an existing secret. |
| `batch` | `BatchGetSecretValue`. The workload selects secrets at runtime using identifiers or filters. |

Use the exact AWS API operation names. The scope describes the shape of the
call. The platform still applies its authorization rules to the actual
resources. In particular, batch retrieval needs access to each selected secret,
and cross-account replication calls involve a primary secret and a replica.
Retrieval can also need KMS access for a customer-managed key. See the
[AWS service authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_secretsmanager.html).

The workload supplies AWS request parameters when it makes the call.
For example, a provisioning tool supplies the new secret's `Name` when
calling `CreateSecret`. The Condition declares that the tool needs this
operation. It does not request that the platform create the secret in advance.
Keep request data, secret values, credentials, and policy documents out of
profiles. For workloads that consume an environment variable or mounted file,
the platform can choose how to supply it.

## Read one existing secret

Declare the read and metadata operations for the logical secret reference:

```yaml
name: database-credentials
kind: aws.secrets_manager
interface:
  type: secret
  operations:
    - name: GetSecretValue
    - name: DescribeSecret
```

The [resulting profile](examples/read-secret-profile.yaml) declares the
extension and carries the same Condition:

```yaml
apiVersion: runtimeconditions.io/v1alpha1
kind: RuntimeConditionsProfile
metadata:
  name: secrets-reader
workload:
  uri: https://example.com/secrets-reader
extensions:
  - https://runtimeconditions.io/extensions/aws/secrets-manager/0.1.0/runtimeconditions.extension.yaml:0.1.0
conditions:
  - name: database-credentials
    kind: aws.secrets_manager
    interface:
      type: secret
      operations:
        - name: GetSecretValue
        - name: DescribeSecret
```

## Provision a secret through the API

A platform tool such as Terraform or OpenTofu can declare that it needs to call
`CreateSecret`. Include other operations when the tool's actual configuration
requires them.

```yaml
kind: aws.secrets_manager
interface:
  type: service
  operations:
    - name: CreateSecret
```

The [resulting profile](examples/provision-secret-profile.yaml) targets the
service and can be fulfilled without an existing secret:

```yaml
apiVersion: runtimeconditions.io/v1alpha1
kind: RuntimeConditionsProfile
metadata:
  name: secrets-provisioner
workload:
  uri: https://example.com/secrets-provisioner
extensions:
  - https://runtimeconditions.io/extensions/aws/secrets-manager/0.1.0/runtimeconditions.extension.yaml:0.1.0
conditions:
  - kind: aws.secrets_manager
    interface:
      type: service
      operations:
        - name: CreateSecret
```

## API source

The [semantic bridge](model/service-operations-semantic-bridge.yaml) pins the
[AWS Smithy model](https://github.com/aws/api-models-aws/blob/f231310cc68b985a403274fb88f0f3856fe3b52f/models/secrets-manager/service/2017-10-17/secrets-manager-2017-10-17.json).
The release covers all 26 operations in that snapshot. The bridge records the
reviewed operation count, digest, and scope decisions. The release is authored
against that inventory so each field and operation has a description.

Most operations take a required `SecretId` and use `secret`.
`ValidateResourcePolicy` belongs to `service` because its `SecretId` is
optional. `BatchGetSecretValue` can use an explicit list of IDs or filters,
which is why it has a separate interface. For cross-account replica association
and disassociation, `SecretId` identifies the primary and
`CrossAccountReplicaARN` identifies the second resource.
