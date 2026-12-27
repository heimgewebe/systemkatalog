from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from systemkatalog_query import query, query_safe  # noqa: E402


class SystemkatalogQueryTests(unittest.TestCase):
    def test_scope_exclusions_are_answers_without_granting_ownership(self) -> None:
        for value in ("asr", "repo:asr", "heimgewebe/ASR", "gegner"):
            result = query_safe(ROOT, "repository", value)
            self.assertEqual(result["status"], "ok")
            self.assertNotIn("error", result)
            details = result["result"]
            self.assertIn(details["scopeEvidence"], result["sourceEvidence"])
            self.assertNotIn("system", details)
            self.assertNotIn("sourceBinding", details)
            self.assertEqual(details["matchCount"], 0)
            self.assertEqual(details["resolution"], "excluded")
            self.assertEqual(len(details["scopeEvidence"]["sha256"]), 64)
            if value != "gegner":
                self.assertEqual(details["intent"], "audio.transcribe")
                self.assertIn("operator-entry.v1.json", details["operatorEntry"])
        miss = query_safe(ROOT, "entrypoints", "never-admitted-example")
        self.assertEqual(miss["error"]["details"]["resolution"], "unknown")
        self.assertEqual(query(ROOT, "repository", "heimgewebe/grabowski")["status"], "ok")

    def test_exclusion_cli_preserves_the_scope_instead_of_inventing_a_node(self) -> None:
        for command in ("system", "repository", "entrypoints", "relations"):
            args = [sys.executable, str(SCRIPTS / "systemkatalog_query.py"),
                    command, "heimgewebe/familiengewebe"]
            if command == "relations":
                args.append("--active-only")
            payload = json.loads(subprocess.check_output(args, cwd=ROOT, text=True))
            self.assertEqual(payload["kind"], "system_catalog_query_result")
            self.assertEqual(payload["result"]["resolution"], "excluded")
            self.assertNotIn("relations", payload["result"])
            self.assertNotIn("entrypoints", payload["result"])
            self.assertIn("registry/ecosystem/organization-scope.v1.json", payload["sourcePaths"])
        foreign = query_safe(ROOT, "repository", "other/familiengewebe")
        self.assertEqual(foreign["error"]["details"]["resolution"], "unknown")

    def test_missing_scope_is_not_an_unknown_repository(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = self._copy_catalog(Path(directory))
            (root / "registry/ecosystem/organization-scope.v1.json").unlink()
            self.assertEqual(query_safe(root, "system", "asr")["error"]["code"], "source_missing")
            self.assertEqual(query(root, "system", "grabowski")["status"], "ok")

    def _copy_catalog(self, destination: Path) -> Path:
        shutil.copytree(ROOT / "registry", destination / "registry")
        shutil.copytree(ROOT / "rendered", destination / "rendered")
        return destination

    def test_system_query_returns_source_binding_and_resilience(self) -> None:
        result = query(ROOT, "system", "grabowski")
        self.assertEqual(result["schemaVersion"], 2)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["result"]["system"]["id"], "repo:grabowski")
        self.assertEqual(
            result["result"]["sourceBinding"]["system"], "repo:grabowski"
        )
        self.assertEqual(
            result["result"]["resilience"]["criticality"], "foundational"
        )
        self.assertIn(
            "registry/ecosystem/resilience.v1.json", result["sourcePaths"]
        )
        self.assertNotIn("registry/ecosystem/edges.json", result["sourcePaths"])
        self.assertEqual(
            result["catalogRepository"], "heimgewebe/systemkatalog"
        )

    def test_source_evidence_is_query_specific_and_digest_bound(self) -> None:
        result = query(ROOT, "failure-domain", "host:heim-pc")
        self.assertEqual(
            result["sourcePaths"],
            ["registry/ecosystem/resilience.v1.json"],
        )
        evidence = result["sourceEvidence"][0]
        self.assertEqual(
            evidence["path"], "registry/ecosystem/resilience.v1.json"
        )
        self.assertEqual(len(evidence["sha256"]), 64)
        self.assertGreater(evidence["bytes"], 0)

    def test_catalog_identity_binds_artifact_manifest(self) -> None:
        result = query(ROOT, "system", "grabowski")
        manifest = result["catalogIdentity"]["artifactManifest"]
        self.assertEqual(
            manifest["path"],
            "rendered/ecosystem-map-artifact-manifest.json",
        )
        self.assertEqual(len(manifest["sha256"]), 64)
        self.assertEqual(
            manifest["source"]["repository"], "heimgewebe/systemkatalog"
        )
        self.assertEqual(len(manifest["source"]["commit"]), 40)

    def test_foreign_manifest_repository_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = self._copy_catalog(Path(temporary))
            path = root / "rendered/ecosystem-map-artifact-manifest.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["source"]["repository"] = "heimgewebe/not-systemkatalog"
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            result = query_safe(root, "system", "grabowski")
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["error"]["code"], "inconsistent_catalog")
        self.assertEqual(
            result["error"]["details"]["field"], "source.repository"
        )

    def test_malformed_manifest_source_identity_fails_closed(self) -> None:
        mutations = (
            ("commit", "not-a-git-object", "source.commit"),
            ("generatedAt", None, "source.generatedAt"),
        )
        for key, value, expected_field in mutations:
            with self.subTest(field=key), tempfile.TemporaryDirectory() as temporary:
                root = self._copy_catalog(Path(temporary))
                path = root / "rendered/ecosystem-map-artifact-manifest.json"
                payload = json.loads(path.read_text(encoding="utf-8"))
                payload["source"][key] = value
                path.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                result = query_safe(root, "system", "grabowski")
            self.assertEqual(result["status"], "degraded")
            self.assertEqual(result["error"]["code"], "source_malformed")
            self.assertEqual(
                result["error"]["details"]["field"], expected_field
            )

    def test_repository_query_exposes_target_criticality(self) -> None:
        result = query(ROOT, "repository", "commonthing")
        self.assertEqual(
            result["result"]["resilience"]["criticality"], "essential"
        )

    def test_superseded_weltgewebe_repository_alias_fails_closed(self) -> None:
        result = query_safe(ROOT, "repository", "weltgewebe")
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["error"]["code"], "query_not_unique")
        self.assertEqual(result["error"]["details"]["matchCount"], 0)

    def test_truth_owner_uses_authority_matrix_and_node_truth_ownership(self) -> None:
        result = query(ROOT, "truth-owner", "agent_routing")
        self.assertEqual(result["result"]["authority"]["owner"], "grabowski")
        self.assertEqual(
            result["result"]["ownerSystem"]["id"], "repo:grabowski"
        )
        self.assertEqual(
            result["result"]["ownerResilience"]["criticality"],
            "foundational",
        )

    def test_archived_display_has_no_current_truth_owner(self) -> None:
        result = query_safe(ROOT, "truth-owner", "general_operator_display")
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["error"]["code"], "query_not_unique")
        self.assertEqual(result["error"]["details"]["matchCount"], 0)
        leitstand = query(ROOT, "system", "leitstand")["result"]["system"]
        self.assertEqual(leitstand["lifecycle"]["state"], "archived")
        self.assertEqual(leitstand["truthOwnership"], [])
        matrix = query(ROOT, "authority-matrix")["result"]["authorities"]
        self.assertTrue(all(item["owner"] != "leitstand" for item in matrix))
        self.assertTrue(all("leitstand" not in item["projections"] for item in matrix))

    def test_authority_matrix_query_is_bounded(self) -> None:
        result = query(ROOT, "authority-matrix")
        self.assertTrue(result["result"]["authorities"])
        self.assertEqual(
            result["sourcePaths"],
            ["registry/ecosystem/authority-matrix.v1.json"],
        )

    def test_relation_lifecycle_comes_from_both_endpoints(self) -> None:
        all_rows = query(ROOT, "relations", "chronik")["result"]["relations"]
        active = query(ROOT, "relations", "chronik", active_only=True)["result"]
        self.assertTrue(all_rows)
        self.assertEqual(active["scope"], "active")
        nodes = json.loads((ROOT / "registry/ecosystem/nodes.json").read_text())["nodes"]
        states = {n["id"]: n["lifecycle"]["state"] for n in nodes}
        expected = []
        for row in all_rows:
            endpoints = {k: states[row["relation"][k]] for k in ("from", "to")}
            self.assertEqual(row["endpointLifecycle"], endpoints)
            if set(endpoints.values()) == {"active"}:
                expected.append(row)
        self.assertEqual(active["relations"], expected)
        self.assertLess(len(expected), len(all_rows))

    def test_active_scope_does_not_mask_a_missing_endpoint(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = self._copy_catalog(Path(directory))
            path = root / "registry/ecosystem/nodes.json"
            doc = json.loads(path.read_text())
            doc["nodes"] = [n for n in doc["nodes"] if n["id"] != "repo:plexer"]
            path.write_text(json.dumps(doc))
            out = query_safe(root, "relations", "chronik", active_only=True)
            self.assertEqual(out["status"], "degraded")
            self.assertEqual(out["error"]["code"], "inconsistent_catalog")

    def test_relations_preserve_source_bindings_and_add_optional_resilience(
        self,
    ) -> None:
        result = query(ROOT, "relations", "grabowski")
        relations = result["result"]["relations"]
        self.assertTrue(relations)
        self.assertTrue(
            all(
                item["sourceBinding"]["relation"]
                == {
                    "from": item["relation"]["from"],
                    "to": item["relation"]["to"],
                    "type": item["relation"]["type"],
                }
                for item in relations
            )
        )
        chronik = next(
            item
            for item in relations
            if item["relation"]["to"] == "repo:chronik"
        )
        self.assertEqual(
            chronik["resilience"]["coupling"], "asynchronous-durable"
        )
        self.assertEqual(chronik["resilience"]["failurePolicy"], "queue")
        self.assertEqual(
            chronik["resilience"]["recoveryModeRef"],
            "chronik-durable-outbox",
        )

    def test_failure_domain_query_returns_affected_systems_and_recovery_modes(
        self,
    ) -> None:
        result = query(ROOT, "failure-domain", "host:heim-pc")
        self.assertIn("repo:grabowski", result["result"]["systems"])
        self.assertIn(
            "grabowski-release-rollback", result["result"]["recoveryModes"]
        )

    def test_recovery_mode_query_preserves_epistemic_limits(self) -> None:
        result = query(
            ROOT, "recovery-mode", "grabowski-release-rollback"
        )
        self.assertEqual(
            result["result"]["independence"], "same-failure-domain"
        )
        self.assertIn(
            "automatic rollback authority",
            result["result"]["doesNotEstablish"],
        )

    def test_manifest_query_verifies_current_artifact_bytes(self) -> None:
        result = query(ROOT, "manifest")
        manifest = result["result"]["manifest"]
        checks = result["result"]["artifactChecks"]
        self.assertEqual(len(checks), manifest["artifactCount"])
        self.assertTrue(all(len(item["sha256"]) == 64 for item in checks))

    def test_missing_source_returns_typed_degraded_result(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = self._copy_catalog(Path(temporary))
            (
                root / "registry/ecosystem/resilience.v1.json"
            ).unlink()
            result = query_safe(root, "system", "grabowski")
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["error"]["code"], "source_missing")
        self.assertEqual(
            result["error"]["path"],
            "registry/ecosystem/resilience.v1.json",
        )

    def test_malformed_source_returns_typed_degraded_result(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = self._copy_catalog(Path(temporary))
            (root / "registry/ecosystem/nodes.json").write_text(
                "{", encoding="utf-8"
            )
            result = query_safe(root, "system", "grabowski")
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["error"]["code"], "source_malformed")

    def test_missing_source_binding_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = self._copy_catalog(Path(temporary))
            path = root / "registry/ecosystem/source-bindings.v1.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["systems"] = [
                item
                for item in payload["systems"]
                if item["system"] != "repo:grabowski"
            ]
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            result = query_safe(root, "system", "grabowski")
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["error"]["code"], "inconsistent_catalog")
        self.assertEqual(
            result["error"]["details"]["relationship"], "source binding"
        )

    def test_missing_truth_owner_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = self._copy_catalog(Path(temporary))
            path = root / "registry/ecosystem/nodes.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            grabowski = next(
                item
                for item in payload["nodes"]
                if item["id"] == "repo:grabowski"
            )
            grabowski["truthOwnership"].remove("agent_routing")
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            result = query_safe(root, "truth-owner", "agent_routing")
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["error"]["code"], "inconsistent_catalog")
        self.assertEqual(result["error"]["details"]["matchCount"], 0)

    def test_multiple_truth_owners_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = self._copy_catalog(Path(temporary))
            path = root / "registry/ecosystem/nodes.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            bureau = next(
                item for item in payload["nodes"] if item["id"] == "repo:bureau"
            )
            bureau["truthOwnership"].append("agent_routing")
            path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            result = query_safe(root, "truth-owner", "agent_routing")
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(result["error"]["code"], "inconsistent_catalog")
        self.assertEqual(
            result["error"]["details"]["domain"], "agent_routing"
        )

    def test_manifest_drift_returns_typed_degraded_result(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = self._copy_catalog(Path(temporary))
            path = root / "rendered/system-catalog.md"
            path.write_text(
                path.read_text(encoding="utf-8") + "\nchanged\n",
                encoding="utf-8",
            )
            result = query_safe(root, "manifest")
        self.assertEqual(result["status"], "degraded")
        self.assertEqual(
            result["error"]["code"], "artifact_manifest_stale"
        )
        self.assertTrue(result["error"]["details"]["mismatches"])

    def test_unknown_query_fails_with_machine_readable_error(self) -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "systemkatalog_query.py"),
                "system",
                "does-not-exist",
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 3)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["kind"], "system_catalog_query_error")
        self.assertEqual(payload["status"], "degraded")
        self.assertEqual(payload["error"]["code"], "query_not_unique")


if __name__ == "__main__":
    unittest.main()
