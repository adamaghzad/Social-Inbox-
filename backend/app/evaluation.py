"""Reproducible held-out evaluation; reports measurements, never production quality claims."""
import argparse
import json
import time
import math
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import quantiles
from sklearn.metrics import classification_report, confusion_matrix, f1_score, precision_recall_fscore_support
from .db import SessionLocal
from .models import Category, Example
from .providers.ai import get_ai, AIUnavailable
from .services.engine import spam_check, hard_risk, risk_level
from .services.intelligence import classify
from sqlalchemy import select


def canonical_text(text):
    return " ".join(unicodedata.normalize("NFKC", text[:12000]).casefold().split())


def load_corpus(path):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf8").splitlines() if line.strip()]
    splits, dates = defaultdict(set), defaultdict(list)
    texts, identities = {}, set()
    for row in rows:
        for key in ("id", "conversation_id", "date", "split", "language", "text", "spam", "risk", "categories"):
            if key not in row:
                raise ValueError("missing corpus field: " + key)
        if any(not isinstance(row[key], str) or not row[key].strip() for key in ("id", "conversation_id", "date", "language", "text")):
            raise ValueError("corpus identifiers, dates, languages and text must be nonempty strings")
        if row["id"] in identities:
            raise ValueError("duplicate corpus id")
        identities.add(row["id"])
        if type(row["spam"]) is not bool or type(row["risk"]) is not int or not 0 <= row["risk"] <= 3:
            raise ValueError("spam must be boolean and risk must be an integer from 0 to 3")
        if not isinstance(row["categories"], list) or any(not isinstance(value, str) or not value.strip() for value in row["categories"]) or len(set(row["categories"])) != len(row["categories"]):
            raise ValueError("categories must be unique nonempty strings")
        if "synthetic" in row and type(row["synthetic"]) is not bool:
            raise ValueError("synthetic must be boolean")
        split = row["split"]
        if split not in {"train", "validation", "test"}:
            raise ValueError("invalid split")
        splits[row["conversation_id"]].add(split)
        timestamp = datetime.fromisoformat(row["date"].replace("Z", "+00:00"))
        dates[split].append(timestamp.replace(tzinfo=timezone.utc) if timestamp.tzinfo is None else timestamp.astimezone(timezone.utc))
        novel = row.get("novel_categories", [])
        if not isinstance(novel, list) or any(not isinstance(value, str) for value in novel) or not set(novel) <= set(row["categories"]) or len(novel) != len(set(novel)):
            raise ValueError("novel_categories must be unique labels present in the sample")
        canonical = canonical_text(row["text"])
        if canonical in texts and texts[canonical] != split:
            raise ValueError("duplicate content across splits")
        if canonical in texts and split == "test":
            raise ValueError("duplicate held-out content")
        texts[canonical] = split
    if any(len(value) > 1 for value in splits.values()):
        raise ValueError("conversation leakage between splits")
    learned = {label for row in rows if row["split"] != "test" for label in row["categories"]}
    novel = {label for row in rows for label in row.get("novel_categories", [])}
    if novel & learned:
        raise ValueError("novel categories cannot have train/validation labels")
    ordered = [dates[key] for key in ("train", "validation", "test") if dates[key]]
    if any(max(left) >= min(right) for left, right in zip(ordered, ordered[1:])):
        raise ValueError("chronological split overlap")
    return rows


