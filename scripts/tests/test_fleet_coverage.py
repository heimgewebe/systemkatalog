from __future__ import annotations

import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from system_catalog_fleet import (  # noqa: E402
    FleetCoverageError,
    compare_with_source,
    load_coverage,
    parse_fleet_source,
    validate_coverage,
    validate_github_inventory,
)


class FleetCoverageTests(unittest.TestCase):
    def _repository_nodes(self, root: Path = ROOT) -> set[str]:
        nodes = json.loads(
            (root / "registry/ecosystem/nodes.json").read_text(encoding="utf-8")
        )["nodes"]
        return {item["id"] for item in nodes if item["type"] == "repository"}

    def test_repository_coverage_is_complete(self) -> None:
        coverage = validate_coverage(ROOT, self._repository_nodes())
        self.assertEqual(len(coverage["repositories"]), 26)
        self.assertEqual(
            coverage["membershipAuthority"],
            {
                "repository": "heimgewebe/metarepo",
                "commit": "43b7fc7150790948ae10e969e659a1925fc7b706",
                "path": "fleet/repos.yml",
                "contentSha256": "26c2411ea7ed900c4f76f575acd0435da14098ba4405571a119576cf018e5452",
                "scope": "fleet_membership_only",
            },
        )
        self.assertEqual(
            sum(
                item["membership"] in {"fleet", "related"}
                for item in coverage["repositories"]
            ),
            11,
        )
        self.assertEqual(coverage["sourceExclusions"], [])
        repositories = {item["repository"] for item in coverage["repositories"]}
        for deleted in ("heimlern", "hausKI", "leitwerk", "vault-gewebe", "sichter"):
            self.assertNotIn(f"heimgewebe/{deleted}", repositories)

    def test_archived_catalog_references_can_remain_outside_metarepo(self) -> None:
        coverage = load_coverage(ROOT)
        source = (
            {
                item["repository"].split("/", 1)[1]: item["membership"]
                for item in coverage["repositories"]
                if item["membership"] in {"fleet", "related"}
            },
            {},
        )
        self.assertEqual(compare_with_source(coverage, source)["fleetRepositories"], 11)
        archived = {
            item["repository"].split("/", 1)[1]
            for item in coverage["repositories"]
            if item["membership"] == "archived-reference"
        }
        scope = json.loads(
            (ROOT / "registry/ecosystem/organization-scope.v1.json").read_text(encoding="utf-8")
        )
        self.assertEqual(archived, {
            row["name"] for row in scope["repositories"]
            if row["classification"] == "archived_reference"
        })
        self.assertTrue({"semantAH", "plexer", "leitstand", "obsidian-bridge", "alpha-lab"} <= archived)

    def test_parser_and_comparison_accept_authority_shape(self) -> None:
        source_text = """---
static:
  include:
    - name: weltgewebe
      url: "https://github.com/alexdermohr/commonthing"
      status: related
    - name: vault-privat
      status: related
      fleet: false
repos:
  - name: metarepo
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "repos.yml"
            path.write_text(source_text, encoding="utf-8")
            source = parse_fleet_source(path)
        self.assertEqual(
            source,
            ({"weltgewebe": "related", "metarepo": "fleet"}, {"vault-privat": "excluded"}),
        )

    def test_missing_fleet_repository_fails_closed(self) -> None:
        coverage = load_coverage(ROOT)
        source = (
            {
                **{
                    item["repository"].split("/", 1)[1]: item["membership"]
                    for item in coverage["repositories"]
                    if item["membership"] in {"fleet", "related"}
                },
                "new-repository": "fleet",
            },
            {
                item["name"]: (
                    "archived-reference" if item["name"] in {"hausKI", "heimlern"} else "excluded"
                )
                for item in coverage["sourceExclusions"]
            },
        )
        with self.assertRaisesRegex(FleetCoverageError, "missing=.*new-repository"):
            compare_with_source(coverage, source)

    def test_fleet_authority_content_hash_mismatch_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "repos.yml"
            path.write_text("repos:\n  - name: metarepo\n", encoding="utf-8")
            with self.assertRaisesRegex(
                FleetCoverageError, "Fleet authority SHA-256 mismatch"
            ):
                parse_fleet_source(path, expected_sha256="0" * 64)

    def test_archived_reference_status_drift_fails_closed(self) -> None:
        coverage = copy.deepcopy(load_coverage(ROOT))
        alpha = next(item for item in coverage["repositories"] if item["repository"] == "heimgewebe/alpha-lab")
        alpha["membership"] = "archived-reference"
        coverage["sourceExclusions"] = [{"name": "alpha-lab", "reason": "synthetic archived fixture"}]
        source = ({
            item["repository"].split("/", 1)[1]: item["membership"]
            for item in coverage["repositories"]
            if item["membership"] in {"fleet", "related"}
        }, {"alpha-lab": "excluded"})
        with self.assertRaisesRegex(FleetCoverageError, "archived-reference drift"):
            compare_with_source(coverage, source)

    def test_active_archived_reference_fails_closed(self) -> None:
        source_text = """---
