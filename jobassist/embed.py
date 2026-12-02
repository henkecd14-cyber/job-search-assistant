"""Local embeddings (no API key; data stays on the box). bge-small-en-v1.5 -> 384 dims."""
from functools import lru_cache
import numpy as np

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache(maxsize=2)
def _model(name):
    from fastembed import TextEmbedding
    return TextEmbedding(model_name=name)


def embed_passages(texts, model_name):
    return [np.asarray(v, dtype=np.float32) for v in _model(model_name).embed(list(texts), batch_size=32)]


def embed_query(text, model_name):
    prefix = BGE_QUERY_PREFIX if "bge" in model_name.lower() else ""
    return np.asarray(next(iter(_model(model_name).embed([prefix + text]))), dtype=np.float32)
