# CQL keyspace extension

Use this extension for a workload that connects to Apache Cassandra or another
datastore that supports the workload's Cassandra Query Language (CQL) client.
Each Condition describes access to one existing keyspace.

The Condition's `name` identifies the logical datastore requirement. Set
`interface.keyspace` when the workload requires a specific keyspace name.
Provide the actual name with its original case and without CQL quoting syntax.
Omit this field when the platform can select the keyspace. The selected server
determines which names are valid.

The platform supplies connection settings such as contact points, local
datacenter, TLS, and credentials. For example, the Apache Cassandra Java driver
requires a local datacenter when configured with explicit contact points. This
extension declares keyspace access. Permissions, schema changes, and replication
settings are outside its scope.

## Example

An orders reader expects a keyspace named `orders`.

```yaml
name: orders-store
kind: rc.cql
interface:
  type: keyspace
  keyspace: orders
```

The [resulting profile](examples/orders-profile.yaml) declares the extension
and includes the same Condition.

```yaml
apiVersion: runtimeconditions.io/v1alpha1
kind: RuntimeConditionsProfile
metadata:
  name: orders-reader
workload:
  uri: https://example.com/orders-reader
extensions:
  - https://runtimeconditions.io/extensions/rc/cql/0.1.0/runtimeconditions.extension.yaml:0.1.0
conditions:
  - name: orders-store
    kind: rc.cql
    interface:
      type: keyspace
      keyspace: orders
```

See the [CQL keyspace documentation](https://cassandra.apache.org/doc/latest/cassandra/developing/cql/ddl.html)
and [Apache Cassandra driver configuration](https://apache.github.io/cassandra-java-driver/4.19.0/core/).
