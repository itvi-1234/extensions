"""Tell maintainers which registry setup a pull request needs before its packages publish.

publish-setup-card.yml runs this on every pull request that can change
generated bindings and posts the result as one comment, which later pushes
update in place.

The pull request's packages are the targets a push to main would regenerate
(generation.automatic_targets). Each one whose version is not on its registry
yet will be published after the merge, so it is looked up on that registry:

npm    A package that is not on npm gets its first release staged by the publish
       workflow, and a maintainer approves it. A package whose only version is
       the staged placeholder is still waiting for that approval. A package
       whose latest version was not published by trusted publishing has no
       trusted publisher yet, so the publish workflow would get a 404; the card
       gives the npm trust command for it.
PyPI   A project that is not on PyPI needs a pending trusted publisher, and the
       card lists the values to type in. The first upload turns it into the
       project's trusted publisher, so a project that exists needs nothing.

Go and Maven Central need no setup. Everything here reads public registry
data, so the check needs no token. The script reads the pull request only as
data: it parses YAML and runs git, and never runs code from the pull request.
"""

from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import yaml

from generation import CATALOG_FILE, automatic_targets, write_outputs

MARKER = "<!-- publish-setup-card -->"
OWNER, REPOSITORY = "runtimeconditions", "extensions"
NPM_WORKFLOW = "binding-publish-npm.yml"
PYPI_WORKFLOW, PYPI_ENVIRONMENT = "binding-publish-pypi.yml", "pypi"
STAGE_PLACEHOLDER = "0.0.0-stage"

# What a package needs, from most to least urgent.
PYPI_NEW = "pypi-new"  # add a pending publisher before publishing
NPM_STAGED = "npm-staged"  # approve the staged first release before publishing
NPM_NO_TRUST = "npm-no-trust"  # add a trusted publisher before publishing
NPM_NEW = "npm-new"  # nothing before the merge; approve and add trust after it
READY = "ready"
PUBLISHED = "published"  # this version is out already, nothing to publish
ACTION = {PYPI_NEW, NPM_STAGED, NPM_NO_TRUST}

Fetch = Callable[[str], bytes | None]


@dataclass(frozen=True)
class Package:
    target: str
    language: str
    name: str
    version: str


@dataclass(frozen=True)
class Finding:
    package: Package
    state: str


def fetch(url: str) -> bytes | None:
    """The body of a public URL, or None when it does not exist."""
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.read()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise


def packages(root: Path, base: str, head: str) -> list[Package]:
    """The npm and PyPI packages the pull request would regenerate."""
    chosen, _ = automatic_targets(root, base, head)
    catalog = yaml.safe_load((root / CATALOG_FILE).read_text(encoding="utf-8"))["packages"]
    found = []
    for target in chosen:
        key, language = target.split(":")
        if language in ("python", "typescript"):
            config = catalog[key]["languages"][language]
            found.append(Package(target, language, str(config["coordinate"]), str(config["version"])))
    return found


def npm_state(package: Package, get: Fetch) -> str:
    body = get("https://registry.npmjs.org/" + package.name.replace("/", "%2F"))
    if body is None:
        return NPM_NEW
    document = json.loads(body)
    versions = document.get("versions", {})
    if package.version in versions:
        return PUBLISHED
    if set(versions) <= {STAGE_PLACEHOLDER}:
        return NPM_STAGED
    latest = versions.get(document.get("dist-tags", {}).get("latest"), {})
    # npm records the trusted publisher on every version it published through OIDC.
    return READY if (latest.get("_npmUser") or {}).get("trustedPublisher") else NPM_NO_TRUST


def pypi_state(package: Package, get: Fetch) -> str:
    body = get(f"https://pypi.org/pypi/{package.name}/json")
    if body is None:
        return PYPI_NEW
    # The pending publisher that created the project stays its trusted publisher.
    return PUBLISHED if package.version in json.loads(body).get("releases", {}) else READY


def inspect(found: list[Package], get: Fetch = fetch) -> list[Finding]:
    return [
        Finding(package, npm_state(package, get) if package.language == "typescript" else pypi_state(package, get))
        for package in found
    ]


