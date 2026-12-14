import hashlib
from sqlalchemy import select
from ..models import Message, CategorySuggestion
from ..providers.ai import AIUnavailable
from .intelligence import embeddings


def discover(db, org_id, ai):
    try:
        import numpy as np
        from umap import UMAP
        from hdbscan import HDBSCAN
        from sklearn.feature_extraction.text import TfidfVectorizer
    except ImportError as exc:
        raise AIUnavailable("install_discovery_dependencies") from exc
    messages = [m for m in db.scalars(select(Message).where(Message.org_id == org_id, Message.spam_verdict == "legitimate", Message.status != "erased").order_by(Message.id).limit(5000)) if not any(label.get("verdict") == "sure" for label in m.labels)]
    if len(messages) < 15:
        return []
    vectors = np.array(embeddings(db, org_id, [m.text[:12000] for m in messages], ai))
    projected = UMAP(n_components=min(5, len(messages)-2), n_neighbors=min(15, len(messages)-1), min_dist=0, metric="cosine", random_state=42, n_jobs=1).fit_transform(vectors)
    clusters = HDBSCAN(min_cluster_size=5, min_samples=3, metric="euclidean").fit_predict(projected)
    results = []
    for label in sorted(set(clusters) - {-1}):
        members = [m for m, cluster in zip(messages, clusters) if cluster == label]
        tfidf = TfidfVectorizer(max_features=1000, token_pattern=r"(?u)\b\w{4,}\b", max_df=1.0)
        matrix = tfidf.fit_transform([m.text for m in members])
        weights = np.asarray(matrix.mean(axis=0)).ravel()
        keywords = [str(tfidf.get_feature_names_out()[i]) for i in weights.argsort()[-5:][::-1]]
        identity = hashlib.sha256((org_id + ":" + ":".join(sorted(m.id for m in members))).encode()).hexdigest()[:36]
        row = db.get(CategorySuggestion, identity)
        if not row:
            row = CategorySuggestion(id=identity, org_id=org_id, topic=" / ".join(keywords[:3])[:200], keywords=keywords, message_ids=[m.id for m in members])
            db.add(row)
        results.append(row)
    return results
