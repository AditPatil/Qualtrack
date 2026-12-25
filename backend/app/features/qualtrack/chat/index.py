import hashlib
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from app.core.paths import MODELS_DIR, QUALTRACK_INDEX_PATH

INDEX_PATH = QUALTRACK_INDEX_PATH


class ComplaintIndex:
    def __init__(self):
        self.model = None
        self.model_path = Path(os.getenv("QA_QUALTRACK_EMBEDDING_PATH") or
                               os.getenv("QA_BGE_MODEL_PATH") or MODELS_DIR / "bge-m3")
        self.identity = f"{self.model_path.resolve()}|{self.model_path.joinpath('config.json').stat().st_mtime_ns}" \
            if self.model_path.joinpath("config.json").is_file() else str(self.model_path.resolve())

    def encode(self, texts):
        if self.model is None:
            from sentence_transformers import SentenceTransformer

            self.model = SentenceTransformer(str(self.model_path), device="cpu", local_files_only=True)
        return self.model.encode(texts, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False,
                                 batch_size=12)

    def semantic_scores(self, query, records):
        import numpy as np

        texts = {record["id"]: record["search_text"] for record in records}
        signatures = {key: hashlib.sha256(f"{self.identity}\n{value}".encode()).hexdigest()
                      for key, value in texts.items()}
        vectors = {}
        INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(INDEX_PATH)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS complaint_embeddings (
                complaint_id INTEGER PRIMARY KEY, signature TEXT NOT NULL, embedding BLOB NOT NULL
            )""")
            for key, signature, blob in db.execute("SELECT complaint_id, signature, embedding FROM complaint_embeddings"):
                if signatures.get(key) == signature:
                    vectors[key] = np.frombuffer(blob, dtype="<f4")
            missing = [key for key in texts if key not in vectors]
            for offset in range(0, len(missing), 48):
                ids = missing[offset:offset + 48]
                for key, vector in zip(ids, self.encode([texts[key] for key in ids])):
                    vectors[key] = vector
                    db.execute("""INSERT INTO complaint_embeddings VALUES (?, ?, ?)
                                  ON CONFLICT(complaint_id) DO UPDATE SET
                                  signature = excluded.signature, embedding = excluded.embedding""",
                               (key, signatures[key], vector.astype("<f4").tobytes()))
                db.commit()
        vector = self.encode([query])[0]
        return {key: float(value @ vector) for key, value in vectors.items()}

    def search(self, query, records, limit=6):
        tokens = set(re.findall(r"\w{3,}", query.casefold())) - {"the", "and", "for", "with", "show", "find", "like"}
        lexical = {}
        for record in records:
            words = set(re.findall(r"\w{3,}", record["search_text"].casefold()))
            score = len(words & tokens)
            if score:
                lexical[record["id"]] = score
        warning = None
        try:
            semantic = {key: score for key, score in self.semantic_scores(query, records).items() if score >= 0.48}
        except Exception as exc:
            print(f"[QualTrack] Semantic search unavailable: {type(exc).__name__}", flush=True)
            semantic = {}
            warning = "Semantic search is unavailable. Results use keyword matches."
        combined = {}
        for scores in (lexical, semantic):
            for rank, (key, _) in enumerate(sorted(scores.items(), key=lambda item: -item[1]), 1):
                combined[key] = combined.get(key, 0) + 1 / (20 + rank)
        found = {record["id"]: record for record in records}
        return [found[key] for key in sorted(combined, key=combined.get, reverse=True)[:limit]], warning
