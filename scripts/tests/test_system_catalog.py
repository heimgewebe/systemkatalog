from __future__ import annotations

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

from render_system_catalog import render_text  # noqa: E402
from validate_system_catalog import validate  # noqa: E402


class SystemCatalogTests(unittest.TestCase):
    def _copy_repository(self, directory: str) -> Path:
        target = Path(directory) / "repo"
        shutil.copytree(ROOT, target, ignore=shutil.ignore_patterns(".git", "__pycache__", ".adler"))
        return target

    def test_repository_catalog_is_valid_and_roomless(self) -> None:
        result = validate(ROOT)
        self.assertEqual(result["status"], "valid")
        self.assertEqual(result["registrySystems"], 36)
        self.assertEqual(result["registryRelations"], 43)
        self.assertEqual(result["authorityDomains"], 19)
        self.assertEqual(result["catalogRepositories"], 26)
        self.assertEqual(result["fleetRepositories"], 11)
        self.assertEqual(result["fleetExclusions"], 0)
        scope = json.loads(
            (ROOT / "registry/ecosystem/organization-scope.v1.json").read_text(encoding="utf-8")
        )
        rows = scope["repositories"]
        self.assertEqual(result["organizationRepositories"], len(rows))
        self.assertEqual(result["organizationCatalogRepositories"], sum(
            row["classification"] == "catalog" for row in rows
        ))
        self.assertEqual(result["organizationArchivedReferences"], sum(
            row["classification"] in {"archived_reference", "archived_excluded"} for row in rows
        ))
        self.assertEqual(result["organizationExclusions"], sum(
            row["classification"] == "excluded" for row in rows
        ))
        self.assertEqual(result["activeLegacyRooms"], 0)
        for room in (
            "bestand",
            "pruefung",
            "steuerung",
            "vorzimmer",
            "heimgewebe",
            "weltgewebe",
            "werkstatt",
            "labor",
            "betrieb",
        ):
            self.assertFalse((ROOT / room).exists())

    def test_rendered_projection_matches_generator(self) -> None:
        actual = (ROOT / "rendered/system-catalog.md").read_text(encoding="utf-8")
        expected = render_text(ROOT)
        self.assertEqual(actual, expected)
        self.assertIn("# Systemkatalog", actual)
        self.assertNotIn("# Heimgewebe-Systemkatalog", actual)
        self.assertIn("## Repository-Abdeckung", actual)
        self.assertIn("`heimgewebe/metarepo`", actual)
        for deleted in (
            "vault-privat",
            "demo-repository",
            "heimlern",
            "hausKI",
            "leitwerk",
            "agent-control-surface",
            "sichter",
        ):
            self.assertNotIn(f"heimgewebe/{deleted}", actual)
        scope = json.loads(
            (ROOT / "registry/ecosystem/organization-scope.v1.json").read_text(encoding="utf-8")
        )
        self.assertIn(f'{len(scope["repositories"])} nicht geforkte Repositories', actual)

    def test_entrypoint_href_uses_raw_target_not_markdown_escape(self) -> None:
        from render_system_catalog import _entrypoints_cell

        rendered = _entrypoints_cell({"docs": "docs/a|b.md"})
        self.assertIn(r"[docs/a\|b.md]", rendered)
        self.assertIn("(../docs/a%7Cb.md)", rendered)
        self.assertNotIn(r"(../docs/a\|b.md)", rendered)

    def test_canonical_nodes_implement_the_full_system_contract(self) -> None:
        data = json.loads((ROOT / "registry/ecosystem/nodes.json").read_text(encoding="utf-8"))
        required = {
            "id", "name", "type", "purpose", "lifecycle",
            "notResponsibleFor", "truthOwnership", "entrypoints",
        }
        self.assertEqual(len(data["nodes"]), 36)
        for node in data["nodes"]:
            self.assertEqual(set(node), required)
            self.assertTrue(node["notResponsibleFor"])
            self.assertTrue(node["entrypoints"])
            self.assertIn(node["lifecycle"]["state"], {"active", "transition", "reference", "archived", "retired"})
            self.assertRegex(node["lifecycle"]["reviewedAt"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertTrue(node["lifecycle"]["evidenceRefs"])
        dashboard = next(node for node in data["nodes"] if node["id"] == "service:heim-pc-chatgpt-dashboard")
        self.assertEqual(dashboard["truthOwnership"], [])
        self.assertIn("task authorization or prioritization", dashboard["notResponsibleFor"])
        self.assertEqual(
            dashboard["entrypoints"],
            {"boundary": "docs/architecture/heim-pc-chatgpt-dashboard-boundary.md"},
        )
        self.assertIn("Nicht zuständig für", (ROOT / "rendered/system-catalog.md").read_text(encoding="utf-8"))
        rendered = (ROOT / "rendered/system-catalog.md").read_text(encoding="utf-8")
        self.assertIn("Wahrheitsbesitz", rendered)
        self.assertIn("Lebenszyklus", rendered)
        self.assertNotIn("| Heimserver | repository |", rendered)
        self.assertNotIn("| HausKI Audio | repository |", rendered)
        deleted_nodes = {
            "repo:agent-control-surface",
            "repo:aussensensor",
            "repo:hausKI",
            "repo:hausKI-audio",
            "repo:heimgeist",
            "repo:heimlern",
            "repo:heimserver",
            "repo:leitwerk",
            "repo:mitschreiber",
            "repo:vault-gewebe",
            "repo:sichter",
        }
        self.assertTrue(deleted_nodes.isdisjoint({node["id"] for node in data["nodes"]}))


    def test_deleted_repositories_are_not_grandfathered_components(self) -> None:
        policy = json.loads(
            (ROOT / "policy/component-admission.v1.json").read_text(encoding="utf-8")
        )
        deleted = {
            "repo:agent-control-surface",
            "repo:aussensensor",
            "repo:hausKI",
            "repo:hausKI-audio",
            "repo:heimgeist",
            "repo:heimlern",
            "repo:heimserver",
            "repo:leitwerk",
            "repo:mitschreiber",
            "repo:vault-gewebe",
            "repo:sichter",
        }
        self.assertTrue(deleted.isdisjoint(set(policy["grandfatheredNodeIds"])))


    def test_repository_relative_entrypoints_must_resolve(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = self._copy_repository(directory)
            nodes_path = root / "registry/ecosystem/nodes.json"
            data = json.loads(nodes_path.read_text(encoding="utf-8"))
            dashboard = next(
                node
                for node in data["nodes"]
                if node["id"] == "service:heim-pc-chatgpt-dashboard"
            )
            dashboard["entrypoints"] = {"chatgptApp": "Heim-PC Dashboard"}
            nodes_path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(
                ValueError,
                r"entrypoint missing: service:heim-pc-chatgpt-dashboard\.chatgptApp",
            ):
                validate(root)

    def test_reviewed_role_boundaries_are_explicit(self) -> None:
        nodes = json.loads((ROOT / "registry/ecosystem/nodes.json").read_text(encoding="utf-8"))["nodes"]
        by_id = {node["id"]: node for node in nodes}
        self.assertEqual(
            by_id["repo:wgx"]["purpose"],
            "WGX-v1 profile compatibility and repository-declared validation/task runner",
        )
        self.assertEqual(
            by_id["repo:wgx"]["truthOwnership"],
            ["wgx_profile_runner_contract"],
        )
        self.assertIn("fleet or policy truth", by_id["repo:wgx"]["notResponsibleFor"])
        self.assertIn("task coordination or priority", by_id["repo:wgx"]["notResponsibleFor"])
        self.assertEqual(
            by_id["repo:commonworld"]["truthOwnership"],
            ["commonworld_commons_admission"],
        )
        self.assertIn("evidence-bound", by_id["repo:commonworld"]["purpose"])
        self.assertEqual(
            by_id["repo:reposkop"]["truthOwnership"],
            ["repository_checkout_identity_continuity"],
        )
        self.assertIn("checkout identity", by_id["repo:reposkop"]["purpose"])
        self.assertIn(
            "remote repository freshness",
            by_id["repo:reposkop"]["notResponsibleFor"],
        )
        heim_pc = by_id["repo:heim-pc"]
        self.assertIn("host-local capability locators", heim_pc["purpose"])
        self.assertEqual(heim_pc["truthOwnership"], [])
        self.assertEqual(
            heim_pc["entrypoints"]["operatorEntry"],
            "https://github.com/heimgewebe/heim-pc/blob/21da6a19c28b03ad737dd42ca18e4dfa8707e820/manifest/operator-entry.v1.json",
        )
        for key, path in (("netdataRunbook", "netdata-monitoring.md"),
                          ("diagnosticToolkit", "diagnostic-toolkit.md")):
            self.assertEqual(
                heim_pc["entrypoints"][key],
                "https://github.com/heimgewebe/heim-pc/blob/21da6a19c28b03ad737dd42ca18e4dfa8707e820/runbooks/" + path,
            )
        grabowski = by_id["repo:grabowski"]["entrypoints"]
        self.assertEqual(grabowski["hostDiagnostics"], heim_pc["entrypoints"]["operatorEntry"])
        self.assertTrue(grabowski["capabilityCatalog"].endswith("/contracts/capability-catalog.v1.json"))
        self.assertTrue(grabowski["modelRouter"].endswith("/config/coding-agent-catalog.json"))
        self.assertEqual(
            heim_pc["entrypoints"]["asrPolicy"],
            "https://github.com/heimgewebe/asr/blob/55fbf9fc817ce5bef72bde0e8038a748b4a501ea/manifest/asr-engine-policy.v1.json",
        )
        self.assertEqual(
            heim_pc["entrypoints"]["asrEntrypoint"],
            "https://github.com/heimgewebe/asr/blob/55fbf9fc817ce5bef72bde0e8038a748b4a501ea/scripts/asr_engine.py",
        )
        self.assertIn(
            "registry/ecosystem/source-bindings.v1.json",
            heim_pc["lifecycle"]["evidenceRefs"],
        )
        self.assertEqual(
            heim_pc["entrypoints"]["asrArchitecture"],
            "https://github.com/heimgewebe/asr/blob/55fbf9fc817ce5bef72bde0e8038a748b4a501ea/architecture/asr-engine.md",
        )
        self.assertEqual(
            heim_pc["entrypoints"]["asrCapability"],
            "https://github.com/heimgewebe/asr/blob/55fbf9fc817ce5bef72bde0e8038a748b4a501ea/manifest/asr-capability.v1.json",
        )
        self.assertEqual(
            heim_pc["entrypoints"]["asrRunbook"],
            "https://github.com/heimgewebe/asr/blob/55fbf9fc817ce5bef72bde0e8038a748b4a501ea/runbooks/asr-local-transcription.md",
        )
        self.assertEqual(
            heim_pc["entrypoints"]["documentTextArchitecture"],
            "https://github.com/heimgewebe/heim-pc/blob/8a8ba30aec53a732c1dc170f690b61773fc541c5/architecture/document-text-engine.md",
        )
        self.assertEqual(
            heim_pc["entrypoints"]["documentTextPolicy"],
            "https://github.com/heimgewebe/heim-pc/blob/8a8ba30aec53a732c1dc170f690b61773fc541c5/manifest/document-text-engine-policy.v1.json",
        )
        self.assertEqual(
            heim_pc["entrypoints"]["documentTextContract"],
            "https://github.com/heimgewebe/heim-pc/blob/8a8ba30aec53a732c1dc170f690b61773fc541c5/manifest/document-text-contract.v1.json",
        )
        self.assertEqual(
            heim_pc["entrypoints"]["documentTextEntrypoint"],
            "https://github.com/heimgewebe/heim-pc/blob/8a8ba30aec53a732c1dc170f690b61773fc541c5/scripts/document_text_engine.py",
        )
        rendered_heim_pc = json.dumps(heim_pc, ensure_ascii=False).lower()
        self.assertNotIn("faster-whisper", rendered_heim_pc)
        self.assertNotIn("qwen", rendered_heim_pc)
        self.assertNotIn("parakeet", rendered_heim_pc)
        edges = json.loads(
            (ROOT / "registry/ecosystem/edges.json").read_text(encoding="utf-8")
        )["edges"]
        reposkop_relation = next(
            edge
            for edge in edges
            if edge["from"] == "repo:reposkop"
            and edge["to"] == "repo:systemkatalog"
        )
        self.assertIn("checkout identity", reposkop_relation["meaning"])
        self.assertIn("no effect authority", reposkop_relation["meaning"])

    def test_decommissioned_heimgeist_has_no_active_map_observer_relation(self) -> None:
        edges = json.loads(
            (ROOT / "registry/ecosystem/edges.json").read_text(encoding="utf-8")
        )["edges"]
        self.assertFalse(
            any(
                edge["from"] == "repo:heimgeist"
                and edge["to"] == "artifact:ecosystem-map"
                and edge["type"] == "observes"
                for edge in edges
            )
        )

    def test_missing_canonical_system_field_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            path = target / "registry/ecosystem/nodes.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            del data["nodes"][0]["notResponsibleFor"]
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "node 1 fields mismatch"):
                validate(target)

    def test_invalid_lifecycle_state_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            path = target / "registry/ecosystem/nodes.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["nodes"][0]["lifecycle"]["state"] = "running"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "lifecycle.state unsupported"):
                validate(target)

    def test_invalid_lifecycle_date_fails_closed(self) -> None:
        for reviewed_at in ("yesterday", "20260726", "2026-W30-7", "2026-02-30"):
            with self.subTest(reviewed_at=reviewed_at), tempfile.TemporaryDirectory() as directory:
                target = self._copy_repository(directory)
                path = target / "registry/ecosystem/nodes.json"
                data = json.loads(path.read_text(encoding="utf-8"))
                data["nodes"][0]["lifecycle"]["reviewedAt"] = reviewed_at
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "reviewedAt must use exact YYYY-MM-DD format"):
                    validate(target)

    def test_truth_ownership_drift_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            path = target / "registry/ecosystem/nodes.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            systemkatalog = next(node for node in data["nodes"] if node["id"] == "repo:systemkatalog")
            systemkatalog["truthOwnership"] = []
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "truth ownership differs from authority matrix"):
                validate(target)

    def test_archived_authority_owner_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            nodes_path = target / "registry/ecosystem/nodes.json"
            authority_path = target / "registry/ecosystem/authority-matrix.v1.json"
            nodes = json.loads(nodes_path.read_text(encoding="utf-8"))
            authority = json.loads(authority_path.read_text(encoding="utf-8"))
            leitstand = next(node for node in nodes["nodes"] if node["id"] == "repo:leitstand")
            self.assertEqual(leitstand["lifecycle"]["state"], "archived")
            leitstand["truthOwnership"] = ["general_operator_display"]
            authority["authorities"].append(
                {"domain": "general_operator_display", "owner": "leitstand", "projections": []}
            )
            nodes_path.write_text(json.dumps(nodes), encoding="utf-8")
            authority_path.write_text(json.dumps(authority), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "archived or retired system owns active truth domain"):
                validate(target)

    def test_unknown_authority_owner_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            path = target / "registry/ecosystem/authority-matrix.v1.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["authorities"][0]["owner"] = "unknown_owner"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "neither a catalog system nor an external principal"):
                validate(target)

    def test_repository_entrypoint_drift_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            path = target / "registry/ecosystem/nodes.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            systemkatalog = next(node for node in data["nodes"] if node["id"] == "repo:systemkatalog")
            systemkatalog["entrypoints"]["repository"] = "https://example.invalid/wrong"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "repository entrypoint mismatch"):
                validate(target)

    def test_active_room_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            (target / "steuerung").mkdir()
            (target / "steuerung/index.md").write_text("# stale room\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "legacy room roots remain active"):
                validate(target)

    def test_operational_field_in_registry_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            path = target / "registry/ecosystem/nodes.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["nodes"][0]["runtimeHealth"] = "green"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "prohibited operational fields"):
                validate(target)

    def test_runtime_projection_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            path = target / "policy/system-catalog.v1.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["runtimeProjection"] = {"service": "systemkatalog.service"}
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "runtimeProjection must remain absent"):
                validate(target)

    def test_old_repository_identity_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            path = target / "policy/system-catalog.v1.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["repository"] = "heimgewebe/heimgewebe-katalog"
            path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "repository identity mismatch"):
                validate(target)

    def test_second_authority_matrix_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            source = target / "registry/ecosystem/authority-matrix.v1.json"
            duplicate = target / "policy/competing-authority.json"
            duplicate.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "exactly one active system_catalog_authority_matrix"):
                validate(target)

    def test_manual_authority_assignment_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            path = target / "policy/manual-authority.json"
            path.write_text(
                json.dumps({"kind": "other", "authorities": [{"domain": "runtime", "owner": "catalog"}]}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "manual authority assignments outside the matrix"):
                validate(target)

    def test_legacy_catalog_kind_outside_archive_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = self._copy_repository(directory)
            path = target / "policy/legacy-catalog.json"
            path.write_text(json.dumps({"kind": "heimgewebe_system_catalog_policy"}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "legacy catalog kinds remain active outside the archive"):
                validate(target)


if __name__ == "__main__":
    unittest.main()
