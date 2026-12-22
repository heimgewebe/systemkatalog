from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARCH_SHA = "1ad6f258b0d3634f338c72f7472ffd8ea4ec4042"
ARCH_PATH = "architecture/commonthing-os.md"
ARCH_URL = f"https://github.com/alexdermohr/commonthing/blob/{ARCH_SHA}/{ARCH_PATH}"


def load(relative: str):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


class WeltgewebeOsCatalogTests(unittest.TestCase):
    def test_roles_truths_and_boundaries_are_explicit(self) -> None:
        nodes = {item["id"]: item for item in load("registry/ecosystem/nodes.json")["nodes"]}
        required = {
            "repo:commonthing",
            "concept:weltgewebe-os",
            "concept:gewebezelle",
            "concept:weltgewebe-platform-target",
            "concept:weltgewebe-federation-planes",
            "concept:gewebezelle-betreiberrolle",
        }
        self.assertTrue(required <= set(nodes))
        self.assertEqual(nodes["repo:commonthing"]["entrypoints"]["targetArchitecture"], ARCH_URL)
        self.assertEqual(nodes["concept:weltgewebe-os"]["name"], "commonThing OS")
        for node_id in required - {"repo:commonthing"}:
            self.assertEqual(nodes[node_id]["entrypoints"]["architecture"], ARCH_URL)
        self.assertEqual(
            next(item for item in load("registry/ecosystem/component-admissions.v1.json")["admissions"]
                 if item["componentId"] == "repo:commonthing")["source"]["ref"], ARCH_URL
        )
        self.assertEqual(nodes["repo:commonthing"]["truthOwnership"], ["weltgewebe_target_architecture"])
        self.assertEqual(nodes["concept:gewebezelle"]["truthOwnership"], ["weltgewebe_cell_domain_truth"])
        platform = nodes["concept:weltgewebe-platform-target"]
        self.assertEqual(platform["lifecycle"]["state"], "transition")
        self.assertIn("claiming that Kubernetes production operation is already proven", platform["notResponsibleFor"])
        federation = nodes["concept:weltgewebe-federation-planes"]
        self.assertIn("claims that public cell federation is already operational", federation["notResponsibleFor"])

        required_roles = {
            "commonThing": "repo:commonthing",
            "Grabowski": "repo:grabowski",
            "Bureau": "repo:bureau",
            "Chronik": "repo:chronik",
            "Leitstand": "repo:leitstand",
            "Schauwerk": "repo:schauwerk",
            "Commonworld": "repo:commonworld",
            "RepoGround": "repo:repoground",
            "Konvergenzregelkreis": "repo:konvergenzregelkreis",
        }
        self.assertEqual(len(required_roles), len(set(required_roles.values())))
        for role, node_id in required_roles.items():
            with self.subTest(role=role):
                self.assertIn(node_id, nodes)
                self.assertTrue(nodes[node_id]["purpose"].strip())
                self.assertTrue(nodes[node_id]["notResponsibleFor"])
                self.assertTrue(nodes[node_id]["entrypoints"])

        repoground = nodes["repo:repoground"]
        self.assertEqual(repoground["type"], "repository")
        self.assertEqual(repoground["lifecycle"]["state"], "active")
        self.assertEqual(repoground["truthOwnership"], ["repository_context_citations"])
        self.assertIn(
            "parallel product identities or active aliases for superseded names",
            repoground["notResponsibleFor"],
        )
        former_name_nodes = [
            node_id
            for node_id, node in nodes.items()
            if any(term in f"{node_id} {node['name']}".lower() for term in ("lenskit", "rlens"))
        ]
        self.assertEqual(former_name_nodes, [])

    def test_authority_and_relations_do_not_create_shadow_status(self) -> None:
        authorities = {item["domain"]: item for item in load("registry/ecosystem/authority-matrix.v1.json")["authorities"]}
        self.assertEqual(authorities["weltgewebe_target_architecture"]["owner"], "weltgewebe")
        self.assertEqual(authorities["weltgewebe_cell_domain_truth"]["owner"], "gewebezelle")
        edges = {(e["from"], e["to"], e["type"]): e for e in load("registry/ecosystem/edges.json")["edges"]}
        self.assertIn(("repo:commonthing", "concept:weltgewebe-os", "provides"), edges)
        self.assertIn(("repo:grabowski", "concept:weltgewebe-platform-target", "operates_on"), edges)
        self.assertEqual(edges[("concept:gewebezelle", "concept:weltgewebe-federation-planes", "operates_on")]["stability"], "bounded")
        self.assertNotIn(("repo:repoground", "concept:lenskit-legacy-role", "scope_boundary"), edges)
        rendered = json.dumps([load("registry/ecosystem/nodes.json"), load("registry/ecosystem/authority-matrix.v1.json")]).lower()
        for forbidden in ("runtimehealth", "taskstatus", "mergeable", "clusterhealth"):
            self.assertNotIn(forbidden, rendered)


if __name__ == "__main__":
    unittest.main()