static:
  include:
    - name: heimlern
      status: archived-reference
repos:
  - name: metarepo
"""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "repos.yml"
            path.write_text(source_text, encoding="utf-8")
            with self.assertRaisesRegex(
                FleetCoverageError, "must set fleet: false: heimlern"
            ):
                parse_fleet_source(path)

    def test_repository_node_without_mapping_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "repo"
            shutil.copytree(
                ROOT, target, ignore=shutil.ignore_patterns(".git", "__pycache__", ".adler")
            )
            nodes = self._repository_nodes(target) | {"repo:unmapped"}
            with self.assertRaisesRegex(
                FleetCoverageError, "repository coverage mismatch"
            ):
                validate_coverage(target, nodes)

    def test_independent_source_is_narrowly_bound(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            path = target / "registry/ecosystem/fleet-coverage.v1.json"
            path.parent.mkdir(parents=True)
            data = load_coverage(ROOT)
            row = next(r for r in data["repositories"] if r["node"] == "repo:commonthing")
            for owner, membership in (
                ("heimgewebe", "related"), ("other", "related"), ("alexdermohr", "fleet")
            ):
                with self.subTest(owner=owner, membership=membership):
                    row["repository"] = f"{owner}/commonthing"
                    row["entrypoint"] = "https://github.com/" + row["repository"]
                    row["membership"] = membership
                    path.write_text(json.dumps(data), encoding="utf-8")
                    with self.assertRaises(FleetCoverageError):
                        validate_coverage(target, self._repository_nodes())

    def test_wrong_authority_owner_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "repo"
            shutil.copytree(
                ROOT, target, ignore=shutil.ignore_patterns(".git", "__pycache__", ".adler")
            )
            path = target / "registry/ecosystem/fleet-coverage.v1.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["membershipAuthority"]["repository"] = "heimgewebe/systemkatalog"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(
                FleetCoverageError, "membership authority mismatch"
            ):
                validate_coverage(target, self._repository_nodes(target))

    def test_github_inventory_shape_can_resolve_every_mapping(self) -> None:
        coverage = load_coverage(ROOT)
        inventory = [
            {
                "nameWithOwner": item["repository"],
                "isArchived": item["membership"] == "archived-reference",
            }
            for item in coverage["repositories"]
        ]
        self.assertEqual(validate_github_inventory(coverage, inventory), 26)

    def test_missing_github_repository_fails_closed(self) -> None:
        coverage = load_coverage(ROOT)
        inventory = [
            {"nameWithOwner": item["repository"], "isArchived": False}
            for item in coverage["repositories"][1:]
        ]
        with self.assertRaisesRegex(FleetCoverageError, "GitHub reference drift"):
            validate_github_inventory(coverage, inventory)

    def test_archived_reference_mismatch_fails_closed(self) -> None:
        coverage = copy.deepcopy(load_coverage(ROOT))
        alpha = next(item for item in coverage["repositories"] if item["repository"] == "heimgewebe/alpha-lab")
        alpha["membership"] = "archived-reference"
        inventory = [
            {"nameWithOwner": item["repository"], "isArchived": False}
            for item in coverage["repositories"]
        ]
        with self.assertRaisesRegex(FleetCoverageError, "archived_mismatch=.*heimgewebe/alpha-lab"):
            validate_github_inventory(coverage, inventory)

    def test_non_array_github_inventory_fails_closed(self) -> None:
        with self.assertRaisesRegex(FleetCoverageError, "must be an array"):
            validate_github_inventory(load_coverage(ROOT), {})

    def test_unknown_top_level_fleet_section_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "repos.yml"
            path.write_text("repos:\n  - name: metarepo\nunknown:\n  value: true\n", encoding="utf-8")
            with self.assertRaisesRegex(FleetCoverageError, "unsupported Fleet YAML"):
                parse_fleet_source(path)


if __name__ == "__main__":
    unittest.main()