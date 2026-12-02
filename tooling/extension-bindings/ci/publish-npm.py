"""Build the committed TypeScript bindings and publish them to npm.

A package that is already on npm is published with trusted publishing: npm
accepts this workflow's OIDC identity, so no token is used.

npm cannot trust a workflow for a package that does not exist yet. So the first
release of a new package is staged instead, with the stage-only token in
NPM_STAGE_TOKEN. Staging needs no 2FA and publishes nothing: npm shows the
package with a 0.0.0-stage placeholder until a maintainer approves the staged
version on npmjs.com with 2FA. The maintainer then adds a trusted publisher to
the package, and later releases use trusted publishing like the others.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import yaml

from generation import Target, of_language, select_targets, summarize
from publish_setup import NPM_NO_TRUST, fetch, npm_state, trust_command
from publish_setup import Package as SetupPackage

LANGUAGE = "typescript"
TOOLING = Path("tooling/extension-bindings")
EMITTER = TOOLING / "emitters/typescript"
# Staged publishing needs npm 11.15.0; trusted publishing alone needs 11.5.1.
MINIMUM_NPM = (11, 15, 0)
STAGE_TOKEN = "NPM_STAGE_TOKEN"
STAGE_PLACEHOLDER = "0.0.0-stage"


def read_package(root: Path, catalog: dict, target: Target) -> dict:
    """Read a committed package.json and check it against the catalog entry."""
    key, directory, _ = target
    package = json.loads((root / directory / "package.json").read_text(encoding="utf-8"))
    expected = catalog["packages"][key.split(":")[0]]["languages"][LANGUAGE]
    if package["name"] != expected["name"] or package["version"] != str(expected["version"]):
        raise ValueError(
            f"{key}: {directory}/package.json is "
            f"{package['name']}@{package['version']}, but the catalog says "
            f"{expected['name']}@{expected['version']}"
        )
    return package


def publication_order(packages: dict[str, dict]) -> list[str]:
    """Order package names so every selected dependency comes before its dependents."""
    ordered: list[str] = []
    state: dict[str, int] = {}

    def visit(name: str) -> None:
        if state.get(name) == 2:
            return
        if state.get(name) == 1:
            raise ValueError(f"package dependency cycle at {name}")
        state[name] = 1
        for dependency in sorted(packages[name].get("dependencies", {})):
            if dependency in packages:
                visit(dependency)
        state[name] = 2
        ordered.append(name)

    for name in sorted(packages):
        visit(name)
    return ordered


def add_unselected_dependencies(
    root: Path, catalog: dict, packages: dict[str, dict], directories: dict[str, Path]
) -> set[str]:
    """Add the packages from this repository that the selection depends on but did not select.

    A selected package can depend on one that is not selected, for example
    because that version is already on npm. It is built from the committed tree
    next to its dependents, so they compile, but it is not published.
    """
    available: dict[str, tuple[dict, Path]] = {}
    for target in select_targets(root / TOOLING / "packages.yaml", "all", (LANGUAGE,)):
        package = read_package(root, catalog, target)
        available[package["name"]] = (package, root / target[1])
    added: set[str] = set()
    pending = list(packages)
    while pending:
        for dependency in sorted(packages[pending.pop()].get("dependencies", {})):
            if dependency in available and dependency not in packages:
                packages[dependency], directories[dependency] = available[dependency]
                added.add(dependency)
                pending.append(dependency)
    return added


def check_npm_version(version: str) -> None:
    numbers = tuple(int(part) for part in version.strip().split("-")[0].split(".")[:3])
    if numbers < MINIMUM_NPM:
        raise ValueError(
            "staged and trusted publishing need npm "
            + ".".join(map(str, MINIMUM_NPM))
            + f" or later, but npm {version.strip()} is installed"
        )


def run(command: list[str], cwd: Path, **options) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, check=True, text=True, **options)


def already_published(name: str, version: str) -> bool:
    result = subprocess.run(
        ["npm", "view", f"{name}@{version}", "version"],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0 and result.stdout.strip() == version


def has_trusted_publisher(name: str, version: str) -> bool:
    """Whether the latest version on npm came through trusted publishing.

    npm does not show trusted publisher settings publicly, so one added in the
    last two days, still Pending validation, looks the same as none.
    """
    return npm_state(SetupPackage(f"{name}:typescript", "typescript", name, version), fetch) != NPM_NO_TRUST


def untrusted_warning(names: list[str]) -> str:
    return "\n".join(
        [
            f"⚠️ {', '.join(names)}: the latest version on npm was not published through trusted publishing, "
            "so npm refuses this workflow with a 404 unless a trusted publisher was added since. If you added "
            "it in the last 2 days and npmjs.com shows Pending validation, this run validates it. Otherwise "
            "add it (asks for 2FA) and run again:",
            "",
            "```sh",
            trust_command(names),
            "```",
        ]
    )


def npm_status(name: str) -> str:
    """Whether a package is on npm: "published", "missing", or "staged" when only
    the placeholder of a staged first release exists, waiting for approval."""
    result = subprocess.run(
        ["npm", "view", name, "versions", "--json"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        if "E404" in result.stderr:
            return "missing"
        raise ValueError(f"could not read {name} from npm: {result.stderr.strip()}")
    versions = json.loads(result.stdout or "[]")
    versions = [versions] if isinstance(versions, str) else versions
    return "staged" if set(versions) <= {STAGE_PLACEHOLDER} else "published"


def publish(root: Path, targets: list[Target], execute: bool) -> None:
    selected = of_language(targets, LANGUAGE)
    if not selected:
        summarize("No TypeScript targets selected; nothing to publish.")
        return
    tsc = root / EMITTER / "node_modules/typescript/bin/tsc"
    if not tsc.is_file():
        raise ValueError(f"install the emitter dependencies first (npm ci in {root / EMITTER}): {tsc} is missing")
    if execute:
        check_npm_version(run(["npm", "--version"], root, capture_output=True).stdout)
    catalog = yaml.safe_load((root / TOOLING / "packages.yaml").read_text(encoding="utf-8"))
    packages = {}
    directories = {}
    for target in selected:
        package = read_package(root, catalog, target)
        packages[package["name"]] = package
        directories[package["name"]] = root / target[1]
    build_only = add_unselected_dependencies(root, catalog, packages, directories)
    statuses: dict[str, str] = {}
    untrusted: list[str] = []
    if execute:
        # Decide every package before publishing any, so a missing token stops
        # the run before it has published only some of them.
        for package_name in packages:
            if package_name not in build_only and not already_published(
                package_name, packages[package_name]["version"]
            ):
                statuses[package_name] = npm_status(package_name)
        first_releases = sorted(name for name, status in statuses.items() if status == "missing")
        if first_releases and not os.environ.get(STAGE_TOKEN):
            raise ValueError(
                f"{', '.join(first_releases)} not on npm yet. A first release is staged with the "
                f"stage-only token in the {STAGE_TOKEN} secret, which is not set."
            )
        untrusted = sorted(
            name
            for name, status in statuses.items()
            if status == "published" and not has_trusted_publisher(name, packages[name]["version"])
        )
        if untrusted:
            summarize(untrusted_warning(untrusted))
    published = []
    staged = []
    with tempfile.TemporaryDirectory(prefix="npm-bindings-") as name:
        # Each package is built where its dependencies resolve, from the same
        # committed tree a consumer would receive.
        workspace = Path(name)
        for package_name in publication_order(packages):
            destination = workspace / "node_modules" / package_name
            # Local build output is never part of the committed tree.
            shutil.copytree(
                directories[package_name], destination, ignore=shutil.ignore_patterns("node_modules", "dist")
            )
            run(["node", str(tsc), "-p", str(destination / "tsconfig.json")], root)
            version = packages[package_name]["version"]
            if package_name in build_only:
                summarize(
                    f"Built {package_name}@{version} for the packages that depend on it; "
                    "not selected, so not published."
                )
                continue
            run(["npm", "pack", "--dry-run", "--ignore-scripts"], destination, capture_output=True)
            status = statuses.get(package_name)
            if not execute:
                summarize(f"Built and checked {package_name}@{version}; dry run, nothing was published.")
            elif status is None:
                summarize(f"{package_name}@{version} is already on npm; skipped.")
            elif status == "staged":
                summarize(
                    f"{package_name} has a staged first release waiting for approval on npmjs.com "
                    "(Staged Packages); skipped."
                )
            elif status == "missing":
                try:
                    run(
                        ["npm", "stage", "publish", "--access", "public", "--ignore-scripts"],
                        destination,
                        env={**os.environ, "NODE_AUTH_TOKEN": os.environ[STAGE_TOKEN]},
                    )
                except subprocess.CalledProcessError:
                    if npm_status(package_name) == "missing":
                        raise
                    summarize(f"{package_name} was staged or published by another run meanwhile; skipped.")
                    continue
                staged.append(f"{package_name}@{version}")
                summarize(f"Staged {package_name}@{version} as its first release.")
            else:
                try:
                    run(["npm", "publish", "--access", "public", "--ignore-scripts"], destination)
                except subprocess.CalledProcessError as error:
                    # npm never takes a version twice; another run may have published it moments ago.
                    if already_published(package_name, version):
                        summarize(f"{package_name}@{version} was published by another run meanwhile; skipped.")
                        continue
                    if package_name in untrusted:
                        raise ValueError(
                            f"npm refused {package_name}: it has no trusted publisher for this workflow. "
                            "The run summary has the npm trust command."
                        ) from error
                    raise
                published.append(f"{package_name}@{version}")
                summarize(f"Published {package_name}@{version}.")
    if execute:
        summarize("Published to npm: " + (", ".join(published) if published else "nothing new."))
        if staged:
            summarize(
                "Staged, waiting for a maintainer: " + ", ".join(staged) + ". Approve each one on "
                "npmjs.com under Staged Packages, with 2FA. Before the next release of these "
                "packages, add a trusted publisher to each (npm trust github), then publish "
                "within two days."
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--targets", default="")
    parser.add_argument(
        "--execute",
        action="store_true",
        help="publish; without it the packages are only built and checked",
    )
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        targets = select_targets(root / TOOLING / "packages.yaml", args.targets)
        publish(root, targets, args.execute)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        if isinstance(error, subprocess.CalledProcessError) and error.stderr:
            print(error.stderr)
        parser.exit(1, f"npm publication failed: {error}\n")


if __name__ == "__main__":
    main()
