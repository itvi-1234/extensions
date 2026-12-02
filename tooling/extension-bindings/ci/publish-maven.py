"""Build the committed Java bindings and upload them to Maven Central through the Central Portal.

A dry run builds and checks every selected package, with sources and Javadoc jars, and installs each into a
throwaway local repository so that a package finds the selected packages it depends on. A real run signs each
package and uploads it with manual release: the Portal validates the upload, and nothing is public until someone
presses Publish on the deployment. With --auto-publish, the Portal publishes each upload once it passes
validation. The packages go up in waves: a wave holds every package whose selected dependencies came in earlier
waves, and all of its uploads go up one after another, each waiting only until the Portal validates it. Before the
next wave, the script waits for the whole wave at once until Maven Central serves it, because the next wave is
built against it. Nothing depends on the last wave, so the run ends once its uploads are validated and the Portal
finishes publishing them on its own.
Versions already on Maven Central are never uploaded again.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

from generation import Target, of_language, select_targets, summarize, write_outputs

LANGUAGE = "java"
TOOLING = Path("tooling/extension-bindings")
CENTRAL = "https://repo1.maven.org/maven2"
DEPLOYMENTS = "https://central.sonatype.com/publishing/deployments"
NS = {"m": "http://maven.apache.org/POM/4.0.0"}
Coordinate = tuple[str, str, str]


def text(node: ET.Element | None, path: str) -> str:
    found = node.find(path, NS) if node is not None else None
    return (found.text or "").strip() if found is not None and found.text else ""


def read_pom(root: Path, catalog: dict, target: Target) -> dict:
    """Read a committed pom.xml, check it against the catalog, and check it has what Maven Central requires."""
    key, directory, _ = target
    pom = ET.parse(root / directory / "pom.xml").getroot()
    found = (text(pom, "m:groupId"), text(pom, "m:artifactId"), text(pom, "m:version"))
    expected = catalog["packages"][key.split(":")[0]]["languages"][LANGUAGE]
    group, artifact = expected["coordinate"].split(":")
    if found != (group, artifact, str(expected["version"])):
        raise ValueError(
            f"{key}: {directory}/pom.xml is {':'.join(found)}, but the catalog says "
            f"{group}:{artifact}:{expected['version']}"
        )
    required = {
        "name": text(pom, "m:name"),
        "description": text(pom, "m:description"),
        "url": text(pom, "m:url"),
        "license": text(pom.find("m:licenses/m:license", NS), "m:name"),
        "developer": text(pom.find("m:developers/m:developer", NS), "m:name"),
        "scm url": text(pom, "m:scm/m:url"),
        "scm connection": text(pom, "m:scm/m:connection"),
        "scm developerConnection": text(pom, "m:scm/m:developerConnection"),
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise ValueError(f"{key}: {directory}/pom.xml lacks what Maven Central requires: {', '.join(missing)}")
    dependencies = [
        (text(item, "m:groupId"), text(item, "m:artifactId"), text(item, "m:version"))
        for item in pom.findall("m:dependencies/m:dependency", NS)
    ]
    return {"coordinate": found, "dependencies": dependencies, "directory": root / directory}


def location(coordinate: Coordinate) -> str:
    group, artifact, version = coordinate
    return f"{CENTRAL}/{group.replace('.', '/')}/{artifact}/{version}/{artifact}-{version}.pom"


def already_published(coordinate: Coordinate) -> bool:
    """Whether Maven Central already has this version. Versions there are immutable."""
    try:
        with urllib.request.urlopen(location(coordinate), timeout=30):
            return True
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        raise


def numbers(version: str) -> tuple[int, ...] | None:
    """The numbers of a plain release version such as 0.1.0, or None for anything else."""
    return tuple(int(part) for part in version.split(".")) if re.fullmatch(r"[0-9]+(?:\.[0-9]+)*", version) else None


def in_range(version: str, spec: str) -> bool:
    """Whether a release version satisfies a Maven version requirement: a version, or a range such as [0.1.0,0.2.0)."""
    found = numbers(version)
    if found is None:
        return False
    if spec[:1] not in "[(":
        return found == numbers(spec)
    match = re.fullmatch(r"([\[(])\s*([0-9.]*)\s*(?:(,)\s*([0-9.]*)\s*)?([\])])", spec)
    if match is None:
        raise ValueError(f"cannot read the version range {spec}")
    opening, low, comma, high, closing = match.groups()
    if not comma:
        return opening == "[" and closing == "]" and found == numbers(low)
    if low and (found < numbers(low) or (found == numbers(low) and opening == "(")):
        return False
    return not (high and (found > numbers(high) or (found == numbers(high) and closing == ")")))


def metadata_versions(group: str, artifact: str) -> list[str]:
    """The versions Maven Central lists for an artifact, or none when it is not there."""
    url = f"{CENTRAL}/{group.replace('.', '/')}/{artifact}/maven-metadata.xml"
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            root = ET.parse(response).getroot()
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return []
        raise
    return [(item.text or "").strip() for item in root.findall("./versioning/versions/version")]


def available(dependency: Coordinate) -> bool:
    """Whether Maven Central has a version that satisfies what a package depends on."""
    group, artifact, spec = dependency
    if spec[:1] not in "[(":
        return already_published(dependency)
    return any(in_range(version, spec) for version in metadata_versions(group, artifact))


def publication_order(packages: dict[Coordinate, dict]) -> list[Coordinate]:
    """Order the selected packages so every one comes after the selected packages it depends on."""
    ordered: list[Coordinate] = []
    state: dict[Coordinate, int] = {}
    by_name = {(group, artifact): (group, artifact, version) for group, artifact, version in packages}

    def visit(coordinate: Coordinate) -> None:
        if state.get(coordinate) == 2:
            return
        if state.get(coordinate) == 1:
            raise ValueError(f"package dependency cycle at {':'.join(coordinate)}")
        state[coordinate] = 1
        for group, artifact, spec in sorted(packages[coordinate]["dependencies"]):
            selected = by_name.get((group, artifact))
            if selected is not None and in_range(selected[2], spec):
                visit(selected)
        state[coordinate] = 2
        ordered.append(coordinate)

    for coordinate in sorted(packages):
        visit(coordinate)
    return ordered


def publication_waves(packages: dict[Coordinate, dict]) -> list[list[Coordinate]]:
    """Group the selected packages so each wave depends only on selected packages in earlier waves."""
    by_name = {(group, artifact): (group, artifact, version) for group, artifact, version in packages}
    level: dict[Coordinate, int] = {}
    for coordinate in publication_order(packages):
        needs = [
            level[selected]
            for group, artifact, spec in packages[coordinate]["dependencies"]
            if (selected := by_name.get((group, artifact))) is not None and in_range(selected[2], spec)
        ]
        level[coordinate] = 1 + max(needs, default=-1)
    waves: list[list[Coordinate]] = [[] for _ in range(1 + max(level.values(), default=-1))]
    for coordinate in publication_order(packages):
        waves[level[coordinate]].append(coordinate)
    return waves


def run(command: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=cwd, check=True, text=True)


def check_dependencies(coordinate: Coordinate, dependencies: list[Coordinate]) -> None:
    """A real upload is built against Maven Central, so what a package depends on must be public first."""
    for dependency in dependencies:
        if not available(dependency):
            raise ValueError(
                f"{':'.join(coordinate)} depends on {':'.join(dependency)}, which is not on Maven Central yet. "
                f"Publish it first, press Publish in the Portal at {DEPLOYMENTS}, wait until it is on Central, "
                "then run this again."
            )


def auto_publish_settings(pom_text: str) -> str:
    """The release settings with automatic publishing. The plugin still waits only until the upload is validated,
    so a bad upload fails at once; the Portal then publishes it while the next package uploads."""
    for required in ("<autoPublish>false</autoPublish>", "<waitUntil>validated</waitUntil>"):
        if required not in pom_text:
            raise ValueError(f"the release profile has no {required}; cannot publish automatically")
    return pom_text.replace("<autoPublish>false</autoPublish>", "<autoPublish>true</autoPublish>")


def wait_until_public(
    coordinates: list[Coordinate], timeout: float = 3600, poll: float = 60, sleep=time.sleep, clock=time.monotonic
) -> None:
    """Wait until Maven Central serves every given version, checking all of them on each poll."""
    deadline = clock() + timeout
    pending = list(coordinates)
    while pending := [coordinate for coordinate in pending if not already_published(coordinate)]:
        if clock() > deadline:
            names = ", ".join(":".join(coordinate) for coordinate in pending)
            raise ValueError(f"{names} published but not on Maven Central after {int(timeout)}s")
        sleep(poll)


def publish(root: Path, targets: list[Target], execute: bool, auto: bool = False) -> int:
    """Build and check, and when execute is true upload, the packages Central does not have yet. Return how many.

    With auto, each upload is published without pressing Publish in the Portal, and the script waits until it is
    on Maven Central before uploading a package that depends on it.
    """
    selected = of_language(targets, LANGUAGE)
    if not selected:
        summarize("No Java targets selected; nothing to publish.")
        return 0
    catalog = yaml.safe_load((root / TOOLING / "packages.yaml").read_text(encoding="utf-8"))
    packages = {}
    for target in selected:
        package = read_pom(root, catalog, target)
        packages[package["coordinate"]] = package
    done = []
    # A real run with auto publishing waits for Central once per wave; otherwise one wave holds every package.
    waves = publication_waves(packages) if execute and auto else [publication_order(packages)]
    with tempfile.TemporaryDirectory(prefix="maven-bindings-") as name:
        workspace = Path(name)
        local_repository = workspace / "repository"
        for number, wave in enumerate(waves):
            uploaded: list[Coordinate] = []
            for coordinate in wave:
                label = ":".join(coordinate)
                if already_published(coordinate):
                    summarize(f"{label} is already on Maven Central; skipped.")
                    continue
                copy = workspace / "sources" / coordinate[1]
                shutil.copytree(packages[coordinate]["directory"], copy, ignore=shutil.ignore_patterns("target"))
                if execute:
                    check_dependencies(coordinate, packages[coordinate]["dependencies"])
                    if auto:
                        # Only this temporary copy changes; the committed package keeps manual publishing.
                        pom_file = copy / "pom.xml"
                        pom_file.write_text(
                            auto_publish_settings(pom_file.read_text(encoding="utf-8")), encoding="utf-8"
                        )
                    try:
                        run(["mvn", "-B", "-Prelease", "deploy"], copy)
                    except subprocess.CalledProcessError as error:
                        # Central never takes a version twice. The Portal has no documented lookup by
                        # coordinates, so an upload another run made that is still publishing cannot be seen.
                        if already_published(coordinate):
                            summarize(f"{label} reached Maven Central from another run meanwhile; skipped.")
                            continue
                        raise ValueError(
                            f"the Central Portal refused {label}. If another publish run uploaded this version "
                            f"within the last hour, it may still be publishing: check {DEPLOYMENTS}, and when it "
                            "is there, nothing needs doing. Otherwise the Maven output above has the reason."
                        ) from error
                    if auto:
                        uploaded.append(coordinate)
                        summarize(f"Uploaded {label}; it passed validation and the Portal is publishing it.")
                    else:
                        summarize(
                            f"Uploaded {label} to the Central Portal and it passed validation. It is not public "
                            f"until someone presses Publish on the deployment at {DEPLOYMENTS}."
                        )
                else:
                    run(
                        ["mvn", "-B", "-Prelease", "-Dgpg.skip=true", f"-Dmaven.repo.local={local_repository}", "install"],
                        copy,
                    )
                    summarize(f"Built and checked {label}, with sources and Javadoc jars; dry run, nothing was uploaded.")
                done.append(label)
            if uploaded and number < len(waves) - 1:
                # The next wave is built against these, so they must be on Central first.
                wait_until_public(uploaded)
                summarize("On Maven Central: " + ", ".join(":".join(coordinate) for coordinate in uploaded) + ".")
            elif uploaded:
                # Nothing selected depends on the last wave, so the run does not wait for Central.
                summarize(
                    "Validated, and the Portal is publishing them: "
                    + ", ".join(":".join(coordinate) for coordinate in uploaded)
                    + f". They usually appear on Maven Central within 30 minutes; see {DEPLOYMENTS}."
                )
    summarize(("Uploaded: " if execute else "Would upload: ") + (", ".join(done) if done else "nothing new."))
    return len(done)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--targets", default="")
    parser.add_argument("--execute", action="store_true", help="sign and upload; without it the packages are only built and checked")
    parser.add_argument(
        "--auto-publish", action="store_true",
        help="with --execute, publish each upload without the Portal's Publish button and wait until it is on Central",
    )
    args = parser.parse_args()
    root = args.root.resolve()
    try:
        targets = select_targets(root / TOOLING / "packages.yaml", args.targets)
        count = publish(root, targets, args.execute, args.auto_publish)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError, urllib.error.URLError, ET.ParseError) as error:
        parser.exit(1, f"Maven publication failed: {error}\n")
    write_outputs(count=str(count))


if __name__ == "__main__":
    main()
