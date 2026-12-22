import pytest
from sqlalchemy import select
from backend.database import connect, users, orders
from backend.seed import seed
from backend.migrate import migrate


def test_import_once(tmp_path):
    source = connect(f"sqlite:///{tmp_path}/before.db")
    dest = connect(f"sqlite:///{tmp_path}/after.db")
    for db in (source, dest):
        seed(db)
    with source.begin() as conn:
        conn.execute(users.insert().values(id="demo", profile={"city":"Pune"}, cart={"D0001":1}))
        conn.execute(orders.insert().values(id="o", user_id="demo", snapshot={"total":343}, placed_at=100))
    assert migrate(str(source.url), dest) == "Account import complete"
    with dest.begin() as conn:
        assert conn.scalar(select(orders.c.snapshot)) == {"total":343}
        assert conn.scalar(select(users.c.cart)) == {"D0001":1}
        conn.execute(users.update().values(cart={}))
    assert migrate("unreachable://", dest) == "Already imported"
    with dest.connect() as conn:
        assert conn.scalar(select(users.c.cart)) == {}
    with pytest.raises(ValueError, match="Target contains accounts"):
        migrate(str(dest.url), source)
    source.dispose()
    dest.dispose()
