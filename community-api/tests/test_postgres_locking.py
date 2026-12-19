"""PostgreSQL-only integration checks for relationship row-lock serialization.

Run against a disposable PostgreSQL database. SQLite cannot validate FOR UPDATE.
"""
import os
import sys
import threading
import uuid

import pytest
from sqlalchemy.exc import IntegrityError

os.environ.setdefault("COMMUNITY_JWT_SECRET", "postgres-integration-test-secret-at-least-32-bytes")
DATABASE_URL = os.environ.get("DATABASE_URL", "")
if not DATABASE_URL.startswith(("postgresql://", "postgresql+psycopg://", "postgres://")):
    pytest.skip("PostgreSQL DATABASE_URL is required", allow_module_level=True)

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import main


@pytest.fixture(scope="module", autouse=True)
def create_schema():
    main.Base.metadata.create_all(bind=main.engine)
    yield
    # The CI job provisions a disposable database; leave schema cleanup to it.



def test_pending_friend_request_pair_index_is_unique_and_partial():
    suffix = uuid.uuid4().hex[:12]
    db = main.SessionLocal()
    first_id = second_id = None
    try:
        first = main.User(
            email=f"unique-a-{suffix}@example.test",
            username=f"uniquea{suffix}",
            display_name="Unique A",
            password_hash="test-only",
        )
        second = main.User(
            email=f"unique-b-{suffix}@example.test",
            username=f"uniqueb{suffix}",
            display_name="Unique B",
            password_hash="test-only",
        )
        db.add_all([first, second])
        db.commit()
        first_id, second_id = first.id, second.id

        db.add(main.FriendRequest(sender_id=first_id, recipient_id=second_id, status="pending"))
        db.commit()
        db.add(main.FriendRequest(sender_id=second_id, recipient_id=first_id, status="pending"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        existing = db.scalar(
            main.select(main.FriendRequest).where(
                main.FriendRequest.sender_id == first_id,
                main.FriendRequest.recipient_id == second_id,
                main.FriendRequest.status == "pending",
            )
        )
        assert existing is not None
        existing.status = "rejected"
        db.commit()

        db.add(main.FriendRequest(sender_id=second_id, recipient_id=first_id, status="pending"))
        db.commit()
    finally:
        try:
            if first_id is not None and second_id is not None:
                db.query(main.FriendRequest).filter(
                    main.FriendRequest.sender_id.in_([first_id, second_id]),
                    main.FriendRequest.recipient_id.in_([first_id, second_id]),
                ).delete(synchronize_session=False)
                db.query(main.User).filter(main.User.id.in_([first_id, second_id])).delete(synchronize_session=False)
                db.commit()
        finally:
            db.close()



def test_concurrent_duplicate_pending_reports_are_serialized_by_unique_index():
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    reporter_id = None
    try:
        reporter = main.User(
            email=f"report-race-{suffix}@example.test",
            username=f"reportrace{suffix}",
            display_name="Report Race",
            password_hash="test-only",
        )
        setup.add(reporter)
        setup.commit()
        reporter_id = reporter.id

        barrier = threading.Barrier(2)
        outcomes = []

        def submit():
            db = main.SessionLocal()
            try:
                db.add(main.Report(
                    reporter_id=reporter_id,
                    target_type="post",
                    target_id=987654321,
                    reason="spam",
                    details="concurrent duplicate test",
                    status="pending",
                ))
                barrier.wait(timeout=5)
                db.commit()
                outcomes.append("committed")
            except IntegrityError:
                db.rollback()
                outcomes.append("conflict")
            except Exception as exc:
                db.rollback()
                outcomes.append(f"unexpected:{type(exc).__name__}:{exc}")
            finally:
                db.close()

        threads = [threading.Thread(target=submit, daemon=True) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        assert all(not thread.is_alive() for thread in threads), "report race transactions did not finish"
        assert sorted(outcomes) == ["committed", "conflict"]

        count = setup.scalar(main.select(main.func.count(main.Report.id)).where(
            main.Report.reporter_id == reporter_id,
            main.Report.target_type == "post",
            main.Report.target_id == 987654321,
            main.Report.status == "pending",
        ))
        assert count == 1
    finally:
        try:
            if reporter_id is not None:
                setup.query(main.Report).filter(main.Report.reporter_id == reporter_id).delete(synchronize_session=False)
                setup.query(main.User).filter(main.User.id == reporter_id).delete(synchronize_session=False)
                setup.commit()
        finally:
            setup.close()


def test_concurrent_report_submissions_cannot_exceed_account_hourly_quota():
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    reporter_id = None
    worker_count = 11
    try:
        reporter = main.User(
            email=f"report-quota-{suffix}@example.test",
            username=f"reportquota{suffix}",
            display_name="Report Quota",
            password_hash="test-only",
        )
        setup.add(reporter)
        setup.commit()
        reporter_id = reporter.id

        barrier = threading.Barrier(worker_count)
        outcomes = []
        now = main.datetime.now(main.timezone.utc)

        def submit(index):
            db = main.SessionLocal()
            try:
                barrier.wait(timeout=10)
                main.lock_user(db, reporter_id)
                recent = db.scalar(main.select(main.func.count(main.Report.id)).where(
                    main.Report.reporter_id == reporter_id,
                    main.Report.created_at >= now - main.timedelta(hours=1),
                )) or 0
                if recent >= 10:
                    db.rollback()
                    outcomes.append("limited")
                    return
                db.add(main.Report(
                    reporter_id=reporter_id,
                    target_type="post",
                    target_id=800000000 + index,
                    reason="spam",
                    details="concurrent quota test",
                    status="pending",
                ))
                db.commit()
                outcomes.append("committed")
            except Exception as exc:
                db.rollback()
                outcomes.append(f"unexpected:{type(exc).__name__}:{exc}")
            finally:
                db.close()

        threads = [threading.Thread(target=submit, args=(i,), daemon=True) for i in range(worker_count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        assert all(not thread.is_alive() for thread in threads), "quota race transactions did not finish"
        assert outcomes.count("committed") == 10
        assert outcomes.count("limited") == 1
        assert not any(item.startswith("unexpected:") for item in outcomes)
        count = setup.scalar(main.select(main.func.count(main.Report.id)).where(
            main.Report.reporter_id == reporter_id,
            main.Report.created_at >= now - main.timedelta(hours=1),
        ))
        assert count == 10
    finally:
        try:
            if reporter_id is not None:
                setup.query(main.Report).filter(main.Report.reporter_id == reporter_id).delete(synchronize_session=False)
                setup.query(main.User).filter(main.User.id == reporter_id).delete(synchronize_session=False)
                setup.commit()
        finally:
            setup.close()



def test_concurrent_moderator_reviews_apply_only_one_decision(monkeypatch):
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    moderator_id = reporter_id = report_id = None
    worker_count = 2
    try:
        moderator = main.User(
            email=f"moderator-race-{suffix}@example.test",
            username=f"modrace{suffix}",
            display_name="Moderator Race",
            password_hash="test-only",
        )
        reporter = main.User(
            email=f"moderator-reporter-{suffix}@example.test",
            username=f"modreporter{suffix}",
            display_name="Report Author",
            password_hash="test-only",
        )
        setup.add_all([moderator, reporter])
        setup.commit()
        moderator_id, reporter_id = moderator.id, reporter.id
        report = main.Report(
            reporter_id=reporter_id,
            target_type="post",
            target_id=876543210,
            reason="spam",
            details="concurrent moderator review test",
            status="pending",
        )
        setup.add(report)
        setup.commit()
        report_id = report.id
        monkeypatch.setenv("COMMUNITY_MODERATOR_USER_IDS", str(moderator_id))

        barrier = threading.Barrier(worker_count)
        outcomes = []

        def review():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, moderator_id)
                barrier.wait(timeout=10)
                result = main.review_report(
                    report_id,
                    main.ReportReviewIn(status="reviewed", note="Concurrent review"),
                    db,
                    actor,
                )
                outcomes.append(("reviewed", result["status"]))
            except main.HTTPException as exc:
                db.rollback()
                outcomes.append(("rejected", exc.status_code))
            except Exception as exc:
                db.rollback()
                outcomes.append(("unexpected", f"{type(exc).__name__}:{exc}"))
            finally:
                db.close()

        threads = [threading.Thread(target=review, daemon=True) for _ in range(worker_count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)

        assert all(not thread.is_alive() for thread in threads), "moderator review transactions did not finish"
        assert outcomes.count(("reviewed", "reviewed")) == 1
        assert outcomes.count(("rejected", 409)) == 1
        assert not any(item[0] == "unexpected" for item in outcomes)
        assert setup.scalar(main.select(main.func.count(main.ReportAudit.id)).where(
            main.ReportAudit.report_id == report_id
        )) == 1
        # Another session committed the review; discard this session's cached ORM state.
        setup.expire_all()
        refreshed = setup.get(main.Report, report_id)
        assert refreshed.status == "reviewed"
    finally:
        try:
            if report_id is not None:
                setup.query(main.ReportAudit).filter(main.ReportAudit.report_id == report_id).delete(synchronize_session=False)
                setup.query(main.Report).filter(main.Report.id == report_id).delete(synchronize_session=False)
            if moderator_id is not None:
                setup.query(main.User).filter(main.User.id == moderator_id).delete(synchronize_session=False)
            if reporter_id is not None:
                setup.query(main.User).filter(main.User.id == reporter_id).delete(synchronize_session=False)
            setup.commit()
        finally:
            setup.close()


def test_block_waits_for_inflight_follow_and_revokes_it(monkeypatch):
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    first_id = second_id = None
    follow_paused = threading.Event()
    allow_follow_commit = threading.Event()
    block_started = threading.Event()
    block_finished = threading.Event()
    errors = []
    follow_thread = block_thread = None
    original_notify = main.notify

    try:
        first = main.User(
            email=f"race-a-{suffix}@example.test",
            username=f"racea{suffix}",
            display_name="Race A",
            password_hash="test-only",
        )
        second = main.User(
            email=f"race-b-{suffix}@example.test",
            username=f"raceb{suffix}",
            display_name="Race B",
            password_hash="test-only",
        )
        setup.add_all([first, second])
        setup.commit()
        first_id, second_id = first.id, second.id

        def pause_follow_notification(db, recipient_id, actor_id, kind, object_id=None, related_id=None):
            original_notify(db, recipient_id, actor_id, kind, object_id, related_id)
            if kind == "follow":
                follow_paused.set()
                if not allow_follow_commit.wait(timeout=5):
                    raise TimeoutError("follow test was not released")

        monkeypatch.setattr(main, "notify", pause_follow_notification)

        def run_follow():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, first_id)
                main.follow(second_id, db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                db.close()

        def run_block():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, second_id)
                block_started.set()
                main.block_user(first_id, db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                block_finished.set()
                db.close()

        follow_thread = threading.Thread(target=run_follow, daemon=True)
        follow_thread.start()
        assert follow_paused.wait(timeout=5), "follow did not reach its pre-commit pause"

        block_thread = threading.Thread(target=run_block, daemon=True)
        block_thread.start()
        assert block_started.wait(timeout=5), "block request did not start"
        assert not block_finished.wait(timeout=0.3), "block bypassed the in-flight follow row lock"

        allow_follow_commit.set()
        follow_thread.join(timeout=5)
        block_thread.join(timeout=5)
        assert not follow_thread.is_alive(), "follow transaction did not finish"
        assert not block_thread.is_alive(), "block transaction did not finish"
        assert not errors, f"relationship endpoint failed: {errors!r}"

        check = main.SessionLocal()
        try:
            assert check.scalar(main.select(main.Block.id).where(
                main.Block.blocker_id == second_id, main.Block.blocked_id == first_id
            )) is not None
            assert check.scalar(main.select(main.Follow.id).where(
                main.Follow.follower_id == first_id, main.Follow.followed_id == second_id
            )) is None
        finally:
            check.close()
    finally:
        allow_follow_commit.set()
        if follow_thread is not None:
            follow_thread.join(timeout=5)
        if block_thread is not None:
            block_thread.join(timeout=5)
        try:
            if first_id is not None and second_id is not None:
                setup.query(main.Notification).filter(
                    main.Notification.actor_id.in_([first_id, second_id]),
                    main.Notification.recipient_id.in_([first_id, second_id]),
                ).delete(synchronize_session=False)
                setup.query(main.Follow).filter(
                    main.Follow.follower_id.in_([first_id, second_id]),
                    main.Follow.followed_id.in_([first_id, second_id]),
                ).delete(synchronize_session=False)
                setup.query(main.Block).filter(
                    main.Block.blocker_id.in_([first_id, second_id]),
                    main.Block.blocked_id.in_([first_id, second_id]),
                ).delete(synchronize_session=False)
                setup.query(main.User).filter(main.User.id.in_([first_id, second_id])).delete(synchronize_session=False)
                setup.commit()
        finally:
            setup.close()
            monkeypatch.setattr(main, "notify", original_notify)



def test_block_waits_for_inflight_friend_acceptance_and_revokes_it(monkeypatch):
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    sender_id = recipient_id = request_id = None
    acceptance_paused = threading.Event()
    allow_accept_commit = threading.Event()
    block_started = threading.Event()
    block_finished = threading.Event()
    errors = []
    accept_thread = block_thread = None
    original_notify = main.notify

    try:
        sender = main.User(
            email=f"accept-a-{suffix}@example.test",
            username=f"accepta{suffix}",
            display_name="Accept A",
            password_hash="test-only",
        )
        recipient = main.User(
            email=f"accept-b-{suffix}@example.test",
            username=f"acceptb{suffix}",
            display_name="Accept B",
            password_hash="test-only",
        )
        setup.add_all([sender, recipient])
        setup.commit()
        sender_id, recipient_id = sender.id, recipient.id
        request = main.FriendRequest(sender_id=sender_id, recipient_id=recipient_id, status="pending")
        setup.add(request)
        setup.commit()
        request_id = request.id

        def pause_accept_notification(db, actor_id, recipient_actor_id, kind, object_id=None, related_id=None):
            original_notify(db, actor_id, recipient_actor_id, kind, object_id, related_id)
            if kind == "friend_accept":
                acceptance_paused.set()
                if not allow_accept_commit.wait(timeout=5):
                    raise TimeoutError("acceptance test was not released")

        monkeypatch.setattr(main, "notify", pause_accept_notification)

        def run_accept():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, recipient_id)
                main.accept_friend_request(request_id, db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                db.close()

        def run_block():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, recipient_id)
                block_started.set()
                main.block_user(sender_id, db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                block_finished.set()
                db.close()

        accept_thread = threading.Thread(target=run_accept, daemon=True)
        accept_thread.start()
        assert acceptance_paused.wait(timeout=5), "acceptance did not reach its pre-commit pause"

        block_thread = threading.Thread(target=run_block, daemon=True)
        block_thread.start()
        assert block_started.wait(timeout=5), "block request did not start"
        assert not block_finished.wait(timeout=0.3), "block bypassed the in-flight friend-request row lock"

        allow_accept_commit.set()
        accept_thread.join(timeout=5)
        block_thread.join(timeout=5)
        assert not accept_thread.is_alive(), "acceptance transaction did not finish"
        assert not block_thread.is_alive(), "block transaction did not finish"
        assert not errors, f"friendship endpoint failed: {errors!r}"

        check = main.SessionLocal()
        try:
            final_request = check.get(main.FriendRequest, request_id)
            assert final_request is not None and final_request.status == "rejected"
            assert check.scalar(main.select(main.Block.id).where(
                main.Block.blocker_id == recipient_id, main.Block.blocked_id == sender_id
            )) is not None
            assert not main.are_friends(sender_id, recipient_id, check)
        finally:
            check.close()
    finally:
        allow_accept_commit.set()
        if accept_thread is not None:
            accept_thread.join(timeout=5)
        if block_thread is not None:
            block_thread.join(timeout=5)
        try:
            if sender_id is not None and recipient_id is not None:
                setup.query(main.Notification).filter(
                    main.Notification.actor_id.in_([sender_id, recipient_id]),
                    main.Notification.recipient_id.in_([sender_id, recipient_id]),
                ).delete(synchronize_session=False)
                setup.query(main.FriendRequest).filter(
                    main.FriendRequest.sender_id.in_([sender_id, recipient_id]),
                    main.FriendRequest.recipient_id.in_([sender_id, recipient_id]),
                ).delete(synchronize_session=False)
                setup.query(main.Block).filter(
                    main.Block.blocker_id.in_([sender_id, recipient_id]),
                    main.Block.blocked_id.in_([sender_id, recipient_id]),
                ).delete(synchronize_session=False)
                setup.query(main.User).filter(main.User.id.in_([sender_id, recipient_id])).delete(synchronize_session=False)
                setup.commit()
        finally:
            setup.close()
            monkeypatch.setattr(main, "notify", original_notify)



def test_block_waits_for_inflight_message_and_prevents_later_messages(monkeypatch):
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    sender_id = recipient_id = None
    message_paused = threading.Event()
    allow_message_commit = threading.Event()
    block_started = threading.Event()
    block_finished = threading.Event()
    errors = []
    message_thread = block_thread = None
    original_notify = main.notify

    try:
        sender = main.User(
            email=f"message-a-{suffix}@example.test",
            username=f"messagea{suffix}",
            display_name="Message A",
            password_hash="test-only",
        )
        recipient = main.User(
            email=f"message-b-{suffix}@example.test",
            username=f"messageb{suffix}",
            display_name="Message B",
            password_hash="test-only",
        )
        setup.add_all([sender, recipient])
        setup.commit()
        sender_id, recipient_id = sender.id, recipient.id
        setup.add(main.FriendRequest(sender_id=sender_id, recipient_id=recipient_id, status="accepted"))
        setup.commit()

        def pause_message_notification(db, recipient_actor_id, sender_actor_id, kind, object_id=None, related_id=None):
            original_notify(db, recipient_actor_id, sender_actor_id, kind, object_id, related_id)
            if kind == "message":
                message_paused.set()
                if not allow_message_commit.wait(timeout=5):
                    raise TimeoutError("message test was not released")

        monkeypatch.setattr(main, "notify", pause_message_notification)

        def run_message():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, sender_id)
                main.send_message(recipient_id, main.MessageIn(body="Before block"), db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                db.close()

        def run_block():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, recipient_id)
                block_started.set()
                main.block_user(sender_id, db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                block_finished.set()
                db.close()

        message_thread = threading.Thread(target=run_message, daemon=True)
        message_thread.start()
        assert message_paused.wait(timeout=5), "message did not reach its pre-commit pause"

        block_thread = threading.Thread(target=run_block, daemon=True)
        block_thread.start()
        assert block_started.wait(timeout=5), "block request did not start"
        assert not block_finished.wait(timeout=0.3), "block bypassed the in-flight message row lock"

        allow_message_commit.set()
        message_thread.join(timeout=5)
        block_thread.join(timeout=5)
        assert not message_thread.is_alive(), "message transaction did not finish"
        assert not block_thread.is_alive(), "block transaction did not finish"
        assert not errors, f"messaging/block endpoint failed: {errors!r}"

        check = main.SessionLocal()
        try:
            assert check.scalar(main.select(main.DirectMessage.id).where(
                main.DirectMessage.sender_id == sender_id,
                main.DirectMessage.recipient_id == recipient_id,
                main.DirectMessage.body == "Before block",
            )) is not None
            assert check.scalar(main.select(main.Block.id).where(
                main.Block.blocker_id == recipient_id, main.Block.blocked_id == sender_id
            )) is not None
            assert not main.are_friends(sender_id, recipient_id, check)
            with pytest.raises(main.HTTPException) as denied:
                main.send_message(recipient_id, main.MessageIn(body="After block"), check, check.get(main.User, sender_id))
            assert denied.value.status_code == 403
        finally:
            check.close()
    finally:
        allow_message_commit.set()
        if message_thread is not None:
            message_thread.join(timeout=5)
        if block_thread is not None:
            block_thread.join(timeout=5)
        try:
            if sender_id is not None and recipient_id is not None:
                setup.query(main.Notification).filter(
                    main.Notification.actor_id.in_([sender_id, recipient_id]),
                    main.Notification.recipient_id.in_([sender_id, recipient_id]),
                ).delete(synchronize_session=False)
                setup.query(main.DirectMessage).filter(
                    main.DirectMessage.sender_id.in_([sender_id, recipient_id]),
                    main.DirectMessage.recipient_id.in_([sender_id, recipient_id]),
                ).delete(synchronize_session=False)
                setup.query(main.FriendRequest).filter(
                    main.FriendRequest.sender_id.in_([sender_id, recipient_id]),
                    main.FriendRequest.recipient_id.in_([sender_id, recipient_id]),
                ).delete(synchronize_session=False)
                setup.query(main.Block).filter(
                    main.Block.blocker_id.in_([sender_id, recipient_id]),
                    main.Block.blocked_id.in_([sender_id, recipient_id]),
                ).delete(synchronize_session=False)
                setup.query(main.User).filter(main.User.id.in_([sender_id, recipient_id])).delete(synchronize_session=False)
                setup.commit()
        finally:
            setup.close()
            monkeypatch.setattr(main, "notify", original_notify)



def test_block_waits_for_inflight_friend_rejection(monkeypatch):
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    sender_id = recipient_id = request_id = None
    rejection_paused = threading.Event()
    allow_reject_commit = threading.Event()
    block_started = threading.Event()
    block_finished = threading.Event()
    errors = []
    reject_thread = block_thread = None

    try:
        sender = main.User(
            email=f"reject-a-{suffix}@example.test",
            username=f"rejecta{suffix}",
            display_name="Reject A",
            password_hash="test-only",
        )
        recipient = main.User(
            email=f"reject-b-{suffix}@example.test",
            username=f"rejectb{suffix}",
            display_name="Reject B",
            password_hash="test-only",
        )
        setup.add_all([sender, recipient])
        setup.commit()
        sender_id, recipient_id = sender.id, recipient.id
        request = main.FriendRequest(sender_id=sender_id, recipient_id=recipient_id, status="pending")
        setup.add(request)
        setup.commit()
        request_id = request.id

        def run_reject():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, recipient_id)
                original_commit = db.commit

                def pause_commit():
                    rejection_paused.set()
                    if not allow_reject_commit.wait(timeout=5):
                        raise TimeoutError("rejection test was not released")
                    original_commit()

                db.commit = pause_commit
                main.reject_friend_request(request_id, db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                db.close()

        def run_block():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, recipient_id)
                block_started.set()
                main.block_user(sender_id, db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                block_finished.set()
                db.close()

        reject_thread = threading.Thread(target=run_reject, daemon=True)
        reject_thread.start()
        assert rejection_paused.wait(timeout=5), "rejection did not reach its pre-commit pause"

        block_thread = threading.Thread(target=run_block, daemon=True)
        block_thread.start()
        assert block_started.wait(timeout=5), "block request did not start"
        assert not block_finished.wait(timeout=0.3), "block bypassed the in-flight rejection pair lock"

        allow_reject_commit.set()
        reject_thread.join(timeout=5)
        block_thread.join(timeout=5)
        assert not reject_thread.is_alive(), "rejection transaction did not finish"
        assert not block_thread.is_alive(), "block transaction did not finish"
        assert not errors, f"rejection/block endpoint failed: {errors!r}"

        check = main.SessionLocal()
        try:
            final_request = check.get(main.FriendRequest, request_id)
            assert final_request is not None and final_request.status == "rejected"
            assert check.scalar(main.select(main.Block.id).where(
                main.Block.blocker_id == recipient_id, main.Block.blocked_id == sender_id
            )) is not None
            assert not main.are_friends(sender_id, recipient_id, check)
        finally:
            check.close()
    finally:
        allow_reject_commit.set()
        if reject_thread is not None:
            reject_thread.join(timeout=5)
        if block_thread is not None:
            block_thread.join(timeout=5)
        try:
            if sender_id is not None and recipient_id is not None:
                setup.query(main.FriendRequest).filter(
                    main.FriendRequest.sender_id.in_([sender_id, recipient_id]),
                    main.FriendRequest.recipient_id.in_([sender_id, recipient_id]),
                ).delete(synchronize_session=False)
                setup.query(main.Block).filter(
                    main.Block.blocker_id.in_([sender_id, recipient_id]),
                    main.Block.blocked_id.in_([sender_id, recipient_id]),
                ).delete(synchronize_session=False)
                setup.query(main.User).filter(main.User.id.in_([sender_id, recipient_id])).delete(synchronize_session=False)
                setup.commit()
        finally:
            setup.close()


def test_lock_user_pair_serializes_independent_transactions():
    suffix = uuid.uuid4().hex[:12]
    db = main.SessionLocal()
    first_id = second_id = None
    second_attempting = threading.Event()
    second_acquired = threading.Event()
    worker_errors = []
    worker = None

    try:
        first = main.User(
            email=f"lock-a-{suffix}@example.test",
            username=f"locka{suffix}",
            display_name="Lock A",
            password_hash="test-only",
        )
        second = main.User(
            email=f"lock-b-{suffix}@example.test",
            username=f"lockb{suffix}",
            display_name="Lock B",
            password_hash="test-only",
        )
        db.add_all([first, second])
        db.commit()
        first_id, second_id = first.id, second.id

        with db.begin():
            main.lock_user_pair(db, second_id, first_id)
            # Keep both row locks while the independent transaction attempts
            # to acquire the same pair in the opposite argument order.
            def contend():
                contender = main.SessionLocal()
                try:
                    with contender.begin():
                        second_attempting.set()
                        main.lock_user_pair(contender, first_id, second_id)
                        second_acquired.set()
                except Exception as exc:  # surfaced in the main test thread
                    worker_errors.append(exc)
                finally:
                    contender.close()

            worker = threading.Thread(target=contend, daemon=True)
            worker.start()
            assert second_attempting.wait(timeout=5), "contender did not start"
            assert not second_acquired.wait(timeout=0.3), (
                "second transaction acquired the pair while the first held its row locks"
            )
            # Leaving the transaction context commits and releases both row locks.
        worker.join(timeout=5)
        assert not worker.is_alive(), "contending transaction did not finish"
        assert not worker_errors, f"contending transaction failed: {worker_errors!r}"
        assert second_acquired.is_set(), "second transaction never acquired the released pair"
    finally:
        # Ensure the contender has stopped before deleting either test account.
        if worker is not None:
            worker.join(timeout=5)
        try:
            if first_id is not None and second_id is not None:
                db.query(main.User).filter(main.User.id.in_([first_id, second_id])).delete(synchronize_session=False)
                db.commit()
        finally:
            db.close()


def test_block_waits_for_inflight_unfollow(monkeypatch):
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    first_id = second_id = None
    unfollow_locked = threading.Event()
    allow_unfollow = threading.Event()
    block_started = threading.Event()
    block_finished = threading.Event()
    errors = []
    unfollow_thread = block_thread = None
    original_lock_user_pair = main.lock_user_pair

    try:
        first = main.User(
            email=f"unfollow-a-{suffix}@example.test",
            username=f"unfollowa{suffix}",
            display_name="Unfollow A",
            password_hash="test-only",
        )
        second = main.User(
            email=f"unfollow-b-{suffix}@example.test",
            username=f"unfollowb{suffix}",
            display_name="Unfollow B",
            password_hash="test-only",
        )
        setup.add_all([first, second])
        setup.commit()
        first_id, second_id = first.id, second.id
        setup.add(main.Follow(follower_id=first_id, followed_id=second_id))
        setup.commit()

        def pause_unfollow_lock(db, a, b):
            original_lock_user_pair(db, a, b)
            if threading.current_thread().name == "unfollow-race":
                unfollow_locked.set()
                if not allow_unfollow.wait(timeout=5):
                    raise TimeoutError("unfollow test was not released")

        monkeypatch.setattr(main, "lock_user_pair", pause_unfollow_lock)

        def run_unfollow():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, first_id)
                main.unfollow(second_id, db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                db.close()

        def run_block():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, second_id)
                block_started.set()
                main.block_user(first_id, db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                block_finished.set()
                db.close()

        unfollow_thread = threading.Thread(target=run_unfollow, name="unfollow-race", daemon=True)
        unfollow_thread.start()
        assert unfollow_locked.wait(timeout=5), "unfollow did not acquire its user-pair locks"

        block_thread = threading.Thread(target=run_block, name="block-after-unfollow", daemon=True)
        block_thread.start()
        assert block_started.wait(timeout=5), "block request did not start"
        assert not block_finished.wait(timeout=0.3), "block bypassed the in-flight unfollow row lock"

        allow_unfollow.set()
        unfollow_thread.join(timeout=5)
        block_thread.join(timeout=5)
        assert not unfollow_thread.is_alive(), "unfollow transaction did not finish"
        assert not block_thread.is_alive(), "block transaction did not finish"
        assert not errors, f"unfollow/block endpoint failed: {errors!r}"

        check = main.SessionLocal()
        try:
            assert check.scalar(main.select(main.Block.id).where(
                main.Block.blocker_id == second_id, main.Block.blocked_id == first_id
            )) is not None
            assert check.scalar(main.select(main.Follow.id).where(
                main.Follow.follower_id == first_id, main.Follow.followed_id == second_id
            )) is None
        finally:
            check.close()
    finally:
        allow_unfollow.set()
        if unfollow_thread is not None:
            unfollow_thread.join(timeout=5)
        if block_thread is not None:
            block_thread.join(timeout=5)
        monkeypatch.setattr(main, "lock_user_pair", original_lock_user_pair)
        try:
            if first_id is not None and second_id is not None:
                setup.query(main.Block).filter(
                    main.Block.blocker_id.in_([first_id, second_id]),
                    main.Block.blocked_id.in_([first_id, second_id]),
                ).delete(synchronize_session=False)
                setup.query(main.Follow).filter(
                    main.Follow.follower_id.in_([first_id, second_id]),
                    main.Follow.followed_id.in_([first_id, second_id]),
                ).delete(synchronize_session=False)
                setup.query(main.User).filter(main.User.id.in_([first_id, second_id])).delete(synchronize_session=False)
                setup.commit()
        finally:
            setup.close()


def test_follow_waits_for_inflight_unblock_then_creates_relationship(monkeypatch):
    """A follow must serialize behind an unblock for the same user pair."""
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    first_id = second_id = None
    unblock_locked = threading.Event()
    allow_unblock = threading.Event()
    follow_started = threading.Event()
    follow_finished = threading.Event()
    errors = []
    unblock_thread = follow_thread = None
    original_lock_user_pair = main.lock_user_pair

    try:
        first = main.User(
            email=f"unblock-a-{suffix}@example.test",
            username=f"unblocka{suffix}",
            display_name="Unblock A",
            password_hash="test-only",
        )
        second = main.User(
            email=f"unblock-b-{suffix}@example.test",
            username=f"unblockb{suffix}",
            display_name="Unblock B",
            password_hash="test-only",
        )
        setup.add_all([first, second])
        setup.commit()
        first_id, second_id = first.id, second.id
        setup.add(main.Block(blocker_id=first_id, blocked_id=second_id))
        setup.commit()

        def pause_unblock_lock(db, a, b):
            original_lock_user_pair(db, a, b)
            if threading.current_thread().name == "unblock-race":
                unblock_locked.set()
                if not allow_unblock.wait(timeout=5):
                    raise TimeoutError("unblock test was not released")

        monkeypatch.setattr(main, "lock_user_pair", pause_unblock_lock)

        def run_unblock():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, first_id)
                main.unblock_user(second_id, db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                db.close()

        def run_follow():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, second_id)
                follow_started.set()
                main.follow(first_id, db, actor)
            except Exception as exc:
                errors.append(exc)
            finally:
                follow_finished.set()
                db.close()

        unblock_thread = threading.Thread(target=run_unblock, name="unblock-race", daemon=True)
        unblock_thread.start()
        assert unblock_locked.wait(timeout=5), "unblock did not acquire its user-pair locks"

        follow_thread = threading.Thread(target=run_follow, name="follow-after-unblock", daemon=True)
        follow_thread.start()
        assert follow_started.wait(timeout=5), "follow request did not start"
        assert not follow_finished.wait(timeout=0.3), "follow bypassed the in-flight unblock row lock"

        allow_unblock.set()
        unblock_thread.join(timeout=5)
        follow_thread.join(timeout=5)
        assert not unblock_thread.is_alive(), "unblock transaction did not finish"
        assert not follow_thread.is_alive(), "follow transaction did not finish"
        assert not errors, f"unblock/follow endpoint failed: {errors!r}"

        check = main.SessionLocal()
        try:
            assert check.scalar(main.select(main.Block.id).where(
                main.Block.blocker_id == first_id, main.Block.blocked_id == second_id
            )) is None
            assert check.scalar(main.select(main.Follow.id).where(
                main.Follow.follower_id == second_id, main.Follow.followed_id == first_id
            )) is not None
        finally:
            check.close()
    finally:
        allow_unblock.set()
        if unblock_thread is not None:
            unblock_thread.join(timeout=5)
        if follow_thread is not None:
            follow_thread.join(timeout=5)
        monkeypatch.setattr(main, "lock_user_pair", original_lock_user_pair)
        try:
            if first_id is not None and second_id is not None:
                setup.query(main.Block).filter(
                    main.Block.blocker_id.in_([first_id, second_id]),
                    main.Block.blocked_id.in_([first_id, second_id]),
                ).delete(synchronize_session=False)
                setup.query(main.Follow).filter(
                    main.Follow.follower_id.in_([first_id, second_id]),
                    main.Follow.followed_id.in_([first_id, second_id]),
                ).delete(synchronize_session=False)
                setup.query(main.Notification).filter(
                    main.Notification.actor_id.in_([first_id, second_id]),
                    main.Notification.recipient_id.in_([first_id, second_id]),
                ).delete(synchronize_session=False)
                setup.query(main.User).filter(main.User.id.in_([first_id, second_id])).delete(synchronize_session=False)
                setup.commit()
        finally:
            setup.close()


def test_message_history_read_serializes_with_concurrent_block(monkeypatch):
    """A block waits for an already-locked history read; later reads are denied."""
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    reader_id = peer_id = request_id = message_id = None
    read_at_visibility_check = threading.Event()
    allow_read = threading.Event()
    block_started = threading.Event()
    block_finished = threading.Event()
    results = []
    errors = []
    read_thread = block_thread = None
    original_is_blocked = main.is_blocked

    try:
        reader = main.User(
            email=f"message-read-a-{suffix}@example.test",
            username=f"messagereada{suffix}",
            display_name="Message Reader",
            password_hash="test-only",
        )
        peer = main.User(
            email=f"message-read-b-{suffix}@example.test",
            username=f"messagereadb{suffix}",
            display_name="Message Peer",
            password_hash="test-only",
        )
        setup.add_all([reader, peer])
        setup.commit()
        reader_id, peer_id = reader.id, peer.id
        request = main.FriendRequest(
            sender_id=reader_id, recipient_id=peer_id, status="accepted"
        )
        message = main.DirectMessage(
            sender_id=peer_id, recipient_id=reader_id, body="private test message"
        )
        setup.add_all([request, message])
        setup.commit()
        request_id, message_id = request.id, message.id

        def pause_visibility_check(first_id, second_id, db):
            if threading.current_thread().name == "message-history-reader":
                read_at_visibility_check.set()
                if not allow_read.wait(timeout=5):
                    raise TimeoutError("message history read was not released")
            return original_is_blocked(first_id, second_id, db)

        monkeypatch.setattr(main, "is_blocked", pause_visibility_check)

        def run_read():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, reader_id)
                payload = main.get_messages(peer_id, 50, 0, db, actor)
                results.append(payload["items"])
            except Exception as exc:
                db.rollback()
                errors.append(exc)
            finally:
                db.close()

        def run_block():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, peer_id)
                block_started.set()
                main.block_user(reader_id, db, actor)
            except Exception as exc:
                db.rollback()
                errors.append(exc)
            finally:
                block_finished.set()
                db.close()

        read_thread = threading.Thread(target=run_read, name="message-history-reader", daemon=True)
        read_thread.start()
        assert read_at_visibility_check.wait(timeout=5), "history read did not reach its locked visibility check"

        block_thread = threading.Thread(target=run_block, daemon=True)
        block_thread.start()
        assert block_started.wait(timeout=5), "block operation did not start"
        assert not block_finished.wait(timeout=0.3), "block bypassed the in-flight history read lock"

        allow_read.set()
        read_thread.join(timeout=5)
        block_thread.join(timeout=5)
        assert not read_thread.is_alive(), "history read did not finish"
        assert not block_thread.is_alive(), "block operation did not finish"
        assert not errors, f"concurrent message/block operation failed: {errors!r}"
        assert len(results) == 1
        assert [item["id"] for item in results[0]] == [message_id]

        check = main.SessionLocal()
        try:
            actor = check.get(main.User, reader_id)
            with pytest.raises(main.HTTPException) as denied:
                main.get_messages(peer_id, 50, 0, check, actor)
            assert denied.value.status_code == 403
        finally:
            check.close()
    finally:
        allow_read.set()
        if read_thread is not None:
            read_thread.join(timeout=5)
        if block_thread is not None:
            block_thread.join(timeout=5)
        try:
            if reader_id is not None and peer_id is not None:
                setup.query(main.Notification).filter(
                    main.Notification.actor_id.in_([reader_id, peer_id]),
                    main.Notification.recipient_id.in_([reader_id, peer_id]),
                ).delete(synchronize_session=False)
                setup.query(main.DirectMessage).filter(
                    main.DirectMessage.id == message_id
                ).delete(synchronize_session=False)
                setup.query(main.FriendRequest).filter(
                    main.FriendRequest.id == request_id
                ).delete(synchronize_session=False)
                setup.query(main.Block).filter(
                    main.Block.blocker_id == peer_id,
                    main.Block.blocked_id == reader_id,
                ).delete(synchronize_session=False)
                setup.query(main.User).filter(
                    main.User.id.in_([reader_id, peer_id])
                ).delete(synchronize_session=False)
                setup.commit()
        finally:
            setup.close()
            monkeypatch.setattr(main, "is_blocked", original_is_blocked)

def test_report_submission_rejects_post_deleted_while_waiting_for_target_lock(monkeypatch):
    """A report must not be created when its target disappears before it is locked."""
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    reporter_id = author_id = post_id = None
    reporter_locked = threading.Event()
    outcomes = []
    original_lock_user = main.lock_user
    thread = None
    try:
        reporter = main.User(
            email=f"report-delete-r-{suffix}@example.test",
            username=f"reportdeleter{suffix}",
            display_name="Report Deleter",
            password_hash="test-only",
        )
        author = main.User(
            email=f"report-delete-a-{suffix}@example.test",
            username=f"reportdeletea{suffix}",
            display_name="Post Author",
            password_hash="test-only",
        )
        setup.add_all([reporter, author])
        setup.commit()
        reporter_id, author_id = reporter.id, author.id
        post = main.Post(author_id=author_id, body="Post to delete", visibility="public")
        setup.add(post)
        setup.commit()
        post_id = post.id

        # Hold the target row so the endpoint must wait when it reaches the
        # SELECT ... FOR UPDATE after acquiring the reporter's quota lock.
        setup.execute(
            main.select(main.Post).where(main.Post.id == post_id).with_for_update()
        ).scalar_one()

        def signal_reporter_lock(db, user_id):
            original_lock_user(db, user_id)
            reporter_locked.set()

        monkeypatch.setattr(main, "lock_user", signal_reporter_lock)

        def submit():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, reporter_id)
                main.submit_report(
                    main.ReportIn(
                        target_type="post",
                        target_id=post_id,
                        reason="spam",
                        details="Target deletion race",
                    ),
                    db,
                    actor,
                )
                outcomes.append("created")
            except main.HTTPException as exc:
                db.rollback()
                outcomes.append(("rejected", exc.status_code))
            except Exception as exc:
                db.rollback()
                outcomes.append(("unexpected", f"{type(exc).__name__}:{exc}"))
            finally:
                db.close()

        thread = threading.Thread(target=submit, daemon=True)
        thread.start()
        assert reporter_locked.wait(timeout=5), "report did not acquire reporter quota lock"

        # Delete and commit while the report transaction is waiting for the
        # target row. Once released, its locking SELECT must return no target.
        setup.delete(post)
        setup.commit()
        thread.join(timeout=10)
        assert not thread.is_alive(), "report transaction did not finish"
        assert outcomes == [("rejected", 404)], outcomes
        assert setup.scalar(main.select(main.func.count(main.Report.id)).where(
            main.Report.reporter_id == reporter_id,
            main.Report.target_type == "post",
            main.Report.target_id == post_id,
        )) == 0
    finally:
        if thread is not None:
            thread.join(timeout=5)
        try:
            if post_id is not None:
                setup.query(main.Report).filter(
                    main.Report.target_type == "post",
                    main.Report.target_id == post_id,
                ).delete(synchronize_session=False)
                setup.query(main.Post).filter(main.Post.id == post_id).delete(synchronize_session=False)
            if reporter_id is not None:
                setup.query(main.Report).filter(main.Report.reporter_id == reporter_id).delete(synchronize_session=False)
                setup.query(main.User).filter(main.User.id == reporter_id).delete(synchronize_session=False)
            if author_id is not None:
                setup.query(main.User).filter(main.User.id == author_id).delete(synchronize_session=False)
            setup.commit()
        finally:
            setup.close()
            monkeypatch.setattr(main, "lock_user", original_lock_user)



def test_comment_report_rejects_when_parent_post_is_deleted_while_waiting_for_lock(monkeypatch):
    """A comment report must not survive deletion of its parent post."""
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    reporter_id = author_id = post_id = comment_id = None
    reporter_locked = threading.Event()
    outcomes = []
    original_lock_user = main.lock_user
    thread = None
    try:
        reporter = main.User(
            email=f"comment-report-r-{suffix}@example.test",
            username=f"commentreportr{suffix}",
            display_name="Comment Reporter",
            password_hash="test-only",
        )
        author = main.User(
            email=f"comment-report-a-{suffix}@example.test",
            username=f"commentreporta{suffix}",
            display_name="Comment Author",
            password_hash="test-only",
        )
        setup.add_all([reporter, author])
        setup.commit()
        reporter_id, author_id = reporter.id, author.id
        post = main.Post(author_id=author_id, body="Parent post", visibility="public")
        setup.add(post)
        setup.commit()
        post_id = post.id
        comment = main.Comment(
            post_id=post_id, author_id=author_id, body="Comment to report"
        )
        setup.add(comment)
        setup.commit()
        comment_id = comment.id

        # Hold the parent row: comment reporting must lock parent before child,
        # matching the parent-then-cascade deletion order.
        setup.execute(
            main.select(main.Post).where(main.Post.id == post_id).with_for_update()
        ).scalar_one()

        def signal_reporter_lock(db, user_id):
            original_lock_user(db, user_id)
            reporter_locked.set()

        monkeypatch.setattr(main, "lock_user", signal_reporter_lock)

        def submit():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, reporter_id)
                main.submit_report(
                    main.ReportIn(
                        target_type="comment",
                        target_id=comment_id,
                        reason="spam",
                        details="Parent deletion race",
                    ),
                    db,
                    actor,
                )
                outcomes.append("created")
            except main.HTTPException as exc:
                db.rollback()
                outcomes.append(("rejected", exc.status_code))
            except Exception as exc:
                db.rollback()
                outcomes.append(("unexpected", f"{type(exc).__name__}:{exc}"))
            finally:
                db.close()

        thread = threading.Thread(target=submit, daemon=True)
        thread.start()
        assert reporter_locked.wait(timeout=5), "comment report did not acquire reporter quota lock"

        # Delete the parent and let the database cascade-delete its comment.
        setup.execute(
            main.delete(main.Post).where(main.Post.id == post_id)
        )
        setup.commit()
        thread.join(timeout=10)
        assert not thread.is_alive(), "comment report transaction did not finish"
        assert outcomes == [("rejected", 404)], outcomes
        assert setup.scalar(main.select(main.func.count(main.Report.id)).where(
            main.Report.reporter_id == reporter_id,
            main.Report.target_type == "comment",
            main.Report.target_id == comment_id,
        )) == 0
    finally:
        if thread is not None:
            thread.join(timeout=5)
        try:
            if comment_id is not None:
                setup.query(main.Report).filter(
                    main.Report.target_type == "comment",
                    main.Report.target_id == comment_id,
                ).delete(synchronize_session=False)
            if reporter_id is not None:
                setup.query(main.Report).filter(
                    main.Report.reporter_id == reporter_id
                ).delete(synchronize_session=False)
                setup.query(main.User).filter(
                    main.User.id == reporter_id
                ).delete(synchronize_session=False)
            if post_id is not None:
                setup.query(main.Post).filter(
                    main.Post.id == post_id
                ).delete(synchronize_session=False)
            if author_id is not None:
                setup.query(main.User).filter(
                    main.User.id == author_id
                ).delete(synchronize_session=False)
            setup.commit()
        finally:
            setup.close()
            monkeypatch.setattr(main, "lock_user", original_lock_user)

