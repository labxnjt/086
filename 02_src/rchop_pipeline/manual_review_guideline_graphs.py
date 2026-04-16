from __future__ import annotations

import json
import re
from collections import Counter, OrderedDict, defaultdict
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GUIDELINE = ROOT / "01_data" / "parsed" / "guidelines"
OUT = ROOT / "03_runs" / "community_guideline_rchop" / "manual_review" / "graphs_json"


def slug(s: str) -> str:
    s = s.lower().replace("+", " plus ").replace("/", " ").replace("&", " and ")
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", s)).strip("_")


def cid(t: str, name: str) -> str:
    return "regimen:r_chop" if t == "regimen" and name == "R-CHOP" else f"{t}:{slug(name)}"


def rel(subj, pred, obj, st, ot, mode, variants, evs, conf="high"):
    return {
        "subject": subj,
        "predicate": pred,
        "object": obj,
        "subject_type": st,
        "object_type": ot,
        "evidence_mode": mode,
        "regimen_variant_raw": variants,
        "source_evidence": [
            {"page_numbers": pages, "section_title": sec, "excerpt": ex} for pages, sec, ex in evs
        ],
        "confidence_level": conf,
    }


elderly_table = [
    "fever",
    "infection",
    "mucositis",
    "liver toxicity",
    "cardiac toxicity",
    "neurologic toxicity",
    "renal toxicity",
    "lung toxicity",
    "nausea or vomiting",
    "constipation",
    "alopecia",
]

phase_common = ["alopecia", "asthenia", "nausea"]
phase_table4 = ["neutropenia", "leukopenia", "thrombocytopenia", "anemia"]
phase_table5 = [
    "sepsis",
    "dehydration",
    "allergic reaction",
    "anaphylaxis",
    "intestinal perforation",
    "bowel obstruction",
]


