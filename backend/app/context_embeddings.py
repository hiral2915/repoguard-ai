"""Local-only embeddings and cosine ranking. The ML stack is optional."""
from functools import lru_cache
from hashlib import sha256
import json
from math import isfinite, sqrt
from pathlib import Path
from threading import Lock

from sqlalchemy import Text, cast, exists, select
from sqlalchemy.types import UserDefinedType

from .config import get_settings
from .models import ContextBlock, ContextEmbedding

SEMANTIC_LIMIT = 180
BATCH = 12
MODEL_BYTES = 512 * 1024 * 1024
ENCODE_LOCK = Lock()


def model_key():
    settings = get_settings()
    if not settings.embedding_model_dir or not settings.embedding_model_version:
        return None
    identity = f"redacted-code-v1:{Path(settings.embedding_model_dir).absolute()}:{settings.embedding_model_version}"
    return sha256(identity.encode()).hexdigest()


@lru_cache(maxsize=1)
def load(model_dir, version):
    directory = Path(model_dir)
    if not directory.is_dir():
        raise FileNotFoundError("Local model directory unavailable")
    size = count = 0
    for weight in directory.rglob("*.safetensors"):
        size += weight.stat().st_size
        count += 1
        if size > MODEL_BYTES or count > 16:
            raise ValueError("Local model exceeds the CPU weight limit")
    if not count:
        raise FileNotFoundError("Local safetensors weights unavailable")
    modules_path = directory / "modules.json"
    allowed = {
        "sentence_transformers.models.Transformer", "sentence_transformers.base.modules.transformer.Transformer",
        "sentence_transformers.models.Pooling", "sentence_transformers.sentence_transformer.modules.pooling.Pooling",
        "sentence_transformers.models.Normalize", "sentence_transformers.sentence_transformer.modules.normalize.Normalize",
    }
    if modules_path.is_file():
        if modules_path.stat().st_size > 32768:
            raise ValueError("Model module configuration is too large")
        for module in json.loads(modules_path.read_text(encoding="utf-8-sig")):
            target = (directory / module["path"]).resolve()
            if module["type"] not in allowed or not target.is_relative_to(directory.resolve()):
                raise ValueError("Unsupported embedding module")
    from sentence_transformers import SentenceTransformer
    import torch

    torch.set_num_threads(min(2, torch.get_num_threads()))
    model = SentenceTransformer(str(directory.resolve()), device="cpu", local_files_only=True,
                                trust_remote_code=False, model_kwargs={"use_safetensors": True})
    model.max_seq_length = min(model.max_seq_length, 160)
    return model


def unit(values):
    vector = [float(value) for value in values]
    if not 1 <= len(vector) <= 2048 or not all(isfinite(value) for value in vector):
        raise ValueError("Invalid embedding vector")
    norm = sqrt(sum(value * value for value in vector))
    if not norm or not isfinite(norm):
        raise ValueError("Zero or invalid embedding norm")
    return [value / norm for value in vector]


def encode(texts):
    settings = get_settings()
    if not ENCODE_LOCK.acquire(blocking=False):
        raise RuntimeError("Embedding encoder is busy")
    try:
        try:
            model = load(settings.embedding_model_dir, settings.embedding_model_version)
            raw = model.encode(texts, batch_size=BATCH, show_progress_bar=False, normalize_embeddings=True)
        except Exception as exc:
            raise RuntimeError("Local embedding runtime failed") from exc
        result = [unit(vector) for vector in raw]
        if len(result) != len(texts):
            raise ValueError("Embedding count mismatch")
        return result
    finally:
        ENCODE_LOCK.release()


def similarity(a, b):
    if len(a) != len(b):
        return None
    return max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b))))


def nearest(db, import_id, model, query):
    scope = (ContextBlock.import_id == import_id, ContextEmbedding.model == model)
    join = ContextBlock.content_key == ContextEmbedding.content_key
    if db.bind.dialect.name == "postgresql" and get_settings().use_pgvector:
        from sqlalchemy import text

        class Vector(UserDefinedType):
            cache_ok = True

            def get_col_spec(self, **kw):
                return "vector"

        try:
            with db.begin_nested():
                available = db.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname='vector')"))
                if available:
                    vector = cast(cast(ContextEmbedding.vector, Text), Vector())
                    distance = vector.op("<=>")(cast(json.dumps(query), Vector())).label("distance")
                    rows = db.execute(select(ContextBlock.position, distance).join(ContextEmbedding, join)
                                      .where(*scope).order_by(distance, ContextBlock.position).limit(60)).all()
                    return {position: float(1 - value) for position, value in rows}, "pgvector"
        except Exception:
            # PostgreSQL without usable pgvector can still use portable cosine.
            pass
    rows = db.execute(select(ContextBlock.position, ContextEmbedding.vector).join(ContextEmbedding, join)
                      .where(*scope).limit(SEMANTIC_LIMIT * 4))
    scores = {}
    for position, vector in rows:
        score = similarity(vector, query)
        if score is not None:
            scores[position] = score
    return scores, "portable cosine"
