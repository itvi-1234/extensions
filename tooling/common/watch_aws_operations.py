"""Compare an AWS service's operations with a hand-written extension.

AWS publishes a Smithy model for every service in aws/api-models-aws. An AWS
extension in this catalog is written by hand, and lists the service's
operations as the allowed values of interface.operations[].name. When AWS adds
or removes an operation, the extension needs a new release, so this script
compares the two lists:

    python tooling/common/watch_aws_operations.py \\
        --config catalog/aws/s3/aws-model.yaml --models-root ../api-models-aws

It compares against the newest release in the extension's releases/ folder,
writes a Markdown summary, and sets these GitHub outputs:

    changed      true when the lists differ
    fingerprint  a short hash of the difference, to recognise it again
    title        the issue title for this extension

Only operations are compared. AWS often changes documentation, enums and
request fields, and none of that changes what an application can declare with
the extension; a new or removed operation does.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

import yaml


def write_outputs(**outputs: str) -> None:
    if path := os.environ.get("GITHUB_OUTPUT"):
        with open(path, "a", encoding="utf-8") as stream:
            for name, value in outputs.items():
                stream.write(f"{name}={value}\n")


def version_order(version: str) -> tuple:
    return tuple(int(part) if part.isdigit() else -1 for part in re.split(r"[.-]", version))


def newest_release(extension_dir: Path) -> Path:
    releases = [path for path in (extension_dir / "releases").glob("*/runtimeconditions.extension.yaml")]
    if not releases:
        raise ValueError(f"{extension_dir}: no releases/*/runtimeconditions.extension.yaml")
    return max(releases, key=lambda path: version_order(path.parent.name))


def extension_operations(definition: dict, kind: str) -> set[str]:
    """The operation names an extension allows for one kind, across its interface types."""
    return {
        str(value)
        for entry in (definition.get("spec") or {}).get("fieldValues") or []
        if entry.get("field") == "interface.operations[].name" and entry.get("targetKind") == kind
        for value in entry.get("values") or []
    }


def model_operations(model: dict, service_shape: str) -> set[str]:
    service = model["shapes"][service_shape]
    return {operation["target"].split("#", 1)[1] for operation in service.get("operations", [])}


def model_revision(models_root: Path, path: str) -> str:
    result = subprocess.run(
        ["git", "log", "-1", "--format=%H %cs", "--", path], cwd=models_root, capture_output=True, text=True
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def compare(config_path: Path, models_root: Path) -> dict:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    release = newest_release(config_path.parent)
    definition = yaml.safe_load(release.read_text(encoding="utf-8"))
    model = json.loads((models_root / config["path"]).read_text(encoding="utf-8"))
    ours = extension_operations(definition, config["kind"])
    theirs = model_operations(model, config["serviceShape"])
    added, removed = sorted(theirs - ours), sorted(ours - theirs)
    difference = json.dumps({"added": added, "removed": removed}, sort_keys=True)
    return {
        "config": config,
        "release": release,
        "version": definition["metadata"]["version"],
        "revision": model_revision(models_root, config["path"]),
        "ours": len(ours),
        "theirs": len(theirs),
        "added": added,
        "removed": removed,
        "fingerprint": hashlib.sha256(difference.encode()).hexdigest()[:12],
    }


def summary(result: dict) -> str:
    config = result["config"]
    sha, _, date = result["revision"].partition(" ")
    source = f"https://github.com/{config['repository']}/blob/{sha or 'main'}/{config['path']}"
    lines = [
        f"<!-- aws-model-watch {config['kind']} {result['fingerprint']} -->",
        f"### {config['kind']}: AWS operations compared with the extension",
        "",
        f"- AWS model: [{config['path']}]({source})" + (f", changed {date}" if date else ""),
        f"- Extension: `{result['release'].as_posix()}` (version {result['version']})",
        f"- Operations: {result['theirs']} in the AWS model, {result['ours']} in the extension",
        "",
    ]
    if not result["added"] and not result["removed"]:
        lines.append("The extension lists every operation in the AWS model. Nothing to do.")
        return "\n".join(lines) + "\n"
    if result["added"]:
        lines += ["**AWS added** (not in the extension yet):", ""]
        lines += [f"- {name}" for name in result["added"]] + [""]
    if result["removed"]:
        lines += ["**AWS removed** (still in the extension):", ""]
        lines += [f"- {name}" for name in result["removed"]] + [""]
    lines += [
        "To fix it, write a new release of the extension by hand: add the new operations to the "
        "interface.operations[].name values of the right interface type, with a short description each, "
        "and decide what to do with removed ones. This issue closes itself once the newest release matches.",
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", type=Path, required=True, help="an extension's aws-model.yaml")
    parser.add_argument("--models-root", type=Path, required=True, help="a checkout of aws/api-models-aws")
    parser.add_argument("--output", type=Path, help="where to write the Markdown summary")
    args = parser.parse_args(argv)
    result = compare(args.config, args.models_root)
    text = summary(result)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    print(text)
    changed = bool(result["added"] or result["removed"])
    write_outputs(
        changed=str(changed).lower(),
        fingerprint=result["fingerprint"],
        title=f"AWS model changed: {result['config']['kind']} extension needs a new release",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
