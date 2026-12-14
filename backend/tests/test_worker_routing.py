from app import worker
from app.models import Job, now

def test_all_known_job_types_have_a_consumer_queue():
    assert worker.queue_for_job('process') == 'attachments'
    assert worker.queue_for_job('reclassify') == 'classification'
    assert worker.queue_for_job('discovery') == 'classification'
    assert worker.queue_for_job('extract_cv') == 'documents'
    assert worker.queue_for_job('gmail_sync') == 'connectors'
    assert worker.queue_for_job('gmail_watch') == 'connectors'
    assert worker.queue_for_job('unknown') == 'classification'

def test_dispatch_routes_existing_db_jobs(factory, seeded, monkeypatch):
    calls = []
    monkeypatch.setattr(worker.run_job, 'apply_async', lambda *, args, queue: calls.append((args[0], queue)))
    monkeypatch.setattr(worker.send_message, 'apply_async', lambda **kwargs: None)
    monkeypatch.setattr(worker.notify, 'apply_async', lambda **kwargs: None)
    kinds = ['process', 'reclassify', 'extract_cv', 'gmail_sync', 'gmail_watch', 'discovery', 'unknown']
    with factory.begin() as db:
        jobs = [Job(org_id=seeded['org'], kind=kind, params={}) for kind in kinds]
        db.add_all(jobs)
        db.flush()
        expected = {job.id: worker.queue_for_job(job.kind) for job in jobs}
    worker.dispatch.run()
    assert dict(calls) == expected

def test_dispatch_sends_notifications_to_separate_queue(factory, seeded, monkeypatch):
    from app.models import Notification
    calls = []
    monkeypatch.setattr(worker.run_job, 'apply_async', lambda **kwargs: None)
    monkeypatch.setattr(worker.send_message, 'apply_async', lambda **kwargs: None)
    monkeypatch.setattr(worker.notify, 'apply_async', lambda *, args, queue: calls.append((args[0], queue)))
    with factory.begin() as db:
        row = Notification(org_id=seeded['org'], kind='risk.alert', resource_id='fixture', channel='email', recipient='alert@example.test')
        db.add(row)
        db.flush()
        row_id = row.id
    worker.dispatch.run()
    assert calls == [(row_id, 'notifications')]
