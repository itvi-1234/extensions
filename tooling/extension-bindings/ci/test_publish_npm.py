"""Exercise the npm publication script."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from generation import select_targets
from testsupport import RepoTestCase, load_script

script = load_script("publish-npm.py")


class NpmPublicationTests(RepoTestCase):
    def setUp(self) -> None:
        super().setUp()
        for key, name in (("owner", "@example/owner"), ("addon", "@example/addon")):
            self.packages[key]["languages"]["typescript"] = {
                "coordinate": name,
                "name": name,
                "version": "0.1.0",
                "sourceDirectory": f"bindings/{key}/typescript",
                "languageVersion": "20.19.6",
                "publicationMode": "registry",
                "registryId": "npm",
            }
        self.write_catalog()
        self.package("addon", "@example/addon")
        self.package("owner", "@example/owner", {"@example/addon": "^0.1.0"})
        self.write("tooling/extension-bindings/emitters/typescript/node_modules/typescript/bin/tsc", "")
        self.targets = select_targets(self.catalog, "owner:typescript,addon:typescript")
        # Every published package has a trusted publisher unless a test says otherwise.
        trusted = patch.object(script, "has_trusted_publisher", return_value=True)
        self.trusted = trusted.start()
        self.addCleanup(trusted.stop)

    def package(self, key: str, name: str, dependencies: dict | None = None, version: str = "0.1.0") -> None:
        self.write(
            f"bindings/{key}/typescript/package.json",
            json.dumps({"name": name, "version": version, "dependencies": dependencies or {}}),
        )
        self.write(f"bindings/{key}/typescript/tsconfig.json", "{}")

    def commands(self, calls) -> list[list[str]]:
        return [call.args[0] for call in calls]

    def test_dependencies_are_published_before_their_dependents(self) -> None:
        packages = {
            "@example/owner": {"dependencies": {"@example/addon": "^0.1.0", "left-pad": "^1.0.0"}},
            "@example/addon": {},
            "@example/leaf": {"dependencies": {"@example/owner": "^0.1.0"}},
        }
        self.assertEqual(
            script.publication_order(packages),
            ["@example/addon", "@example/owner", "@example/leaf"],
        )
        packages["@example/addon"] = {"dependencies": {"@example/leaf": "^0.1.0"}}
        with self.assertRaisesRegex(ValueError, "cycle"):
            script.publication_order(packages)

    def test_staged_publishing_needs_a_recent_npm(self) -> None:
        for version in ("11.15.0\n", "11.16.2", "12.0.0-pre.1"):
            script.check_npm_version(version)
        for version in ("10.8.2", "11.5.1", "11.14.9"):
            with self.assertRaisesRegex(ValueError, "11.15.0 or later"):
                script.check_npm_version(version)

    def test_a_package_must_match_its_catalog_entry(self) -> None:
        self.package("owner", "@example/other")
        catalog = {"packages": self.packages}
        with self.assertRaisesRegex(ValueError, "catalog says"):
            script.read_package(self.root, catalog, self.targets[1])

    def test_a_dry_run_builds_and_checks_but_never_publishes(self) -> None:
        with patch.object(script, "run") as run, patch.object(
            script, "already_published"
        ) as published:
            script.publish(self.root, self.targets, False)
        commands = self.commands(run.call_args_list)
        self.assertFalse(any(command[:2] == ["npm", "publish"] for command in commands))
        self.assertEqual(sum(command[:2] == ["npm", "pack"] for command in commands), 2)
        builds = [command[3] for command in commands if command[0] == "node"]
        self.assertTrue(builds[0].endswith("node_modules/@example/addon/tsconfig.json"))
        self.assertTrue(builds[1].endswith("node_modules/@example/owner/tsconfig.json"))
        published.assert_not_called()

    def test_publication_skips_versions_that_are_already_on_npm(self) -> None:
        def run(command, cwd, **options):
            return SimpleNamespace(stdout="11.15.0\n")

        with patch.object(script, "run", side_effect=run) as runner, patch.object(
            script, "already_published", side_effect=lambda name, version: name == "@example/addon"
        ), patch.object(script, "npm_status", return_value="published"):
            script.publish(self.root, self.targets, True)
        publishes = [
            call for call in runner.call_args_list if call.args[0][:2] == ["npm", "publish"]
        ]
        self.assertEqual(len(publishes), 1)
        self.assertEqual(
            publishes[0].args[0], ["npm", "publish", "--access", "public", "--ignore-scripts"]
        )
        self.assertTrue(str(publishes[0].args[1]).endswith("node_modules/@example/owner"))

    def test_an_unselected_dependency_is_built_but_not_published(self) -> None:
        def run(command, cwd, **options):
            return SimpleNamespace(stdout="11.15.0\n")

        targets = select_targets(self.catalog, "owner:typescript")
        with patch.object(script, "run", side_effect=run) as runner, patch.object(
            script, "already_published", return_value=False
        ) as published, patch.object(script, "npm_status", return_value="published"):
            script.publish(self.root, targets, True)
        commands = self.commands(runner.call_args_list)
        builds = [command[3] for command in commands if command[0] == "node"]
        self.assertEqual(len(builds), 2)
        self.assertTrue(builds[0].endswith("node_modules/@example/addon/tsconfig.json"))
        self.assertTrue(builds[1].endswith("node_modules/@example/owner/tsconfig.json"))
        publishes = [
            call for call in runner.call_args_list if call.args[0][:2] == ["npm", "publish"]
        ]
        self.assertEqual(len(publishes), 1)
        self.assertTrue(str(publishes[0].args[1]).endswith("node_modules/@example/owner"))
        published.assert_called_once_with("@example/owner", "0.1.0")

    def test_local_build_output_is_not_copied(self) -> None:
        self.write("bindings/addon/typescript/node_modules/stale/package.json", "{}")
        self.write("bindings/addon/typescript/dist/index.js", "")
        copied = []

        def run(command, cwd, **options):
            if command[0] == "node":
                directory = Path(command[3]).parent
                copied.append(sorted(path.name for path in directory.iterdir()))
            return SimpleNamespace(stdout="11.15.0\n")

        with patch.object(script, "run", side_effect=run):
            script.publish(self.root, self.targets, False)
        for names in copied:
            self.assertNotIn("node_modules", names)
            self.assertNotIn("dist", names)

    def test_publication_refuses_an_old_npm(self) -> None:
        with patch.object(
            script, "run", return_value=SimpleNamespace(stdout="10.8.2\n")
        ), self.assertRaisesRegex(ValueError, "npm 11.15.0"):
            script.publish(self.root, self.targets, True)

    def run_publication(self, statuses: dict[str, str], token: str | None):
        def run(command, cwd, **options):
            return SimpleNamespace(stdout="11.15.0\n")

        environment = {key: value for key, value in os.environ.items() if key != "NPM_STAGE_TOKEN"}
        if token:
            environment["NPM_STAGE_TOKEN"] = token
        with patch.object(script, "run", side_effect=run) as runner, patch.object(
            script, "already_published", return_value=False
        ), patch.object(script, "npm_status", side_effect=lambda name: statuses[name]), patch.dict(
            "os.environ", environment, clear=True
        ):
            script.publish(self.root, self.targets, True)
        return runner

    def test_a_first_release_is_staged_with_the_stage_token(self) -> None:
        runner = self.run_publication({"@example/addon": "missing", "@example/owner": "published"}, "stage-token")
        stages = [call for call in runner.call_args_list if call.args[0][:3] == ["npm", "stage", "publish"]]
        self.assertEqual(len(stages), 1)
        self.assertTrue(str(stages[0].args[1]).endswith("node_modules/@example/addon"))
        self.assertEqual(stages[0].kwargs["env"]["NODE_AUTH_TOKEN"], "stage-token")
        publishes = [call for call in runner.call_args_list if call.args[0][:2] == ["npm", "publish"]]
        self.assertEqual(len(publishes), 1)
        self.assertTrue(str(publishes[0].args[1]).endswith("node_modules/@example/owner"))
        self.assertNotIn("env", publishes[0].kwargs)

    def test_a_first_release_without_the_token_publishes_nothing(self) -> None:
        def run(command, cwd, **options):
            return SimpleNamespace(stdout="11.15.0\n")

        environment = {key: value for key, value in os.environ.items() if key != "NPM_STAGE_TOKEN"}
        statuses = {"@example/addon": "missing", "@example/owner": "published"}
        with patch.object(script, "run", side_effect=run) as runner, patch.object(
            script, "already_published", return_value=False
        ), patch.object(script, "npm_status", side_effect=lambda name: statuses[name]), patch.dict(
            "os.environ", environment, clear=True
        ), self.assertRaisesRegex(ValueError, "@example/addon not on npm yet.*NPM_STAGE_TOKEN"):
            script.publish(self.root, self.targets, True)
        # The check runs before anything is built, staged or published.
        self.assertEqual([call.args[0] for call in runner.call_args_list], [["npm", "--version"]])

    def test_a_staged_first_release_waits_for_approval(self) -> None:
        runner = self.run_publication({"@example/addon": "staged", "@example/owner": "published"}, None)
        commands = self.commands(runner.call_args_list)
        self.assertFalse(any(command[:3] == ["npm", "stage", "publish"] for command in commands))
        self.assertEqual(sum(command[:2] == ["npm", "publish"] for command in commands), 1)

    def test_a_package_without_trusted_publishing_gets_the_trust_command(self) -> None:
        self.trusted.return_value = False
        summaries = []
        with patch.object(script, "summarize", side_effect=summaries.append):
            self.run_publication({"@example/addon": "published", "@example/owner": "published"}, None)
        warning = next(text for text in summaries if text.startswith("⚠️"))
        self.assertIn("for p in @example/addon @example/owner; do", warning)
        self.assertIn("Pending validation", warning)

    def test_npm_refusing_an_untrusted_package_says_why(self) -> None:
        self.trusted.side_effect = lambda name, version: name != "@example/addon"

        def run(command, cwd, **options):
            if command[:2] == ["npm", "publish"] and str(cwd).endswith("@example/addon"):
                raise script.subprocess.CalledProcessError(1, command)
            return SimpleNamespace(stdout="11.15.0\n")

        with patch.object(script, "run", side_effect=run), patch.object(
            script, "already_published", return_value=False
        ), patch.object(script, "npm_status", return_value="published"), self.assertRaisesRegex(
            ValueError, "npm refused @example/addon: it has no trusted publisher"
        ):
            script.publish(self.root, self.targets, True)

    def test_a_version_another_run_published_meanwhile_is_skipped(self) -> None:
        def run(command, cwd, **options):
            if command[:2] == ["npm", "publish"] and str(cwd).endswith("@example/addon"):
                raise script.subprocess.CalledProcessError(1, command)
            return SimpleNamespace(stdout="11.15.0\n")

        # Not on npm when the run looked, there when npm refused the upload.
        answers = {"@example/addon": iter([False, True]), "@example/owner": iter([False])}
        summaries = []
        with patch.object(script, "run", side_effect=run) as runner, patch.object(
            script, "already_published", side_effect=lambda name, version: next(answers[name])
        ), patch.object(script, "npm_status", return_value="published"), patch.object(
            script, "summarize", side_effect=summaries.append
        ):
            script.publish(self.root, self.targets, True)
        self.assertIn("@example/addon@0.1.0 was published by another run meanwhile; skipped.", summaries)
        publishes = [call for call in runner.call_args_list if call.args[0][:2] == ["npm", "publish"]]
        self.assertEqual(len(publishes), 2, "the next package is still published")

    def test_a_first_release_staged_by_another_run_meanwhile_is_skipped(self) -> None:
        def run(command, cwd, **options):
            if command[:3] == ["npm", "stage", "publish"]:
                raise script.subprocess.CalledProcessError(1, command)
            return SimpleNamespace(stdout="11.15.0\n")

        statuses = {"@example/addon": iter(["missing", "staged"]), "@example/owner": iter(["published"])}
        summaries = []
        with patch.object(script, "run", side_effect=run), patch.object(
            script, "already_published", return_value=False
        ), patch.object(script, "npm_status", side_effect=lambda name: next(statuses[name])), patch.object(
            script, "summarize", side_effect=summaries.append
        ), patch.dict("os.environ", {"NPM_STAGE_TOKEN": "stage-token"}):
            script.publish(self.root, self.targets, True)
        self.assertIn("@example/addon was staged or published by another run meanwhile; skipped.", summaries)

    def test_npm_status_reads_the_registry(self) -> None:
        def view(stdout="", stderr="", code=0):
            return SimpleNamespace(returncode=code, stdout=stdout, stderr=stderr)

        cases = [
            (view(code=1, stderr="npm error code E404"), "missing"),
            (view(stdout='"0.0.0-stage"'), "staged"),
            (view(stdout='["0.0.0-stage", "0.1.0"]'), "published"),
            (view(stdout='["0.1.0"]'), "published"),
        ]
        for result, expected in cases:
            with self.subTest(expected=expected), patch("subprocess.run", return_value=result):
                self.assertEqual(script.npm_status("@example/addon"), expected)
        with patch("subprocess.run", return_value=view(code=1, stderr="network down")), self.assertRaisesRegex(
            ValueError, "could not read"
        ):
            script.npm_status("@example/addon")

    def test_publication_needs_the_emitter_dependencies(self) -> None:
        (self.root / "tooling/extension-bindings/emitters/typescript/node_modules/typescript/bin/tsc").unlink()
        with self.assertRaisesRegex(ValueError, "npm ci"):
            script.publish(self.root, self.targets, False)

    def test_other_languages_are_not_published(self) -> None:
        targets = select_targets(self.catalog, "owner:go")
        with patch.object(script, "run") as run:
            script.publish(self.root, targets, True)
        run.assert_not_called()


if __name__ == "__main__":
    import unittest

    unittest.main()
