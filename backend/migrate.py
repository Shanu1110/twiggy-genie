"""Copy account data once to a freshly seeded database, without logging row contents."""
import os

from sqlalchemy import Column, Integer, MetaData, Table, select

from .database import connect, users, sessions, previews, orders, conversations, invitations

ACCOUNT_TABLES = (users, sessions, previews, orders, conversations, invitations)
checkpoint = Table("account_import", MetaData(), Column("version", Integer, primary_key=True))


def migrate(source_url, target):
    with target.begin() as dst:
        if dst.dialect.name == "postgresql":
            dst.exec_driver_sql("SELECT pg_advisory_xact_lock(7183029)")
        checkpoint.create(dst, checkfirst=True)
        if dst.scalar(select(checkpoint.c.version)) == 1:
            return "Already imported"
        if dst.execute(select(users.c.id).limit(1)).first():
            raise ValueError("Target contains accounts. Refusing to merge unrelated databases.")
        src_db = connect(source_url)
        try:
            with src_db.begin() as src:
                if src.dialect.name == "postgresql":
                    src.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                for table in ACCOUNT_TABLES:
                    rows = src.execute(select(table)).mappings()
                    for batch in rows.partitions(100):
                        dst.execute(table.insert(), [dict(row) for row in batch])
            dst.execute(checkpoint.insert().values(version=1))
        finally:
            src_db.dispose()
    return "Account import complete"


if __name__ == "__main__":
    try:
        print(migrate(os.environ["IMPORT_FROM"], connect()))
    except Exception as exc:
        raise SystemExit(f"Import aborted ({type(exc).__name__}). Check both databases.") from None