SPECS = [
    {
        "name": "guideline_elderly-dlbcl-chop-plus-rituximab",
        "source_file": str(
            GUIDELINE
            / "chop chemotherapy plus rituximab compared with chop alone in elderly patients with diffuse large-b-cell lymphoma"
            / "full.md"
        ),
        "regimen_aliases": ["R-CHOP", "CHOP plus rituximab", "CHOP-plus-rituximab"],
        "lymphoma_aliases": {
            "Diffuse large B-cell lymphoma": ["Diffuse large-B-cell lymphoma", "DLBCL"]
        },
        "side_effect_aliases": {
            "cardiac toxicity": ["cardiac events"],
            "head and neck mucosal congestion": ["congestion of the head and neck mucosa"],
        },
        "relationships": [
            rel(
                "Diffuse large B-cell lymphoma",
                "治疗方案",
                "R-CHOP",
                "lymphoma_type",
                "regimen",
                "manual_review",
                ["CHOP plus rituximab", "CHOP chemotherapy plus rituximab"],
                [([1, 2], "ABSTRACT || METHODS", "Elderly diffuse large-B-cell lymphoma patients were randomized to CHOP alone or CHOP plus rituximab.")],
            ),
            *[
                rel(
                    "R-CHOP",
                    "出现副作用",
                    obj,
                    "regimen",
                    "side_effect",
                    "manual_table_review",
                    ["CHOP plus rituximab"],
                    [([5], "Adverse Effects || Table 4", f"Table 4 lists {obj} in the CHOP plus rituximab arm.")],
                )
                for obj in elderly_table
            ],
            rel("R-CHOP", "出现副作用", "respiratory symptoms", "regimen", "side_effect", "manual_review", ["CHOP plus rituximab"], [([5], "Adverse Effects", "Infusion-related grade 3 or 4 events included respiratory symptoms with or without bronchospasm.")]),
            rel("R-CHOP", "出现副作用", "chills", "regimen", "side_effect", "manual_review", ["CHOP plus rituximab"], [([2, 5], "Treatment || Adverse Effects", "The infusion was interrupted for chills and later adverse-effects text also lists chills among infusion-related events.")]),
            rel("R-CHOP", "出现副作用", "hypotension", "regimen", "side_effect", "manual_review", ["CHOP plus rituximab"], [([2, 5], "Treatment || Adverse Effects", "The infusion was interrupted for hypotension and hypotension is also listed among infusion-related events.")]),
            rel("R-CHOP", "出现副作用", "edema", "regimen", "side_effect", "manual_review", ["CHOP plus rituximab"], [([2], "Treatment", "The rituximab infusion was interrupted in the event of edema.")], "medium"),
            rel("R-CHOP", "出现副作用", "head and neck mucosal congestion", "regimen", "side_effect", "manual_review", ["CHOP plus rituximab"], [([2], "Treatment", "The rituximab infusion was interrupted in the event of congestion of the head and neck mucosa.")], "medium"),
            rel("R-CHOP", "出现副作用", "neutropenia", "regimen", "side_effect", "manual_review", ["CHOP plus rituximab"], [([2, 6], "Treatment || Adverse Effects", "Dose adjustments were defined for grade 4 neutropenia and later safety text states neutropenia occurred during treatment.")]),
            rel("R-CHOP", "出现副作用", "febrile neutropenia", "regimen", "side_effect", "manual_review", ["CHOP plus rituximab"], [([2], "Treatment", "Patients with grade 4 neutropenia or febrile neutropenia were given growth factor support.")]),
            rel("R-CHOP", "出现副作用", "thrombocytopenia", "regimen", "side_effect", "manual_review", ["CHOP plus rituximab"], [([2], "Treatment", "Dose reductions were specified for grade 3 or 4 thrombocytopenia.")]),
            rel("R-CHOP", "出现副作用", "anemia", "regimen", "side_effect", "manual_review", ["CHOP plus rituximab"], [([6], "Adverse Effects", "During treatment, grade 3 or 4 anemia was reported in the CHOP plus rituximab group.")]),
            rel("R-CHOP", "出现副作用", "herpes zoster", "regimen", "side_effect", "manual_review", ["CHOP plus rituximab"], [([6], "Adverse Effects", "The study notes more cases of herpes zoster after treatment in patients receiving CHOP plus rituximab.")], "medium"),
        ],
    },
    {
        "name": "guideline_nhl-diffuse-patient",
        "source_file": str(GUIDELINE / "nhl-diffuse-patient" / "full.md"),
        "regimen_aliases": ["R-CHOP", "RCHOP", "RCHOP-14", "RCHOP-21"],
        "lymphoma_aliases": {
            "Diffuse large B-cell lymphoma": ["DLBCL"],
            "Primary mediastinal large B-cell lymphoma": ["PMBL"],
            "HGBL with MYC and BCL2": ["High-grade B-cell lymphoma with MYC and BCL2"],
            "HGBL, not otherwise specified": ["HGBL-NOS"],
            "Mediastinal gray zone lymphoma": ["MGZL", "Mediastinal gray zone lymphomas"],
            "Primary cutaneous DLBCL, leg type": ["PC-DLBCL, leg type"],
        },
        "side_effect_aliases": {},
        "relationships": [
            rel("Diffuse large B-cell lymphoma", "治疗方案", "R-CHOP", "lymphoma_type", "regimen", "manual_review", ["RCHOP"], [([46, 47, 48, 49, 50], "Stages 1 and 2 non-bulky || Stages 1 and 2 bulky || Stages 3 and 4", "The patient guide lists RCHOP as first-line chemoimmunotherapy for limited-stage and advanced DLBCL.")]),
            rel("Primary mediastinal large B-cell lymphoma", "治疗方案", "R-CHOP", "lymphoma_type", "regimen", "manual_review", ["RCHOP-14", "RCHOP-21"], [([63], "Primary mediastinal large B-cell lymphomas || Treatment", "The guide lists 4 to 6 cycles of RCHOP-14 and 6 cycles of RCHOP-21 as treatment options for primary mediastinal large B-cell lymphoma.")]),
            rel("HGBL with MYC and BCL2", "治疗方案", "R-CHOP", "lymphoma_type", "regimen", "manual_review", ["RCHOP"], [([67], "HGBL with MYC and BCL2", "The guide includes RCHOP among the listed treatment options for HGBL with MYC and BCL2.")]),
            rel("HGBL, not otherwise specified", "治疗方案", "R-CHOP", "lymphoma_type", "regimen", "manual_review", ["RCHOP"], [([68], "HGBL, not otherwise specified", "The guide lists RCHOP as one of the treatment options for HGBL, not otherwise specified.")]),
            rel("Mediastinal gray zone lymphoma", "治疗方案", "R-CHOP", "lymphoma_type", "regimen", "manual_review", ["RCHOP"], [([72, 73], "Systemic therapy options: Mediastinal gray zone lymphomas", "The systemic therapy options table for mediastinal gray zone lymphoma lists RCHOP as a preferred option.")]),
            rel("Primary cutaneous DLBCL, leg type", "治疗方案", "R-CHOP", "lymphoma_type", "regimen", "manual_review", ["RCHOP"], [([77], "Primary cutaneous DLBCL, leg type || Solitary or regional disease", "For skin-only disease in primary cutaneous DLBCL, leg type, the guide states that first-line therapy is initially treated with RCHOP and ISRT may be added.")]),
        ],
    },
    {
        "name": "guideline_phase-ii-rituximab-chop-aggressive-nhl",
        "source_file": str(GUIDELINE / "phase-ii-rituximab-chop-aggressive-nhl" / "full.md"),
        "regimen_aliases": ["R-CHOP", "Rituxan plus CHOP", "Rituximab in Combination With CHOP Chemotherapy"],
        "lymphoma_aliases": {
            "Aggressive B-cell non-Hodgkin's lymphoma": ["aggressive non-Hodgkin's lymphoma", "advanced aggressive B-cell NHL", "aggressive B-cell lymphoma"]
        },
        "side_effect_aliases": {"bowel obstruction": ["obstruction intestine"]},
        "relationships": [
            rel("Aggressive B-cell non-Hodgkin's lymphoma", "治疗方案", "R-CHOP", "lymphoma_type", "regimen", "manual_review", ["Rituxan plus CHOP", "Rituximab in Combination With CHOP Chemotherapy"], [([391, 392], "Purpose || Patients and Methods", "The phase II study evaluates rituximab plus CHOP in previously untreated aggressive non-Hodgkin's lymphoma and advanced aggressive B-cell NHL.")]),
            rel("R-CHOP", "出现副作用", "fever", "regimen", "side_effect", "manual_review", ["Rituxan plus CHOP"], [([394], "Adverse Events", "Fever is listed among the most frequent adverse events and also among infusion-related events.")]),
            rel("R-CHOP", "出现副作用", "chills", "regimen", "side_effect", "manual_review", ["Rituxan plus CHOP"], [([392, 394], "Results || Adverse Events", "Chills are listed as frequent Rituxan-related infusion events.")]),
            *[
                rel("R-CHOP", "出现副作用", obj, "regimen", "side_effect", "manual_review", ["Rituxan plus CHOP"], [([394], "Adverse Events", f"{obj} is listed among the most frequent adverse events in the trial.")])
                for obj in phase_common
            ],
            *[
                rel("R-CHOP", "出现副作用", obj, "regimen", "side_effect", "manual_review", ["Rituxan plus CHOP"], [([394], "Adverse Events || Table 4", f"Table 4 reports {obj} in the combination arm.")])
                for obj in phase_table4
            ],
            *[
                rel("R-CHOP", "出现副作用", obj, "regimen", "side_effect", "manual_review", ["Rituxan plus CHOP"], [([394], "Adverse Events || Table 5", f"Table 5 reports {obj} during the study.")])
                for obj in phase_table5
            ],
        ],
    },
]