def test_user_report_rejects_target_suspended_while_waiting_for_pair_lock(monkeypatch):
    """A user report must re-check target activity after its ordered pair lock."""
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    reporter_id = target_id = None
    pair_lock_started = threading.Event()
    outcomes = []
    original_lock_user_pair = main.lock_user_pair
    thread = None
    try:
        reporter = main.User(
            email=f"user-report-r-{suffix}@example.test",
            username=f"userreportr{suffix}",
            display_name="User Reporter",
            password_hash="test-only",
        )
        target = main.User(
            email=f"user-report-t-{suffix}@example.test",
            username=f"userreportt{suffix}",
            display_name="Report Target",
            password_hash="test-only",
        )
        setup.add_all([reporter, target])
        setup.commit()
        reporter_id, target_id = reporter.id, target.id

        # Hold the target row so the report request must wait inside its pair lock.
        setup.execute(
            main.select(main.User).where(main.User.id == target_id).with_for_update()
        ).scalar_one()

        def signal_pair_lock(db, first_id, second_id):
            pair_lock_started.set()
            return original_lock_user_pair(db, first_id, second_id)

        monkeypatch.setattr(main, "lock_user_pair", signal_pair_lock)

        def submit():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, reporter_id)
                main.submit_report(
                    main.ReportIn(
                        target_type="user",
                        target_id=target_id,
                        reason="harassment",
                        details="Target suspension race",
                    ),
                    db,
                    actor,
                )
                outcomes.append("created")
            except main.HTTPException as exc:
                db.rollback()
                outcomes.append(("rejected", exc.status_code))
            except Exception as exc:
                db.rollback()
                outcomes.append(("unexpected", f"{type(exc).__name__}:{exc}"))
            finally:
                db.close()

        thread = threading.Thread(target=submit, daemon=True)
        thread.start()
        assert pair_lock_started.wait(timeout=5), "user report did not attempt its pair lock"

        # Commit suspension while the report waits for the target row.
        target.is_active = False
        setup.commit()

        thread.join(timeout=10)
        assert not thread.is_alive(), "user report transaction did not finish"
        assert outcomes == [("rejected", 404)], outcomes
        assert setup.scalar(main.select(main.func.count(main.Report.id)).where(
            main.Report.reporter_id == reporter_id,
            main.Report.target_type == "user",
            main.Report.target_id == target_id,
        )) == 0
    finally:
        if thread is not None:
            thread.join(timeout=5)
        try:
            if reporter_id is not None:
                setup.query(main.Report).filter(
                    main.Report.reporter_id == reporter_id
                ).delete(synchronize_session=False)
                setup.query(main.User).filter(
                    main.User.id == reporter_id
                ).delete(synchronize_session=False)
            if target_id is not None:
                setup.query(main.User).filter(
                    main.User.id == target_id
                ).delete(synchronize_session=False)
            setup.commit()
        finally:
            setup.close()
            monkeypatch.setattr(main, "lock_user_pair", original_lock_user_pair)

