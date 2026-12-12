import hashlib
import numpy as np
from app.services.discovery import discover


def test_real_clustering_on_explicit_synthetic_embeddings(factory, seeded, make_message):
    for index in range(20):
        make_message(("Facture paiement comptabilite " if index < 10 else "Stage candidature universite ") + str(index), sender="cluster-"+str(index))
    class FixtureEmbeddings:
        def embed(self, texts):
            vectors = []
            for text in texts:
                rng = np.random.default_rng(int(hashlib.sha256(text.encode()).hexdigest()[:8], 16))
                vector = rng.normal(0, .001, 1024)
                vector[0 if "Facture" in text else 1] = 1
                vectors.append(vector.tolist())
            return vectors
    with factory.begin() as db:
        results = discover(db, seeded["org"], FixtureEmbeddings())
        assert results
        assert all(len(result.message_ids) >= 5 and result.keywords for result in results)
        assert discover(db, seeded["other"], FixtureEmbeddings()) == []
