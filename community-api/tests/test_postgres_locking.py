"""PostgreSQL-only integration checks for relationship row-lock serialization.

Run against a disposable PostgreSQL database. SQLite cannot validate FOR UPDATE.
"""
import os
import threading
import uuid

import pytest

os.environ.setdefault("COMMUNITY_JWT_SECRET", "postgres-integration-test-secret-at-least-32-bytes")
DATABASE_URL = os.environ.get("DATABASE_URL", "")
if not DATABASE_URL.startswith(("postgresql://", "postgresql+psycopg://", "postgres://")):
    pytest.skip("PostgreSQL DATABASE_URL is required", allow_module_level=True)

import main


@pytest.fixture(scope="module", autouse=True)
def create_schema():
    main.Base.metadata.create_all(bind=main.engine)
    yield
    # The CI job provisions a disposable database; leave schema cleanup to it.


def test_lock_user_pair_serializes_independent_transactions():
    suffix = uuid.uuid4().hex[:12]
    db = main.SessionLocal()
    first_id = second_id = None
    release_first = threading.Event()
    second_attempting = threading.Event()
    second_acquired = threading.Event()
    worker_errors = []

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
            release_first.set()
            # Release is observed by the first transaction's context exit below.
        worker.join(timeout=5)
        assert not worker.is_alive(), "contending transaction did not finish"
        assert not worker_errors, f"contending transaction failed: {worker_errors!r}"
        assert second_acquired.is_set(), "second transaction never acquired the released pair"
    finally:
        release_first.set()
        # The transaction above exits immediately after this block; cleanup
        # runs only after all lock holders have completed.
        try:
            if first_id is not None and second_id is not None:
                db.query(main.User).filter(main.User.id.in_([first_id, second_id])).delete(synchronize_session=False)
                db.commit()
        finally:
            db.close()