def test_concurrent_action_and_dismiss_cannot_leave_report_and_target_inconsistent(monkeypatch):
    """Only the winning moderator decision may change the reported post."""
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    moderator_id = reporter_id = author_id = post_id = report_id = None
    threads = []
    outcomes = []
    try:
        moderator = main.User(
            email=f"moderator-decision-{suffix}@example.test",
            username=f"moddecision{suffix}",
            display_name="Moderator Decision",
            password_hash="test-only",
        )
        reporter = main.User(
            email=f"decision-reporter-{suffix}@example.test",
            username=f"decisionreporter{suffix}",
            display_name="Decision Reporter",
            password_hash="test-only",
        )
        author = main.User(
            email=f"decision-author-{suffix}@example.test",
            username=f"decisionauthor{suffix}",
            display_name="Decision Author",
            password_hash="test-only",
        )
        setup.add_all([moderator, reporter, author])
        setup.commit()
        moderator_id, reporter_id, author_id = moderator.id, reporter.id, author.id
        post = main.Post(
            author_id=author_id, body="Post under concurrent review", visibility="public"
        )
        setup.add(post)
        setup.commit()
        post_id = post.id
        report = main.Report(
            reporter_id=reporter_id,
            target_type="post",
            target_id=post_id,
            reason="spam",
            details="Conflicting moderator decisions",
            status="pending",
        )
        setup.add(report)
        setup.commit()
        report_id = report.id
        monkeypatch.setenv("COMMUNITY_MODERATOR_USER_IDS", str(moderator_id))

        barrier = threading.Barrier(2)

        def review(decision):
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, moderator_id)
                barrier.wait(timeout=10)
                result = main.review_report(
                    report_id,
                    main.ReportReviewIn(status=decision, note=f"Concurrent {decision}"),
                    db,
                    actor,
                )
                outcomes.append(("accepted", decision, result["status"]))
            except main.HTTPException as exc:
                db.rollback()
                outcomes.append(("rejected", decision, exc.status_code))
            except Exception as exc:
                db.rollback()
                outcomes.append(("unexpected", decision, f"{type(exc).__name__}:{exc}"))
            finally:
                db.close()

        threads = [
            threading.Thread(target=review, args=("actioned",), daemon=True),
            threading.Thread(target=review, args=("dismissed",), daemon=True),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)

        assert all(not thread.is_alive() for thread in threads), "moderator decisions did not finish"
        accepted = [item for item in outcomes if item[0] == "accepted"]
        rejected = [item for item in outcomes if item[0] == "rejected"]
        assert len(accepted) == 1, outcomes
        assert len(rejected) == 1 and rejected[0][2] == 409, outcomes
        assert not any(item[0] == "unexpected" for item in outcomes), outcomes

        setup.expire_all()
        final_report = setup.get(main.Report, report_id)
        final_post = setup.get(main.Post, post_id)
        assert final_report.status == accepted[0][1]
        assert final_post.moderation_hidden is (final_report.status == "actioned")
        assert setup.scalar(main.select(main.func.count(main.ReportAudit.id)).where(
            main.ReportAudit.report_id == report_id
        )) == 1
    finally:
        for thread in threads:
            thread.join(timeout=5)
        try:
            if report_id is not None:
                setup.query(main.ReportAudit).filter(
                    main.ReportAudit.report_id == report_id
                ).delete(synchronize_session=False)
                setup.query(main.Report).filter(
                    main.Report.id == report_id
                ).delete(synchronize_session=False)
            if post_id is not None:
                setup.query(main.Post).filter(
                    main.Post.id == post_id
                ).delete(synchronize_session=False)
            for user_id in (moderator_id, reporter_id, author_id):
                if user_id is not None:
                    setup.query(main.User).filter(
                        main.User.id == user_id
                    ).delete(synchronize_session=False)
            setup.commit()
        finally:
            setup.close()

