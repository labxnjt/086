import hashlib
import json
import logging
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
SRC_DIR = BASE_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from shared.project_paths import COMMUNITY_BATCHES_DIR, COMMUNITY_CSV_PATH, ensure_dir

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


def _clean_text(raw_text: str) -> str:
    """轻量清洗，尽量去噪但不破坏医学语义。"""
    text = str(raw_text or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n[>＞].*", "", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"([。！？；,.!?;])\1{2,}", r"\1\1", text)
    return text.strip()


def _split_segments(text: str, max_segment_chars: int = 280) -> List[str]:
    """将长文本切成句段，为后续抽取提供更稳的上下文单位。"""
    if not text:
        return []

    units = [s.strip() for s in re.split(r"(?<=[。！？!?；;\n])", text) if s.strip()]
    segments: List[str] = []

    for unit in units:
        if len(unit) <= max_segment_chars:
            segments.append(unit)
            continue

        # 单句过长时，按逗号和顿号二次切分。
        sub_units = [x.strip() for x in re.split(r"(?<=[，、,])", unit) if x.strip()]
        buffer = ""
        for sub in sub_units:
            if len(buffer) + len(sub) <= max_segment_chars:
                buffer += sub
            else:
                if buffer:
                    segments.append(buffer)
                if len(sub) <= max_segment_chars:
                    buffer = sub
                else:
                    # 仍过长时按字符硬切，避免后续模型输入过长。
                    for i in range(0, len(sub), max_segment_chars):
                        segments.append(sub[i:i + max_segment_chars])
                    buffer = ""
        if buffer:
            segments.append(buffer)

    return segments


def _quality_tag(text: str, segments: List[str]) -> str:
    if len(text) < 40:
        return "very_short"
    if len(segments) <= 1 and len(text) < 100:
        return "low_density"
    return "normal"


def _build_record(row_idx: int, row: Dict[Any, Any], min_text_length: int) -> Optional[Dict]:
    raw_content = row.get("Thread Content", "")
    content = _clean_text(raw_content)
    if not content or len(content) < min_text_length:
        return None

    url = str(row.get("Thread URL", "")).strip()
    title = str(row.get("Thread Title", "")).strip()
    author = str(row.get("Author Name", "")).strip()
    post_time = str(row.get("Time", "")).strip()

    segments = _split_segments(content)
    record_id_seed = f"{url}|{title}|{content}"
    record_id = hashlib.sha1(record_id_seed.encode("utf-8")).hexdigest()[:16]

    return {
        "task_id": f"post_{row_idx}",
        "record_id": record_id,
        "text": content,
        "text_segments": segments,
        "text_length": len(content),
        "metadata": {
            "url": url or None,
            "title": title or None,
            "author": author or None,
            "time": post_time or None,
            "source_row_idx": row_idx,
            "quality_tag": _quality_tag(content, segments),
        },
    }


def _chunk_records(
    records: List[Dict],
    batch_size: int,
    max_chars_per_batch: int,
) -> List[List[Dict]]:
    """
    双阈值分批：按记录条数 + 总字符量。
    这样可减少后续并发抽取阶段的 API 流量峰值。
    """
    batches: List[List[Dict]] = []
    current_batch: List[Dict] = []
    current_chars = 0

    for rec in records:
        rec_chars = rec.get("text_length", len(rec.get("text", "")))

        if current_batch and (
            len(current_batch) >= batch_size or current_chars + rec_chars > max_chars_per_batch
        ):
            batches.append(current_batch)
            current_batch = []
            current_chars = 0

        current_batch.append(rec)
        current_chars += rec_chars

    if current_batch:
        batches.append(current_batch)

    return batches


def split_csv_to_batches(
    csv_path: str,
    output_dir: str,
    batch_size: int = 300,
    max_chars_per_batch: int = 120_000,
    min_text_length: int = 20,
    max_workers: Optional[int] = None,
):
    """将帖子 CSV 切分为面向知识图谱抽取的 JSONL 批文件。"""
    Path(output_dir).mkdir(parents=True, exist_ok=True)

    logger.info(f"正在读取 CSV 文件: {csv_path}")
    df = pd.read_csv(csv_path, keep_default_na=False)
    logger.info(f"解析到表头: {list(df.columns)}")
    logger.info(f"总行数: {len(df)}")

    if max_workers is None:
        max_workers = min(32, max(4, (os.cpu_count() or 4) * 2))

    records: List[Dict] = []
    dropped_count = 0
    rows = df.to_dict(orient="records")

    logger.info(f"开始并行清洗与结构化（max_workers={max_workers}）...")
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {
            executor.submit(_build_record, idx, row, min_text_length): idx
            for idx, row in enumerate(rows)
        }

        for future in as_completed(futures):
            rec = future.result()
            if rec is None:
                dropped_count += 1
            else:
                records.append(rec)

    records.sort(key=lambda x: x["metadata"]["source_row_idx"])

    logger.info(
        "清洗完成：保留 %s 条，过滤 %s 条（过短或空文本）。",
        len(records),
        dropped_count,
    )

    batches = _chunk_records(
        records=records,
        batch_size=batch_size,
        max_chars_per_batch=max_chars_per_batch,
    )

    for i, batch_records in enumerate(batches):
        batch_file = os.path.join(output_dir, f"batch_{i:04d}.jsonl")
        with open(batch_file, "w", encoding="utf-8") as f:
            for rec in batch_records:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    manifest = {
        "input_csv": csv_path,
        "output_dir": output_dir,
        "total_rows": len(df),
        "valid_records": len(records),
        "dropped_records": dropped_count,
        "batch_count": len(batches),
        "batch_size_limit": batch_size,
        "max_chars_per_batch": max_chars_per_batch,
        "min_text_length": min_text_length,
        "max_workers": max_workers,
    }
    with open(os.path.join(output_dir, "batch_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    logger.info("切分完成：共生成 %s 个任务包，输出目录：%s", len(batches), output_dir)


if __name__ == "__main__":
    split_csv_to_batches(
        csv_path=str(COMMUNITY_CSV_PATH),
        output_dir=str(ensure_dir(COMMUNITY_BATCHES_DIR)),
        batch_size=300,
        max_chars_per_batch=120_000,
        min_text_length=10,
        max_workers=12,
    )
