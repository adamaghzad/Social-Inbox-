import json
import pytest
from app.evaluation import load_corpus, summarize


def test_evaluation_refuses_conversation_leakage(tmp_path):
    row = {"id": "1", "conversation_id": "same", "date": "2026-01-01", "split": "train", "language": "fr", "text": "Bonjour", "spam": False, "risk": 0, "categories": []}
    path = tmp_path/"corpus.jsonl"
    path.write_text(json.dumps(row)+"\n"+json.dumps({**row, "id": "2", "date": "2026-02-01", "split": "test", "text": "Autre message"}), encoding="utf8")
    with pytest.raises(ValueError, match="conversation leakage"): load_corpus(path)


def test_evaluation_reports_missed_risk_without_inventing_quality():
    expected = [{"spam": False, "risk": 3, "categories": ["Réclamation"]}, {"spam": True, "risk": 0, "categories": []}]
    predicted = [{"spam": False, "risk": 1, "categories": []}, {"spam": True, "risk": 0, "categories": []}]
    report = summarize(expected, predicted, [.1, .2])
    assert report["risk"]["miss_rate"] == 1
    assert report["categories"]["macro_f1"] == 0
    assert "draft_groundedness" in report["unmeasured"]


@pytest.mark.parametrize("changes,reason", [({"spam": "false"}, "spam must"), ({"risk": True}, "risk must"),
    ({"risk": 4}, "risk must"), ({"categories": "Support"}, "categories must"), ({"synthetic": "false"}, "synthetic must")])
def test_invalid_annotation_types_cannot_create_misleading_metrics(tmp_path, changes, reason):
    row = {"id": "1", "conversation_id": "1", "date": "2026-01-01", "split": "test", "language": "fr", "text": "Bonjour", "spam": False, "risk": 0, "categories": []}
    path = tmp_path/"invalid.jsonl"
    path.write_text(json.dumps({**row, **changes}), encoding="utf8")
    with pytest.raises(ValueError, match=reason): load_corpus(path)


def test_duplicate_ids_and_normalized_content_cannot_inflate_holdout(tmp_path):
    row = {"id": "1", "conversation_id": "1", "date": "2026-01-01", "split": "test", "language": "fr", "text": "Bonjour client", "spam": False, "risk": 0, "categories": []}
    path = tmp_path/"duplicate.jsonl"
    for duplicate, reason in [(row, "duplicate corpus id"), ({**row, "id": "2", "text": "BONJOUR\u00a0 client"}, "duplicate held-out")]:
        path.write_text(json.dumps(row)+"\n"+json.dumps(duplicate), encoding="utf8")
        with pytest.raises(ValueError, match=reason): load_corpus(path)


@pytest.mark.parametrize("mixed_synthetic", [False, True])
def test_unmeasured_components_and_any_synthetic_rows_block_release(tmp_path, factory, seeded, ai, monkeypatch, mixed_synthetic):
    from app import evaluation
    monkeypatch.setattr(evaluation, "SessionLocal", factory)
    monkeypatch.setattr(evaluation, "get_ai", lambda: ai)
    rows = [{"id": str(i), "conversation_id": str(i), "date": "2026-01-01", "split": "test", "language": "fr",
             "text": "Remboursement du dossier "+str(i), "spam": False, "risk": 2, "categories": ["Support"], "synthetic": mixed_synthetic and i == 0} for i in range(50)]
    path = tmp_path/"corpus.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf8")
    report = evaluation.evaluate(path, seeded["org"], tmp_path/"report.json")
    assert report["synthetic_corpus"] is mixed_synthetic
    assert report["classification_risk_gates_met"] is not mixed_synthetic
    assert report["release_gates_met"] is False
    assert "unmeasured:draft_groundedness" in report["release_blockers"]
    assert report["categories"]["top_k_recall"] == 1


def test_novel_category_metrics_include_false_positives_on_other_messages():
    expected = [{"spam": False, "risk": 0, "categories": ["Known", "Novel"], "novel_categories": ["Novel"]},
                {"spam": False, "risk": 0, "categories": []}]
    predictions = [{"spam": False, "risk": 0, "categories": ["Known"], "top_k_categories": ["Known", "Novel"]},
                   {"spam": False, "risk": 0, "categories": ["Novel"], "top_k_categories": ["Novel"]}]
    report = summarize(expected, predictions, [.1, .2])
    assert report["categories"]["top_k_recall"] == 1
    assert report["categories"]["novel_categories"]["per_category"]["Novel"]["f1"] == 0
    assert "novel_category_generalization" not in report["unmeasured"]


def test_novel_labels_cannot_already_be_seen_in_training(tmp_path):
    row = {"id": "1", "conversation_id": "1", "date": "2026-01-01", "split": "train", "language": "fr", "text": "Training case", "spam": False, "risk": 0, "categories": ["Novel"]}
    path = tmp_path/"novel.jsonl"
    path.write_text(json.dumps(row)+"\n"+json.dumps({**row, "id": "2", "conversation_id": "2", "split": "test", "date": "2026-02-01", "text": "Heldout case", "novel_categories": ["Novel"]}), encoding="utf8")
    with pytest.raises(ValueError, match="novel categories"): load_corpus(path)


def test_category_feedback_cannot_leak_heldout_content(tmp_path, factory, seeded, ai, monkeypatch):
    from app import evaluation
    from app.models import Example
    monkeypatch.setattr(evaluation, "SessionLocal", factory)
    monkeypatch.setattr(evaluation, "get_ai", lambda: ai)
    rows = [{"id": str(i), "conversation_id": str(i), "date": "2026-01-01", "split": "test", "language": "fr", "text": "Heldout case "+str(i), "spam": False, "risk": 0, "categories": ["Support"]} for i in range(50)]
    path = tmp_path/"leak.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf8")
    with factory.begin() as db:
        db.add(Example(org_id=seeded["org"], category_id=seeded["category"], text="HELDOUT\u00a0 case 2", positive=True))
    with pytest.raises(ValueError, match="held-out content appears"): evaluation.evaluate(path, seeded["org"], tmp_path/"report.json")


def test_rejected_top_k_category_does_not_raise_evaluated_risk(tmp_path, factory, seeded, ai, monkeypatch):
    from app import evaluation
    from app.models import Category
    from app.providers.ai import ClassificationOutput
    monkeypatch.setattr(evaluation, "SessionLocal", factory)
    monkeypatch.setattr(evaluation, "get_ai", lambda: ai)
    monkeypatch.setattr(ai, "structured", lambda *_: ClassificationOutput(category_ids=[], risk=0, language="fr", reasons=[]))
    with factory.begin() as db:
        category = db.get(Category, seeded["category"])
        category.definition = {**category.definition, "risk": 3}
    rows = [{"id": str(i), "conversation_id": str(i), "date": "2026-01-01", "split": "test", "language": "fr", "text": "Ordinary case "+str(i), "spam": False, "risk": 0, "categories": []} for i in range(50)]
    path = tmp_path/"rejected.jsonl"
    path.write_text("\n".join(json.dumps(row) for row in rows), encoding="utf8")
    report = evaluation.evaluate(path, seeded["org"], tmp_path/"report.json")
    assert all(row["risk"] == 0 and row["categories"] == [] and row["top_k_categories"] == ["Support"] for row in report["predictions"])