def test_post_report_rejects_reporter_suspended_while_waiting_for_quota_lock(monkeypatch):
    """A reporter suspended during quota-lock wait must not submit a post report."""
    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    reporter_id = author_id = post_id = None
    lock_attempted = threading.Event()
    outcomes = []
    original_lock_user = main.lock_user
    thread = None
    try:
        reporter = main.User(
            email=f"post-report-r-{suffix}@example.test",
            username=f"postreportr{suffix}",
            display_name="Post Reporter",
            password_hash="test-only",
        )
        author = main.User(
            email=f"post-report-a-{suffix}@example.test",
            username=f"postreporta{suffix}",
            display_name="Post Author",
            password_hash="test-only",
        )
        setup.add_all([reporter, author])
        setup.commit()
        reporter_id, author_id = reporter.id, author.id
        post = main.Post(
            author_id=author_id, body="Post to report", visibility="public"
        )
        setup.add(post)
        setup.commit()
        post_id = post.id

        setup.execute(
            main.select(main.User).where(main.User.id == reporter_id).with_for_update()
        ).scalar_one()

        def signal_lock_attempt(db, user_id):
            lock_attempted.set()
            return original_lock_user(db, user_id)

        monkeypatch.setattr(main, "lock_user", signal_lock_attempt)

        def submit():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, reporter_id)
                main.submit_report(
                    main.ReportIn(
                        target_type="post",
                        target_id=post_id,
                        reason="spam",
                        details="Reporter suspension race",
                    ),
                    db,
                    actor,
                )
                outcomes.append("created")
            except main.HTTPException as exc:
                db.rollback()
                outcomes.append(("rejected", exc.status_code))
            except Exception as exc:
                db.rollback()
                outcomes.append(("unexpected", f"{type(exc).__name__}:{exc}"))
            finally:
                db.close()

        thread = threading.Thread(target=submit, daemon=True)
        thread.start()
        assert lock_attempted.wait(timeout=5), "report did not attempt reporter quota lock"

        reporter.is_active = False
        setup.commit()
        thread.join(timeout=10)
        assert not thread.is_alive(), "report transaction did not finish"
        assert outcomes == [("rejected", 401)], outcomes
        assert setup.scalar(main.select(main.func.count(main.Report.id)).where(
            main.Report.reporter_id == reporter_id,
            main.Report.target_type == "post",
            main.Report.target_id == post_id,
        )) == 0
    finally:
        if thread is not None:
            thread.join(timeout=5)
        try:
            if reporter_id is not None:
                setup.query(main.Report).filter(
                    main.Report.reporter_id == reporter_id
                ).delete(synchronize_session=False)
                setup.query(main.User).filter(
                    main.User.id == reporter_id
                ).delete(synchronize_session=False)
            if post_id is not None:
                setup.query(main.Post).filter(
                    main.Post.id == post_id
                ).delete(synchronize_session=False)
            if author_id is not None:
                setup.query(main.User).filter(
                    main.User.id == author_id
                ).delete(synchronize_session=False)
            setup.commit()
        finally:
            setup.close()
            monkeypatch.setattr(main, "lock_user", original_lock_user)


