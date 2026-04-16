import importlib.util
import sys
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "06_build_guideline_global_graph.py"
SPEC = importlib.util.spec_from_file_location("guideline_global_graph", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)

RCHOP_CANONICAL = MODULE.RCHOP_CANONICAL
_dedupe_chunk_relations = MODULE._dedupe_chunk_relations
deduplicate_entity_nodes = MODULE.deduplicate_entity_nodes


class GuidelineGlobalGraphTests(unittest.TestCase):
    def test_dedupe_chunk_relations_removes_exact_duplicates(self):
        relations = [
            {
                "subject": "DLBCL",
                "predicate": "治疗方案",
                "object": "R-CHOP",
                "subject_type": "lymphoma_type",
                "object_type": "regimen",
                "evidence_mode": "exact_rchop",
                "source_evidence": {"chunk_id": "a", "excerpt": "DLBCL ... R-CHOP"},
            },
            {
                "subject": "DLBCL",
                "predicate": "治疗方案",
                "object": "R-CHOP",
                "subject_type": "lymphoma_type",
                "object_type": "regimen",
                "evidence_mode": "exact_rchop",
                "source_evidence": {"chunk_id": "a", "excerpt": "DLBCL ... R-CHOP"},
            },
        ]

        deduped, duplicate_count = _dedupe_chunk_relations(relations)

        self.assertEqual(len(deduped), 1)
        self.assertEqual(duplicate_count, 1)

    def test_regimen_nodes_collapse_to_rchop(self):
        result = deduplicate_entity_nodes(
            ["RCHOP", "R-CHOP", "R-CHOP-21"],
            "regimen",
            semantic_dedup=False,
            llm_mode="off",
        )

        self.assertTrue(result.alias_map)
        self.assertEqual(set(result.alias_map.values()), {RCHOP_CANONICAL})
        self.assertEqual(result.stats["final_nodes"], 1)

    def test_lymphoma_broad_and_specific_nodes_are_not_merged(self):
        result = deduplicate_entity_nodes(
            ["FL", "FL3B"],
            "lymphoma_type",
            semantic_dedup=False,
            llm_mode="off",
        )

        self.assertEqual(len(set(result.alias_map.values())), 2)

    def test_side_effect_broad_and_specific_nodes_are_not_merged(self):
        result = deduplicate_entity_nodes(
            ["infection", "fungal infection", "neutropenia", "febrile neutropenia"],
            "side_effect",
            semantic_dedup=False,
            llm_mode="off",
        )

        self.assertEqual(len(set(result.alias_map.values())), 4)


if __name__ == "__main__":
    unittest.main()