def build_graph(spec):
    rs = deepcopy(spec["relationships"])
    chunks = OrderedDict()
    for r in rs:
        r["subject_concept_id"] = cid(r["subject_type"], r["subject"])
        r["object_concept_id"] = cid(r["object_type"], r["object"])
        r["source_chunk_ids"], pages = [], []
        for ev in r["source_evidence"]:
            key = (tuple(ev["page_numbers"]), ev["section_title"], ev["excerpt"])
            if key not in chunks:
                chunks[key] = {
                    "chunk_id": f"manual_chunk_{len(chunks) + 1:04d}",
                    "page_numbers": list(ev["page_numbers"]),
                    "section_title": ev["section_title"],
                    "candidate_reasons": ["manual_review"],
                    "source_block_types": ["manual_review"],
                    "focus_terms_detected": ["R-CHOP"],
                    "relations_count": 0,
                    "dropped_relations_count": 0,
                }
            ev["chunk_id"] = chunks[key]["chunk_id"]
            chunks[key]["relations_count"] += 1
            r["source_chunk_ids"].append(ev["chunk_id"])
            pages += ev["page_numbers"]
        r["source_pages"] = sorted(set(pages))
        r["mentions_count"] = len(r["source_evidence"])
        r["distinct_sections_count"] = len({e["section_title"] for e in r["source_evidence"]})

    et = {"R-CHOP": "regimen"}
    cem = {"regimen": {"R-CHOP": {"canonical_entity": "R-CHOP", "concept_id": "regimen:r_chop"}}, "lymphoma_type": {}, "side_effect": {}}
    aliases = {"regimen": {"R-CHOP": sorted(set(spec.get("regimen_aliases", ["R-CHOP"])))}, "lymphoma_type": defaultdict(list), "side_effect": defaultdict(list)}
    extra = {"lymphoma_type": spec.get("lymphoma_aliases", {}), "side_effect": spec.get("side_effect_aliases", {})}

    for r in rs:
        for n, t, k in ((r["subject"], r["subject_type"], r["subject_concept_id"]), (r["object"], r["object_type"], r["object_concept_id"])):
            et[n] = t
            if t != "regimen":
                cem[t][n] = {"canonical_entity": n, "concept_id": k}
                aliases[t][n] += [n] + extra[t].get(n, [])

    for t in ("lymphoma_type", "side_effect"):
        aliases[t] = {k: sorted(set(v)) for k, v in aliases[t].items()}

    le = sorted(n for n, t in et.items() if t == "lymphoma_type")
    se = sorted(n for n, t in et.items() if t == "side_effect")
    em = Counter(r["evidence_mode"] for r in rs)
    ents = sorted(et.keys())
    return {
        "focus_mode": "guideline_rchop",
        "focus_center": "R-CHOP",
        "source_file": spec["source_file"],
        "curation_mode": "manual_review",
        "relationships": rs,
        "entity_type_map": et,
        "canonical_entity_map": cem,
        "entity_alias_clusters": aliases,
        "lymphoma_entities": le,
        "side_effect_entities": se,
        "entities": ents,
        "edges_types": sorted({r["predicate"] for r in rs}),
        "source_chunks": list(chunks.values()),
        "dropped_relations_audit": {"total_dropped_relations": 0, "reason_stats": {}},
        "evidence_mode_stats": dict(em),
        "source_relation_evidence_mode_stats": dict(em),
        "entity_dedup_audit": {
            "regimen": {"input_local_nodes": 1, "concept_anchored_nodes": 1, "semhash_enabled": False, "semantic_dedup_enabled": False, "llm_dedup_enabled": False, "final_nodes": 1},
            "lymphoma_type": {"input_local_nodes": len(le), "concept_anchored_nodes": len(le), "semhash_enabled": False, "semantic_dedup_enabled": False, "llm_dedup_enabled": False, "final_nodes": len(le)},
            "side_effect": {"input_local_nodes": len(se), "concept_anchored_nodes": len(se), "semhash_enabled": False, "semantic_dedup_enabled": False, "llm_dedup_enabled": False, "final_nodes": len(se)},
        },
        "stats": {
            "total_source_chunks": len(chunks),
            "source_chunks_with_relations": len(chunks),
            "total_chunk_relations": len(rs),
            "local_duplicate_relations_within_chunk": 0,
            "final_entities_count": len(ents),
            "final_relationships_count": len(rs),
            "lymphoma_entities_count": len(le),
            "side_effect_entities_count": len(se),
            "semantic_dedup_requested": False,
            "llm_dedup_mode": "manual_review",
        },
    }


