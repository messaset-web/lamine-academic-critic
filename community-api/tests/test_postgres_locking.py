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
