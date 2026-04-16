from __future__ import annotations

from functools import lru_cache

from huggingface_hub import snapshot_download
from model2vec import StaticModel

DEFAULT_SEMHASH_MODEL = "minishlab/potion-base-8M"


@lru_cache(maxsize=2)
def load_semhash_static_model(model_name: str = DEFAULT_SEMHASH_MODEL):
    snapshot_path = snapshot_download(model_name, repo_type="model")
    return StaticModel.from_pretrained(snapshot_path, force_download=False)
