import hashlib
from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator
from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[2]
RELEASE = ROOT / "releases/0.1.0/runtimeconditions.extension.yaml"
MODEL_SCHEMAS = REPO / "tooling/extension-bindings/model"
KIND = "aws.secrets_manager"
SCOPES = ("secret", "service", "batch")


def read_yaml(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def release():
    return read_yaml(RELEASE)


@pytest.fixture(scope="module")
def validators(release):
    result = {}
    for entry in release["spec"]["schemas"]:
        schema = entry["schema"]
        Draft202012Validator.check_schema(schema)
        result[entry["appliesToInterfaceType"]] = Draft202012Validator(schema)
    assert set(result) == set(SCOPES)
    return result


def condition(scope, *operations):
    result = {
        "kind": KIND,
        "interface": {
            "type": scope,
            "operations": [{"name": operation} for operation in operations],
        },
    }
    if scope == "secret":
        result["name"] = "database-credentials"
    return result


@pytest.mark.parametrize(
    ("scope", "operations"),
    [
        ("secret", ["GetSecretValue", "DescribeSecret", "RotateSecret"]),
        ("service", ["CreateSecret", "ListSecrets", "ValidateResourcePolicy"]),
        ("batch", ["BatchGetSecretValue"]),
    ],
)
def test_accepts_operations_without_requiring_aws_request_data(
    validators, scope, operations
):
    validators[scope].validate(condition(scope, *operations))


@pytest.mark.parametrize("scope", SCOPES)
def test_requires_a_nonempty_unique_operation_list(validators, scope):
    operation = {
        "secret": "GetSecretValue",
        "service": "CreateSecret",
        "batch": "BatchGetSecretValue",
    }[scope]
    assert not validators[scope].is_valid(condition(scope))
    assert not validators[scope].is_valid(condition(scope, operation, operation))
    value = condition(scope, operation)
    del value["interface"]["operations"]
    assert not validators[scope].is_valid(value)


@pytest.mark.parametrize(
    ("scope", "operation", "extra"),
    [
        ("secret", "PutSecretValue", {"SecretString": "example"}),
        (
            "service",
            "CreateSecret",
            {"Name": "example", "SecretBinary": "ZXhhbXBsZQ=="},
        ),
        ("service", "ValidateResourcePolicy", {"ResourcePolicy": "{}"}),
        ("batch", "BatchGetSecretValue", {"SecretIdList": ["example"]}),
        (
            "batch",
            "BatchGetSecretValue",
            {"Filters": [{"Key": "name", "Values": ["example"]}]},
        ),
    ],
)
def test_rejects_aws_request_data_at_interface_and_operation_levels(
    validators, scope, operation, extra
):
    value = condition(scope, operation)
    value["interface"].update(extra)
    assert not validators[scope].is_valid(value)
    value = condition(scope, operation)
    value["interface"]["operations"][0].update(extra)
    assert not validators[scope].is_valid(value)


@pytest.mark.parametrize("name", [None, "", "  ", 52])
def test_secret_scope_requires_a_logical_resource_name(validators, name):
    value = condition("secret", "DescribeSecret")
    if name is None:
        del value["name"]
    else:
        value["name"] = name
    assert not validators["secret"].is_valid(value)


def test_accepts_core_condition_fields(validators):
    validators["secret"].validate(
        {**condition("secret", "GetSecretValue"), "optional": True}
    )


def test_every_operation_matches_the_recorded_smithy_fingerprint_and_scope(
    release, validators
):
    bridge = read_yaml(ROOT / "model/service-operations-semantic-bridge.yaml")
    source = bridge["operationSource"]
    assert bridge["extension"]["id"] == release["metadata"]["id"]
    assert (
        bridge["extension"]["conditionKind"]
        == release["spec"]["kinds"][0]["name"]
        == KIND
    )
    assert bridge["defaultCondition"] == {
        "interfaceType": "secret",
        "identityPath": "SecretId",
    }

    overrides = {
        item["operation"]: item["primaryCondition"]["interfaceType"]
        for item in bridge["operationMappings"]
    }
    assert len(overrides) == len(bridge["operationMappings"])
    assert overrides == {
        "BatchGetSecretValue": "batch",
        "CreateSecret": "service",
        "GetRandomPassword": "service",
        "ListSecrets": "service",
        "ValidateResourcePolicy": "service",
    }

    operations = []
    counts = {}
    for domain in release["spec"]["fieldValues"]:
        scope = domain["targetType"]
        assert domain["field"] == "interface.operations[].name"
        assert scope not in counts
        values = domain["values"]
        counts[scope] = len(values)
        assert set(domain["valueDescriptions"]) == set(values)
        assert all(
            len(description.strip()) >= 5
            for description in domain["valueDescriptions"].values()
        )
        interface = validators[scope].schema["properties"]["interface"]
        items = interface["properties"]["operations"]["items"]
        assert items["properties"]["name"]["enum"] == values
        for operation in values:
            assert scope == overrides.get(operation, "secret")
            for candidate, validator in validators.items():
                assert validator.is_valid(condition(candidate, operation)) == (
                    candidate == scope
                ), (
                    operation,
                    candidate,
                )
        operations.extend(values)
        assert not validators[scope].is_valid(
            {**condition(scope, values[0]), "kind": "other"}
        )

    assert counts == {"secret": 21, "service": 4, "batch": 1}
    assert len(operations) == len(set(operations)) == source["operationCount"] == 26
    # Pin the sorted operation names from the reviewed Smithy service shape.
    digest = hashlib.sha256(("\n".join(sorted(operations)) + "\n").encode()).hexdigest()
    assert digest == source["operationNamesSha256"]

    for scope, validator in validators.items():
        assert not validator.is_valid(condition(scope, "UnknownOperation"))


def test_readme_usage_matches_the_example_profiles(validators, release):
    tokens = MarkdownIt().parse((ROOT / "README.md").read_text(encoding="utf-8"))
    read, read_output, provision, provision_output = [
        yaml.safe_load(token.content) for token in tokens if token.type == "fence"
    ]
    for usage, output, filename in (
        (read, read_output, "read-secret-profile.yaml"),
        (provision, provision_output, "provision-secret-profile.yaml"),
    ):
        assert output == read_yaml(ROOT / "examples" / filename)
        assert output["conditions"] == [usage]
        assert output["extensions"] == [
            release["metadata"]["id"] + ":" + release["metadata"]["version"]
        ]
        validators[usage["interface"]["type"]].validate(usage)


def test_release_and_binding_registration(release):
    catalog = read_yaml(REPO / "tooling/extension-bindings/packages.yaml")
    for document, name in (
        (release, "runtimeconditions.extension-semantic.schema.yaml"),
        (catalog, "runtimeconditions.package-catalog.schema.yaml"),
    ):
        Draft202012Validator(read_yaml(MODEL_SCHEMAS / name)).validate(document)
    package = catalog["packages"]["aws-secrets-manager"]
    assert package["rootExtension"] == release["metadata"]["id"]
    assert set(package["languages"]) == {"go", "python", "typescript", "java"}