def test_concurrent_account_token_consumption_succeeds_exactly_once():
    """Two PostgreSQL transactions race for one token; only one may consume it."""
    from account_token_lifecycle import issue_account_token, consume_account_token

    suffix = uuid.uuid4().hex[:12]
    setup = main.SessionLocal()
    user_id = None
    raw = None
    try:
        user = main.User(
            email=f"token-race-{suffix}@example.test",
            username=f"tokenrace{suffix}",
            display_name="Token Race",
            password_hash="test-only",
        )
        setup.add(user)
        setup.commit()
        user_id = user.id
        raw = issue_account_token(
            setup, user, main.AccountToken, "verify_email"
        )
        setup.commit()

        barrier = threading.Barrier(2)
        outcomes = []

        def consume():
            db = main.SessionLocal()
            try:
                barrier.wait(timeout=10)
                result = consume_account_token(
                    db, raw, main.AccountToken, main.User, "verify_email"
                )
                if result is None:
                    db.rollback()
                    outcomes.append("rejected")
                else:
                    db.commit()
                    outcomes.append("consumed")
            except Exception as exc:
                db.rollback()
                outcomes.append(f"unexpected:{type(exc).__name__}:{exc}")
            finally:
                db.close()

        threads = [threading.Thread(target=consume, daemon=True) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        assert all(not thread.is_alive() for thread in threads), "token consumers did not finish"
        assert sorted(outcomes) == ["consumed", "rejected"]
        refreshed = setup.get(main.User, user_id)
        setup.refresh(refreshed)
        assert refreshed.email_verified is True
    finally:
        try:
            if user_id is not None:
                setup.query(main.AccountToken).filter(
                    main.AccountToken.user_id == user_id
                ).delete(synchronize_session=False)
                setup.query(main.User).filter(main.User.id == user_id).delete(
                    synchronize_session=False
                )
                setup.commit()
        finally:
            setup.close()


def test_concurrent_account_deletion_is_atomic_and_preserves_report_audit_history():
    """PostgreSQL row locks serialize deletion; both callers observe one tombstone."""
    suffix = uuid.uuid4().hex[:10]
    setup = main.SessionLocal()
    user_id = peer_id = report_id = post_id = replacement_id = None
    original_email = f"delete-race-{suffix}@example.test"
    original_username = f"deleterace{suffix}"
    password = "postgres-delete-password-123"
    try:
        user = main.User(
            email=original_email,
            username=original_username,
            display_name="Deletion Race",
            password_hash=main.password_hash.hash(password),
            email_verified=True,
        )
        peer = main.User(
            email=f"delete-peer-{suffix}@example.test",
            username=f"deletepeer{suffix}",
            display_name="Deletion Peer",
            password_hash="test-only",
        )
        setup.add_all([user, peer])
        setup.commit()
        user_id, peer_id = user.id, peer.id

        post = main.Post(author_id=user_id, body="Must be removed", visibility="public")
        setup.add(post)
        setup.commit()
        post_id = post.id
        report = main.Report(
            reporter_id=user_id,
            target_type="user",
            target_id=peer_id,
            reason="privacy",
            details="Retained report evidence",
            status="reviewed",
        )
        setup.add(report)
        setup.commit()
        report_id = report.id
        setup.add(main.ReportAudit(
            report_id=report_id,
            moderator_id=user_id,
            previous_status="pending",
            new_status="reviewed",
            note="Retained moderator audit",
        ))
        sent = main.DirectMessage(sender_id=user_id, recipient_id=peer_id, body="erase this")
        received = main.DirectMessage(sender_id=peer_id, recipient_id=user_id, body="keep this")
        setup.add_all([sent, received])
        setup.commit()
        sent_id, received_id = sent.id, received.id

        barrier = threading.Barrier(2)
        outcomes = []

        def delete_account():
            db = main.SessionLocal()
            try:
                actor = db.get(main.User, user_id)
                barrier.wait(timeout=10)
                response = main.delete_my_account(
                    main.DeleteAccountIn(current_password=password), db, actor
                )
                outcomes.append(("deleted", response.status_code))
            except Exception as exc:
                db.rollback()
                outcomes.append(("unexpected", f"{type(exc).__name__}:{exc}"))
            finally:
                db.close()

        threads = [threading.Thread(target=delete_account, daemon=True) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        assert all(not thread.is_alive() for thread in threads), "deletion transactions did not finish"
        assert outcomes.count(("deleted", 204)) == 2, outcomes
        assert not any(item[0] == "unexpected" for item in outcomes), outcomes

        setup.expire_all()
        tombstone = setup.get(main.User, user_id)
        assert tombstone.deleted_at is not None and tombstone.is_active is False
        assert setup.get(main.Post, post_id) is None
        assert setup.get(main.Report, report_id).reporter_id == user_id
        assert setup.scalar(main.select(main.func.count(main.ReportAudit.id)).where(
            main.ReportAudit.report_id == report_id,
            main.ReportAudit.moderator_id == user_id,
        )) == 1
        assert setup.get(main.DirectMessage, sent_id).body == "[تم حذف محتوى الرسالة]"
        assert setup.get(main.DirectMessage, received_id).body == "keep this"

        # The former public identifiers are released only after the transaction commits.
        replacement = main.User(
            email=original_email,
            username=original_username,
            display_name="Replacement Account",
            password_hash=main.password_hash.hash("replacement-password-123"),
        )
        setup.add(replacement)
        setup.commit()
        replacement_id = replacement.id
    finally:
        try:
            if report_id is not None:
                setup.query(main.ReportAudit).filter(
                    main.ReportAudit.report_id == report_id
                ).delete(synchronize_session=False)
                setup.query(main.Report).filter(
                    main.Report.id == report_id
                ).delete(synchronize_session=False)
            if user_id is not None or peer_id is not None:
                ids = [x for x in (user_id, peer_id) if x is not None]
                setup.query(main.DirectMessage).filter(
                    main.or_(
                        main.DirectMessage.sender_id.in_(ids),
                        main.DirectMessage.recipient_id.in_(ids),
                    )
                ).delete(synchronize_session=False)
            if post_id is not None:
                setup.query(main.Post).filter(main.Post.id == post_id).delete(synchronize_session=False)
            for uid in (replacement_id, user_id, peer_id):
                if uid is not None:
                    setup.query(main.User).filter(main.User.id == uid).delete(synchronize_session=False)
            setup.commit()
        finally:
            setup.close()


def test_concurrent_general_api_rate_limit_requests_share_one_postgres_window():
    """PostgreSQL advisory locks prevent simultaneous requests from exceeding a shared IP quota."""
    remote_host=f"rate-limit-race-{uuid.uuid4().hex}"
    keys=main.api_rate_limit_keys(remote_host,False)
    original_limit=main.API_RATE_LIMIT_ALL
    main.API_RATE_LIMIT_ALL=1
    barrier=threading.Barrier(2)
    outcomes=[]
    threads=[]
    setup=main.SessionLocal()
    try:
        setup.query(main.ApiRateLimit).filter(main.ApiRateLimit.bucket_key.in_(keys)).delete(synchronize_session=False)
        setup.commit()

        def submit():
            db=main.SessionLocal()
            try:
                barrier.wait(timeout=10)
                allowed=main.enforce_api_rate_limit(db,remote_host,False)
                outcomes.append("allowed" if allowed else "limited")
            except Exception as exc:
                db.rollback()
                outcomes.append(f"unexpected:{type(exc).__name__}:{exc}")
            finally:
                db.close()

        threads=[threading.Thread(target=submit,daemon=True) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        assert all(not thread.is_alive() for thread in threads), "rate-limit transactions did not finish"
        assert sorted(outcomes)==["allowed","limited"], outcomes
        assert setup.scalar(main.select(main.func.count(main.ApiRateLimit.id)).where(
            main.ApiRateLimit.bucket_key.in_(keys)
        ))==1
    finally:
        for thread in threads:
            thread.join(timeout=5)
        setup.query(main.ApiRateLimit).filter(main.ApiRateLimit.bucket_key.in_(keys)).delete(synchronize_session=False)
        setup.commit()
        setup.close()
        main.API_RATE_LIMIT_ALL=original_limit