def train_spam(rows, artifact):
    from sklearn.pipeline import make_pipeline
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.naive_bayes import MultinomialNB
    from sklearn.linear_model import LogisticRegression
    from sklearn.svm import LinearSVC
    import joblib
    train = [r for r in rows if r["split"] == "train"]
    validation = [r for r in rows if r["split"] == "validation"]
    if len(train) < 20 or len(validation) < 10 or len({r["spam"] for r in train}) < 2:
        raise ValueError("provide at least 20 training and 10 validation examples, including both spam classes")
    comparisons, logistic = {}, None
    for name, estimator in [("naive_bayes", MultinomialNB()), ("logistic_regression", LogisticRegression(max_iter=1000, random_state=42)), ("linear_svm", LinearSVC(random_state=42))]:
        model = make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), max_features=50000, sublinear_tf=True), estimator)
        model.fit([r["text"] for r in train], [int(r["spam"]) for r in train])
        predictions = model.predict([r["text"] for r in validation])
        comparisons[name] = classification_report([int(r["spam"]) for r in validation], predictions, output_dict=True, zero_division=0)
        if name == "logistic_regression": logistic = model
    # The deployed architecture specifies logistic regression; alternatives are measured, not silently substituted.
    joblib.dump(logistic, artifact)
    return {"validation": comparisons, "artifact": str(artifact), "deployed": "logistic_regression"}


def category_metrics(expected, predictions, labels):
    result = {}
    for label in labels:
        precision, recall, f1, _ = precision_recall_fscore_support(
            [int(label in row["categories"]) for row in expected], [int(label in row["categories"]) for row in predictions],
            average="binary", zero_division=0)
        result[label] = {"precision": float(precision), "recall": float(recall), "f1": float(f1)}
    return result


def top_k_recall(expected, predictions, labels=None):
    if not all("top_k_categories" in row for row in predictions):
        return None
    positives = [(set(row["categories"]) & set(labels) if labels is not None else set(row["categories"])) for row in expected]
    total = sum(len(values) for values in positives)
    return sum(len(values & set(prediction["top_k_categories"])) for values, prediction in zip(positives, predictions))/total if total else None


def summarize(expected, predictions, latencies):
    spam_true = [int(row["spam"]) for row in expected]
    spam_pred = [int(row["spam"]) for row in predictions]
    risk_true = [row["risk"] for row in expected]
    risk_pred = [row["risk"] for row in predictions]
    labels = sorted({category for row in expected for category in row["categories"]} | {category for row in predictions for category in row["categories"]})
    sensitive = sum(level >= 2 for level in risk_true)
    missed = sum(expected_level >= 2 and predicted_level < expected_level for expected_level, predicted_level in zip(risk_true, risk_pred))
    per_category = category_metrics(expected, predictions, labels)
    recall = top_k_recall(expected, predictions)
    novel_labels = sorted({label for row in expected for label in row.get("novel_categories", [])})
    novel = category_metrics(expected, predictions, novel_labels)
    novel_report = {"labels": novel_labels, "per_category": novel,
                    "macro_f1": sum(value["f1"] for value in novel.values())/len(novel),
                    "top_k_recall": top_k_recall(expected, predictions, novel_labels)} if novel else None
    unmeasured = [name for name, measured in (("top_k_recall", recall is not None), ("novel_category_generalization", novel_report is not None)) if not measured]
    return {"samples": len(expected), "spam": classification_report(spam_true, spam_pred, output_dict=True, zero_division=0),
            "categories": {"macro_f1": sum(values["f1"] for values in per_category.values())/len(per_category) if per_category else None,
                           "per_category": per_category, "abstention_rate": sum(not row["categories"] for row in predictions)/len(predictions),
                           "top_k_recall": recall, "novel_categories": novel_report},
            "risk": {"confusion_matrix": confusion_matrix(risk_true, risk_pred, labels=[0,1,2,3]).tolist(), "missed_sensitive": missed, "sensitive_count": sensitive,
                     "miss_rate": missed/sensitive if sensitive else None, "underclassifications": sum(b < a for a, b in zip(risk_true, risk_pred))},
            "latency_seconds_p95": sorted(latencies)[max(0, math.ceil(.95*len(latencies))-1)],
            "error_rate": sum(row.get("error") is not None for row in predictions)/len(predictions),
            "unmeasured": unmeasured + ["extraction_field_accuracy", "draft_groundedness", "invented_commitments", "human_acceptance", "SLA_under_load", "availability"]}


