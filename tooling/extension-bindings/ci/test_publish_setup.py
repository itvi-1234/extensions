"""Exercise the publishing setup card: registry states and the comment text."""

from __future__ import annotations

import json
import unittest

import publish_setup as script
from publish_setup import Package


def npm(name: str, version: str = "0.2.0") -> Package:
    return Package(f"{name}:typescript", "typescript", f"@example/{name}", version)


def pypi(name: str, version: str = "0.2.0") -> Package:
    return Package(f"{name}:python", "python", f"example-{name}", version)


def npm_document(versions: dict[str, dict], latest: str) -> bytes:
    return json.dumps({"versions": versions, "dist-tags": {"latest": latest}}).encode()


TRUSTED = {"_npmUser": {"name": "GitHub Actions", "trustedPublisher": {"id": "github"}}}
TOKEN = {"_npmUser": {"name": "someone"}}


class Registries:
    """A fake fetch that serves fixed bodies and answers 404 for anything else."""

    def __init__(self, bodies: dict[str, bytes]) -> None:
        self.bodies = bodies

    def __call__(self, url: str) -> bytes | None:
        return self.bodies.get(url)


class NpmStateTests(unittest.TestCase):
    URL = "https://registry.npmjs.org/@example%2Fqueue"

    def state(self, body: bytes | None, version: str = "0.2.0") -> str:
        return script.npm_state(npm("queue", version), Registries({self.URL: body} if body else {}))

    def test_a_missing_package_is_new(self) -> None:
        self.assertEqual(self.state(None), script.NPM_NEW)

    def test_only_the_stage_placeholder_means_the_first_release_waits_for_approval(self) -> None:
        self.assertEqual(self.state(npm_document({"0.0.0-stage": {}}, "0.0.0-stage")), script.NPM_STAGED)

    def test_the_latest_version_decides_whether_trusted_publishing_is_set(self) -> None:
        trusted = npm_document({"0.1.0": TOKEN, "0.1.1": TRUSTED}, "0.1.1")
        self.assertEqual(self.state(trusted), script.READY)
        token = npm_document({"0.1.0": TRUSTED, "0.1.1": TOKEN}, "0.1.1")
        self.assertEqual(self.state(token), script.NPM_NO_TRUST)

    def test_a_version_already_out_needs_nothing(self) -> None:
        self.assertEqual(self.state(npm_document({"0.2.0": TOKEN}, "0.2.0")), script.PUBLISHED)


class PypiStateTests(unittest.TestCase):
    JSON = "https://pypi.org/pypi/example-queue/json"

    def state(self, releases: list[str]) -> str:
        body = json.dumps({"releases": {version: [] for version in releases}}).encode()
        return script.pypi_state(pypi("queue"), Registries({self.JSON: body}))

    def test_a_missing_project_needs_a_pending_publisher(self) -> None:
        self.assertEqual(script.pypi_state(pypi("queue"), Registries({})), script.PYPI_NEW)

    def test_an_existing_project_already_has_its_publisher(self) -> None:
        self.assertEqual(self.state(["0.1.0"]), script.READY)
        self.assertEqual(self.state(["0.1.0", "0.2.0"]), script.PUBLISHED)


class CardTests(unittest.TestCase):
    def test_one_package_gets_one_trust_command_and_several_get_a_loop(self) -> None:
        one = script.trust_command(["@example/a"])
        self.assertTrue(one.startswith("npm trust github @example/a --file binding-publish-npm.yml"))
        self.assertIn("--allow-publish --allow-stage-publish --yes", one)
        loop = script.trust_command(["@example/a", "@example/b"])
        self.assertTrue(loop.startswith("for p in @example/a @example/b; do"))
        self.assertIn('npm trust github "$p"', loop)

    def test_each_state_gets_its_steps(self) -> None:
        findings = [
            script.Finding(pypi("new"), script.PYPI_NEW),
            script.Finding(npm("waiting"), script.NPM_STAGED),
            script.Finding(npm("untrusted"), script.NPM_NO_TRUST),
            script.Finding(npm("fresh"), script.NPM_NEW),
            script.Finding(npm("fine"), script.READY),
        ]
        text = script.card(findings)
        self.assertTrue(text.startswith(script.MARKER))
        self.assertIn("| PyPI Project Name | example-new (one publisher each) |", text)
        self.assertIn("| Environment name | pypi |", text)
        self.assertIn("Staged Packages", text)
        # The staged package needs a publisher once approved, like the untrusted one.
        self.assertIn("for p in @example/untrusted @example/waiting; do", text)
        self.assertIn("nothing to do before the merge", text)
        # A new package gets its trusted publisher with its next release, not now.
        self.assertNotIn("@example/fresh --file", text)
        self.assertNotIn("npm stage", text)
        self.assertIn("No setup needed (1)", text)

    def test_nothing_to_do_says_so(self) -> None:
        text = script.card([script.Finding(npm("fine"), script.PUBLISHED)])
        self.assertIn("Nothing to set up", text)
        self.assertNotIn("####", text)


if __name__ == "__main__":
    unittest.main()