def trust_command(names: list[str]) -> str:
    flags = f"--file {NPM_WORKFLOW} --repo {OWNER}/{REPOSITORY} --allow-publish --allow-stage-publish --yes"
    if len(names) == 1:
        return f"npm trust github {names[0]} {flags}"
    return "\n".join(
        [
            f"for p in {' '.join(names)}; do",
            f'  npm trust github "$p" {flags}',
            "  sleep 2",
            "done",
        ]
    )


def card(findings: list[Finding]) -> str:
    by_state: dict[str, list[str]] = {}
    for finding in findings:
        by_state.setdefault(finding.state, []).append(finding.package.name)
    bold = lambda names: ", ".join(f"**{name}**" for name in names)  # noqa: E731
    lines = [MARKER, "### Publishing setup", ""]
    if not any(state in ACTION for state in by_state):
        lines += ["Nothing to set up on npm or PyPI before this pull request is published."]
    else:
        lines += [
            "For maintainers. Do these steps before you run the publish workflows for this pull request, "
            "or that run fails for the packages below. They need an account with write access to the package.",
        ]
    if names := by_state.get(PYPI_NEW):
        lines += [
            "",
            "#### PyPI: add a pending trusted publisher",
            "",
            f"{bold(names)} {'is' if len(names) == 1 else 'are'} not on PyPI yet. On pypi.org, open the "
            f"**{OWNER}** organization, then **Publishing**, and add a GitHub pending publisher for each project:",
            "",
            "| Field | Value |",
            "| --- | --- |",
            f"| PyPI Project Name | {' / '.join(names)} (one publisher each) |",
            f"| Owner | {OWNER} |",
            f"| Repository name | {REPOSITORY} |",
            f"| Workflow name | {PYPI_WORKFLOW} |",
            f"| Environment name | {PYPI_ENVIRONMENT} |",
            "",
            "A pending publisher does not reserve the name, so publish soon after adding it.",
        ]
    if names := by_state.get(NPM_STAGED):
        lines += [
            "",
            "#### npm: approve the staged first release",
            "",
            f"{bold(names)} {'has' if len(names) == 1 else 'have'} a staged first release that nobody approved, "
            "so the package does not exist on npm yet. Find the stage id and approve it (asks for 2FA):",
            "",
            "```sh",
            *[f"npm stage list {name}" for name in names],
            "npm stage approve <stage-id>",
            "```",
            "",
            "Then add its trusted publisher with the command in the next step.",
        ]
    trust = by_state.get(NPM_NO_TRUST, []) + by_state.get(NPM_STAGED, [])
    if trust:
        lines += [
            "",
            "#### npm: add a trusted publisher",
            "",
            f"{bold(trust)} {'has' if len(trust) == 1 else 'have'} no trusted publisher, because the latest version "
            "was not published by the publish workflow. Without one, npm answers that workflow with a 404. Run "
            "(asks for 2FA):",
            "",
            "```sh",
            trust_command(trust),
            "```",
            "",
            "npm drops a trusted publisher that is not used within 2 days, so run the publish workflow soon after. "
            "If the package's npm settings already show the publisher as Pending validation, it is set; skip it.",
        ]
    if names := by_state.get(NPM_NEW):
        lines += [
            "",
            "#### npm: new packages, nothing to do before the merge",
            "",
            f"{bold(names)} {'is' if len(names) == 1 else 'are'} not on npm yet. The publish workflow stages the "
            "first release with the stage-only token. After that run, approve it and add the trusted publisher, "
            "so later releases need no token:",
            "",
            "```sh",
            *[f"npm stage list {name}" for name in names],
            "npm stage approve <stage-id>",
            trust_command(names),
            "```",
        ]
    rest = [
        f"- **{finding.package.name}** {finding.package.version}: "
        + ("trusted publishing is set" if finding.state == READY else "already published")
        for finding in findings
        if finding.state in (READY, PUBLISHED)
    ]
    if rest:
        lines += ["", f"<details><summary>No setup needed ({len(rest)})</summary>", "", *rest, "", "</details>"]
    lines += ["", "Go and Maven Central need no setup."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, required=True, help="a checkout of the pull request, read as data")
    parser.add_argument("--base", required=True)
    parser.add_argument("--head", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    findings = inspect(packages(args.root, args.base, args.head))
    args.output.write_text(card(findings), encoding="utf-8")
    needed = any(finding.state in ACTION or finding.state == NPM_NEW for finding in findings)
    write_outputs(needed=str(needed).lower())
    print(args.output.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
