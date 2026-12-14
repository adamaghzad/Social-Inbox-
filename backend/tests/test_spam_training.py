from app.evaluation import train_spam
from app.services.spam_model import load_model


def test_train_compares_three_models_and_exports_real_logistic_artifact(tmp_path):
    rows = []
    for split, count in [("train", 24), ("validation", 12)]:
        for index in range(count):
            rows.append({"split": split, "spam": bool(index % 2), "text": ("Casino crypto gagnez argent gratuitement " if index % 2 else "Bonjour pourriez-vous envoyer ma facture de commande ")+str(index)+split})
    artifact = tmp_path/"spam.joblib"
    report = train_spam(rows, artifact)
    assert set(report["validation"]) == {"naive_bayes", "logistic_regression", "linear_svm"}
    probability = load_model(str(artifact)).predict_proba(["casino crypto gagnez argent gratuitement"])[0][1]
    assert 0 <= probability <= 1
