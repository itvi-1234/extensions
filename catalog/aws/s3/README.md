# AWS S3 extension

An AWS-specific Runtime Conditions extension for Amazon S3. It describes a
workload that needs an S3 bucket and the S3 API operations it calls. A
downstream adapter may fulfill it with a compatible implementation, but the
vocabulary describes Amazon S3, not a generic object store.

## Usage

Declare the need in code, here with the Go package
`runtimeconditions.io/x/aws/s3`:

```go
var _ = s3.AwsS3(s3.Bucket{
	Operations: s3.BucketOperations{
		{Name: s3.BucketOperationsNamePutObject},
		{Name: s3.BucketOperationsNameGetObject},
	},
})
```

`rc profile generate` turns it into this Condition in the profile:

```yaml
kind: aws.s3
interface:
  type: bucket
  operations:
    - name: PutObject
    - name: GetObject
```

This says that the workload requires an S3 bucket and calls the S3 `PutObject`
and `GetObject` operations on it. It does not name the bucket, select an AWS account or Region,
prescribe credentials, or declare environment-variable names.

Service-level operations use `interface.type: service`. `WriteGetObjectResponse`
uses `interface.type: object_lambda`, because its request route and token
context are not an ordinary bucket identity.

Operation entries name S3 API operations, not IAM actions. An adapter may
translate operations into permissions, provisioning and platform-specific
bindings.

## Releases

Releases live in [`releases/`](releases/) and are written by hand, like the
other extensions in this catalog. Each release is immutable: a change means a
new version.

## Keeping up with AWS

[`aws-model.yaml`](aws-model.yaml) names the AWS Smithy model this extension
follows, in AWS's public
[`api-models-aws`](https://github.com/aws/api-models-aws) repository.
[`Watch AWS models for new operations`](../../../.github/workflows/aws-model-watch.yml)
runs every day. It compares the operations in that model with the
`interface.operations[].name` values in the newest release, using
[`tooling/common/watch_aws_operations.py`](../../../tooling/common/watch_aws_operations.py).

When AWS adds or removes an operation, it opens one issue that lists them. If
the difference changes, it updates that issue, and once a new release lists
every operation, it closes it. To act on the issue, write a new release by
hand with the new operations and a short description of each.

Only operations are compared. AWS changes documentation, enums and request
fields far more often, and none of that changes what a workload can declare
with this extension.

## Authentication and configuration

Creating or calling an AWS SDK client does not show a workload-facing
environment-variable convention, credential source, Region, account or
endpoint. Those stay out of this extension until application source or a
separate extension shows a portable requirement.

## Remaining boundary

Some S3 requests refer to KMS keys, IAM roles, SNS topics, SQS queues, Lambda
functions or S3 Tables. Those are possible cross-service conditions, but the S3
extension cannot own their vocabulary. They need their own extensions first.