def evaluate(path, org_id, report, rules_only=False, mlflow_uri=None):
    rows = load_corpus(path)
    heldout = [r for r in rows if r["split"] == "test"]
    if len(heldout) < 50:
        raise ValueError("specification requires at least 50 held-out labeled messages")
    ai, predictions, latencies = get_ai(), [], []
    with SessionLocal() as db:
        categories = list(db.scalars(select(Category).where(Category.org_id == org_id, Category.archived.is_(False))))
        heldout_texts = {canonical_text(row["text"]) for row in heldout}
        examples = [value for category in categories for key in ("pos", "neg") for value in category.definition.get(key, [])]
        examples += list(db.scalars(select(Example.text).where(Example.org_id == org_id, Example.category_id.in_([category.id for category in categories]))))
        if any(canonical_text(value) in heldout_texts for value in examples):
            raise ValueError("held-out content appears in category examples/feedback")
        for row in heldout:
            start, error = time.monotonic(), None
            spam = spam_check(row["text"], row.get("sender", "fixture@example.test"))
            if spam.reply_allowed:
                from .services.spam_model import predict_spam
                spam = spam_check(row["text"], row.get("sender", "fixture@example.test"), ml_score=predict_spam(row["text"]))
            level, _ = hard_risk(row["text"])
            category_names, top_categories = [], []
            if spam.reply_allowed and not rules_only:
                try:
                    labels, ai_risk, _, _ = classify(db, org_id, row["text"], ai, categories, include_rejected=True)
                    top_categories = [label["name"] for label in labels]
                    category_names = [label["name"] for label in labels if label["verdict"] == "sure"]
                    level = risk_level(level, ai_risk, max((label["risk"] for label in labels if label["verdict"] != "rejected"), default=0))
                except AIUnavailable as exc:
                    error = str(exc)
            prediction = {"id": row["id"], "spam": not spam.reply_allowed, "risk": level, "categories": category_names, "error": error}
            if not rules_only:
                prediction["top_k_categories"] = top_categories
            predictions.append(prediction)
            latencies.append(time.monotonic()-start)
    result = {"mode": "rules_only" if rules_only else "ollama", "synthetic_corpus": any(r.get("synthetic", False) for r in heldout),
              "synthetic_samples": sum(r.get("synthetic", False) for r in heldout),
              **summarize(heldout, predictions, latencies), "predictions": predictions}
    result["classification_risk_gates_met"] = bool(not rules_only and not result["synthetic_corpus"] and result["error_rate"] == 0
        and result["risk"]["miss_rate"] is not None and result["risk"]["miss_rate"] < .01
        and result["categories"]["per_category"] and all(m["precision"] >= .9 for m in result["categories"]["per_category"].values()))
    result["release_gates_met"] = result["classification_risk_gates_met"] and not result["unmeasured"]
    result["release_blockers"] = (["classification_or_risk_gates"] if not result["classification_risk_gates_met"] else []) + ["unmeasured:"+value for value in result["unmeasured"]]
    Path(report).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    if mlflow_uri:
        import mlflow
        mlflow.set_tracking_uri(mlflow_uri)
        with mlflow.start_run():
            mlflow.log_params({"mode": result["mode"], "samples": len(heldout)})
            mlflow.log_metrics({"error_rate": result["error_rate"], "p95_seconds": result["latency_seconds_p95"]})
            mlflow.log_artifact(str(report))
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset")
    parser.add_argument("--org-id")
    parser.add_argument("--report", default="evaluation-report.json")
    parser.add_argument("--rules-only", action="store_true")
    parser.add_argument("--train-spam", metavar="ARTIFACT")
    parser.add_argument("--mlflow-uri")
    args = parser.parse_args()
    if args.train_spam:
        result = train_spam(load_corpus(args.dataset), args.train_spam)
        Path(args.report).write_text(json.dumps(result, indent=2), encoding="utf8")
    else:
        if not args.org_id: parser.error("--org-id is required for evaluation")
        result = evaluate(args.dataset, args.org_id, args.report, args.rules_only, args.mlflow_uri)
        print(json.dumps({key: value for key, value in result.items() if key not in {"predictions", "spam"}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
