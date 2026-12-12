"""Optional locally trained TF-IDF/logistic model, never an untrained fake classifier."""
from functools import lru_cache
from pathlib import Path
from ..config import settings


@lru_cache
def load_model(path):
    import joblib
    # Only operator-created artifacts from trusted local paths may be loaded (pickle format).
    return joblib.load(path)


def predict_spam(text):
    path = settings().spam_model_path
    if not path:
        return None
    if not Path(path).is_file():
        raise RuntimeError("configured spam model is missing")
    return float(load_model(path).predict_proba([text])[0][1])
