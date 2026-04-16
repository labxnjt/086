import unittest

from rchop_pipeline.focus_graph import (
    build_entity_type_map,
    build_focus_entity_groups,
    build_focus_export,
    filter_focus_relationships,
)


class FocusGraphTests(unittest.TestCase):
    def test_filter_focus_relationships_normalizes_and_drops_noise(self):
        relationships = [
            {"subject": "弥漫大B细胞淋巴瘤", "predicate": "初治方式", "object": "RCHOP治疗"},
            {"subject": "R-CHOP方案", "predicate": "不良反应", "object": "脱发"},
            {"subject": "R-CHOP", "predicate": "疗效结果", "object": "CR"},
        ]

        filtered = filter_focus_relationships(relationships)

        self.assertEqual(
            filtered,
            [
                {"subject": "弥漫大B细胞淋巴瘤", "predicate": "治疗方案", "object": "R-CHOP"},
                {"subject": "R-CHOP", "predicate": "出现副作用", "object": "脱发"},
            ],
        )

    def test_build_focus_entity_groups_from_filtered_relationships(self):
        relationships = [
            {"subject": "弥漫大B细胞淋巴瘤", "predicate": "治疗方案", "object": "R-CHOP"},
            {"subject": "R-CHOP", "predicate": "出现副作用", "object": "脱发"},
            {"subject": "R-CHOP", "predicate": "出现副作用", "object": "乏力"},
        ]

        groups = build_focus_entity_groups(relationships)

        self.assertEqual(groups["lymphoma_entities"], ["弥漫大B细胞淋巴瘤"])
        self.assertEqual(groups["side_effect_entities"], ["乏力", "脱发"])

    def test_build_entity_type_map_labels_graph_nodes(self):
        entity_type_map = build_entity_type_map(
            {
                "lymphoma_entities": ["弥漫大B细胞淋巴瘤"],
                "side_effect_entities": ["脱发"],
            }
        )

        self.assertEqual(entity_type_map["R-CHOP"], "regimen")
        self.assertEqual(entity_type_map["弥漫大B细胞淋巴瘤"], "lymphoma_type")
        self.assertEqual(entity_type_map["脱发"], "side_effect")

    def test_build_focus_export_merges_normalized_relationships(self):
        relationships = [
            {
                "subject": "弥漫大B细胞淋巴瘤",
                "predicate": "初治方式",
                "object": "RCHOP治疗",
                "source_posts": [{"task_id": "post_1", "title": "一疗方案"}],
                "mentions_count": 1,
                "distinct_authors_count": 1,
                "confidence_level": "low",
            },
            {
                "subject": "弥漫大B细胞淋巴瘤",
                "predicate": "治疗方案",
                "object": "R-CHOP方案",
                "source_posts": [{"task_id": "post_2", "title": "二疗方案"}],
                "mentions_count": 1,
                "distinct_authors_count": 1,
                "confidence_level": "low",
            },
            {
                "subject": "R-CHOP方案",
                "predicate": "不良反应",
                "object": "脱发",
                "source_posts": [{"task_id": "post_3", "title": "副作用讨论"}],
                "mentions_count": 1,
                "distinct_authors_count": 1,
                "confidence_level": "low",
            },
        ]

        exported = build_focus_export(relationships)

        self.assertEqual(exported["focus_center"], "R-CHOP")
        self.assertEqual(exported["lymphoma_entities"], ["弥漫大B细胞淋巴瘤"])
        self.assertEqual(exported["side_effect_entities"], ["脱发"])
        self.assertEqual(exported["entity_type_map"]["R-CHOP"], "regimen")
        self.assertEqual(len(exported["relationships"]), 2)
        self.assertEqual(exported["relationships"][0]["mentions_count"], 2)


if __name__ == "__main__":
    unittest.main()
