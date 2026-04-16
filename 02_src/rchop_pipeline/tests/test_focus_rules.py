import unittest

from rchop_pipeline.focus_rules import (
    CANONICAL_PREDICATES,
    RCHOP_CANONICAL,
    build_focus_context,
    detect_focus_terms,
    is_rchop_focus_relation,
    is_valid_side_effect_entity,
    normalize_focus_entity,
    normalize_focus_predicate,
    select_focus_segments,
)


class FocusRulesTests(unittest.TestCase):
    def test_predicates_only_keep_question_scope(self):
        self.assertEqual(CANONICAL_PREDICATES, ("治疗方案", "出现副作用"))

    def test_detect_focus_terms_from_title_and_body(self):
        terms = detect_focus_terms(
            title="Rchop还是DA-R-epoch？",
            text="家属想了解这个方案副作用大不大。",
        )
        self.assertEqual(terms, [RCHOP_CANONICAL])

    def test_normalize_focus_entity_unifies_rchop_variants(self):
        self.assertEqual(normalize_focus_entity("RCHOP化疗"), RCHOP_CANONICAL)
        self.assertEqual(normalize_focus_entity("4R-CHOP"), RCHOP_CANONICAL)
        self.assertEqual(normalize_focus_entity("R-CHOP方案"), RCHOP_CANONICAL)

    def test_normalize_focus_predicate_maps_to_canonical_set(self):
        self.assertEqual(normalize_focus_predicate("初治方式"), "治疗方案")
        self.assertEqual(normalize_focus_predicate("不良反应"), "出现副作用")

    def test_keep_disease_to_rchop_treatment_relation(self):
        self.assertTrue(
            is_rchop_focus_relation("弥漫大B细胞淋巴瘤", "初治方式", "RCHOP治疗")
        )

    def test_keep_rchop_to_side_effect_relation(self):
        self.assertTrue(
            is_rchop_focus_relation("R-CHOP方案", "不良反应", "脱发")
        )

    def test_drop_non_question_scope_relation(self):
        self.assertFalse(
            is_rchop_focus_relation("R-CHOP", "疗效结果", "CR")
        )

    def test_drop_invalid_side_effect_entities(self):
        self.assertFalse(is_valid_side_effect_entity("TP53变异"))
        self.assertFalse(is_valid_side_effect_entity("非霍奇金淋巴瘤"))
        self.assertTrue(is_valid_side_effect_entity("脱发"))

    def test_build_focus_context_mentions_title_alias_and_scope(self):
        context = build_focus_context(
            title="霍奇金转弥漫大B，目前上rchop",
            text="第二疗后开始恶心脱发，想问是不是方案副作用。",
        )
        self.assertIn("R-CHOP", context)
        self.assertIn("霍奇金转弥漫大B", context)
        self.assertIn("淋巴瘤类型", context)

    def test_select_focus_segments_keeps_alias_neighbors(self):
        segments = ["确诊弥漫大B", "今天上R-CHOP", "开始恶心脱发", "下周复查"]
        self.assertEqual(
            select_focus_segments(segments),
            ["确诊弥漫大B", "今天上R-CHOP", "开始恶心脱发"],
        )


if __name__ == "__main__":
    unittest.main()
