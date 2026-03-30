from functools import lru_cache

from huggingface_hub import snapshot_download
from model2vec import StaticModel

DEFAULT_SEMHASH_MODEL = "minishlab/potion-base-8M"


@lru_cache(maxsize=1)
def load_semhash_static_model(repo_id: str = DEFAULT_SEMHASH_MODEL):
    local_path = snapshot_download(repo_id, repo_type="model")
    return StaticModel.from_pretrained(local_path, force_download=False)
