from sqlalchemy import select
from app.models import Category, Message, Attachment, Job, JobItem, ExtractedRecord
from app.services.jobs import create_reclassification, run_reclassification, apply_job, cancel_or_rollback, extract_historical


def test_historical_cv_job_is_reversible_without_sending(factory, seeded, make_message, actor, ai):
    mid = make_message("Demande de stage")
    with factory.begin() as db:
        category = db.get(Category, seeded["category"])
        category.definition = {**category.definition, "actions": {"extract": True, "draft": False}}
        attachment = Attachment(org_id=seeded["org"], message_id=mid, filename="cv.txt", mime="text/plain", av_status="clean", sha256="a"*64,
                                extracted_text="Sanae Alaoui Formation Python sanae@example.test", provenance=[{"page": 1, "text": "Sanae Alaoui Formation Python sanae@example.test"}])
        db.add(attachment)
        job_id = create_reclassification(db, seeded["org"], category, actor(db).user.id).id
    run_reclassification(job_id, factory, ai)
    with factory.begin() as db:
        apply_job(db, actor(db), job_id)
        child = db.scalar(select(Job).where(Job.kind == "extract_cv"))
        assert child
        assert extract_historical(db, child, ai)
        db.flush()
        assert db.scalar(select(ExtractedRecord))
    with factory.begin() as db:
        job = cancel_or_rollback(db, actor(db), job_id)
        db.flush()
        assert job.status == "rolled_back"
        assert db.scalar(select(ExtractedRecord)) is None
        child = db.scalar(select(Job).where(Job.kind == "extract_cv"))
        assert not extract_historical(db, child, ai)
