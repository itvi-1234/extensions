from pathlib import Path

import pytest
import yaml
from jsonschema import Draft202012Validator
from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[2]
RELEASE = ROOT / "releases/0.1.0/runtimeconditions.extension.yaml"
SCHEMAS = REPO / "tooling/extension-bindings/model"


def read_yaml(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def release():
    return read_yaml(RELEASE)


@pytest.fixture(scope="module")
def validator(release):
    schema = release["spec"]["schemas"][0]["schema"]
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def condition(**settings):
    return {
        "name": "orders-store",
        "kind": "rc.cql",
        "interface": {"type": "keyspace", **settings},
    }


@pytest.mark.parametrize(
    "settings", [{}, {"keyspace": "orders"}, {"keyspace": "Orders"}]
)
def test_accepts_platform_selected_or_explicit_keyspace(validator, settings):
    validator.validate({**condition(**settings), "optional": True})


@pytest.mark.parametrize("name", [None, "", "  ", 42])
def test_requires_a_nonblank_logical_name(validator, name):
    value = condition()
    if name is None:
        del value["name"]
    else:
        value["name"] = name
    assert not validator.is_valid(value)


@pytest.mark.parametrize("keyspace", [None, "", "  ", 42, ["orders", "billing"]])
def test_rejects_invalid_or_multiple_keyspaces(validator, keyspace):
    assert not validator.is_valid(condition(keyspace=keyspace))


@pytest.mark.parametrize(
    "interface",
    [
        {},
        {"type": "relational"},
        {"type": "keyspace", "contactPoints": ["example.invalid"]},
        {"type": "keyspace", "localDatacenter": "dc1"},
        {"type": "keyspace", "password": "example"},
    ],
)
def test_rejects_other_interfaces_and_connection_settings(validator, interface):
    assert not validator.is_valid({**condition(), "interface": interface})


def test_example_matches_readme_and_release(validator, release):
    tokens = MarkdownIt().parse((ROOT / "README.md").read_text(encoding="utf-8"))
    declaration, profile = [
        yaml.safe_load(token.content) for token in tokens if token.type == "fence"
    ]
    assert profile == read_yaml(ROOT / "examples/orders-profile.yaml")
    assert profile["extensions"] == [
        release["metadata"]["id"] + ":" + release["metadata"]["version"]
    ]
    assert profile["conditions"] == [declaration]
    validator.validate(declaration)


def test_release_and_package_registration(release):
    catalog = read_yaml(REPO / "tooling/extension-bindings/packages.yaml")
    for document, schema_name in [
        (release, "runtimeconditions.extension-semantic.schema.yaml"),
        (catalog, "runtimeconditions.package-catalog.schema.yaml"),
    ]:
        Draft202012Validator(read_yaml(SCHEMAS / schema_name)).validate(document)
    package = catalog["packages"]["cql"]
    assert package["rootExtension"] == release["metadata"]["id"]
    assert set(package["languages"]) == {"go", "python", "typescript", "java"}
