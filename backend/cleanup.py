"""Remove expired sessions, previews, invitations, and unused anonymous accounts."""
from .auth import cleanup_expired
from .database import connect


if __name__ == "__main__":
    engine = connect()
    try:
        with engine.begin() as conn:
            print(cleanup_expired(conn))
    finally:
        engine.dispose()