def merge_graphs(graphs):
    rels, chunks, modes = OrderedDict(), OrderedDict(), Counter()
    et = {}
    cem = {"regimen": {"R-CHOP": {"canonical_entity": "R-CHOP", "concept_id": "regimen:r_chop"}}, "lymphoma_type": {}, "side_effect": {}}
    aliases = {"regimen": {"R-CHOP": []}, "lymphoma_type": defaultdict(set), "side_effect": defaultdict(set)}
    for g in graphs:
        aliases["regimen"]["R-CHOP"] += g["entity_alias_clusters"]["regimen"]["R-CHOP"]
        et.update(g["entity_type_map"])
        for t in ("lymphoma_type", "side_effect"):
            cem[t].update(g["canonical_entity_map"][t])
            for k, v in g["entity_alias_clusters"][t].items():
                aliases[t][k].update(v)
        for c in g["source_chunks"]:
            chunks[(tuple(c["page_numbers"]), c["section_title"])] = c
        for r in g["relationships"]:
            k = (r["subject"], r["predicate"], r["object"], r["subject_type"], r["object_type"])
            modes[r["evidence_mode"]] += 1
            if k not in rels:
                rels[k] = deepcopy(r)
            else:
                rels[k]["source_evidence"] += deepcopy(r["source_evidence"])
                rels[k]["regimen_variant_raw"] = sorted(set(rels[k]["regimen_variant_raw"] + r["regimen_variant_raw"]))
                rels[k]["source_chunk_ids"] = sorted(set(rels[k]["source_chunk_ids"] + r["source_chunk_ids"]))
                rels[k]["source_pages"] = sorted(set(rels[k]["source_pages"] + r["source_pages"]))
                rels[k]["mentions_count"] = len(rels[k]["source_evidence"])
                rels[k]["distinct_sections_count"] = len({e["section_title"] for e in rels[k]["source_evidence"]})
    le = sorted(n for n, t in et.items() if t == "lymphoma_type")
    se = sorted(n for n, t in et.items() if t == "side_effect")
    ents = sorted(et.keys())
    return {
        "focus_mode": "guideline_rchop",
        "focus_center": "R-CHOP",
        "source_file": [g["source_file"] for g in graphs],
        "curation_mode": "manual_review_merged",
        "relationships": list(rels.values()),
        "entity_type_map": et,
        "canonical_entity_map": cem,
        "entity_alias_clusters": {
            "regimen": {"R-CHOP": sorted(set(aliases["regimen"]["R-CHOP"]))},
            "lymphoma_type": {k: sorted(v) for k, v in aliases["lymphoma_type"].items()},
            "side_effect": {k: sorted(v) for k, v in aliases["side_effect"].items()},
        },
        "lymphoma_entities": le,
        "side_effect_entities": se,
        "entities": ents,
        "edges_types": sorted({r["predicate"] for r in rels.values()}),
        "source_chunks": list(chunks.values()),
        "dropped_relations_audit": {"total_dropped_relations": 0, "reason_stats": {}},
        "evidence_mode_stats": dict(modes),
        "source_relation_evidence_mode_stats": dict(modes),
        "entity_dedup_audit": {
            "regimen": {"input_local_nodes": 1, "concept_anchored_nodes": 1, "semhash_enabled": False, "semantic_dedup_enabled": False, "llm_dedup_enabled": False, "final_nodes": 1},
            "lymphoma_type": {"input_local_nodes": len(le), "concept_anchored_nodes": len(le), "semhash_enabled": False, "semantic_dedup_enabled": False, "llm_dedup_enabled": False, "final_nodes": len(le)},
            "side_effect": {"input_local_nodes": len(se), "concept_anchored_nodes": len(se), "semhash_enabled": False, "semantic_dedup_enabled": False, "llm_dedup_enabled": False, "final_nodes": len(se)},
        },
        "stats": {
            "total_source_chunks": len(chunks),
            "source_chunks_with_relations": len(chunks),
            "total_chunk_relations": len(rels),
            "local_duplicate_relations_within_chunk": 0,
            "final_entities_count": len(ents),
            "final_relationships_count": len(rels),
            "lymphoma_entities_count": len(le),
            "side_effect_entities_count": len(se),
            "semantic_dedup_requested": False,
            "llm_dedup_mode": "manual_review",
        },
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    graphs = []
    for s in SPECS:
        g = build_graph(s)
        graphs.append(g)
        (OUT / f"{s['name']}_rchop_graph.manual_review.json").write_text(json.dumps(g, ensure_ascii=False, indent=2), encoding="utf-8")
    merged = merge_graphs(graphs)
    (OUT / "guideline_rchop_graph.manual_review.merged.json").write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({Path(s["source_file"]).parent.name: g["stats"] for s, g in zip(SPECS, graphs)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
