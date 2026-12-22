"""Load the verified challenge catalogue. Only the two catalogue files enter the DB."""
import argparse
import hashlib
import json
import urllib.request
import zipfile
from collections import Counter
from pathlib import Path

from .database import connect, counts, dishes, restaurants, schema

URL = "https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip"
SHA256 = "c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f"
ARCHIVE = Path("data/twiggy.zip")


def verify(data):
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Expected the original Twiggy Genie v1 ZIP")


def read_catalogue(path):
    verify(path.read_bytes())
    with zipfile.ZipFile(path) as source:
        stores, menu = [json.loads(source.read(f"twiggy_genie_v1/{key}.json"))
                        for key in ("restaurants", "dishes")]
    expected = {f"R{i:03}" for i in range(1, 121)}
    if len(stores) != 120 or {r["id"] for r in stores} != expected:
        raise ValueError("Unexpected restaurant IDs")
    if Counter(d["restaurant_id"] for d in menu) != {key: 25 for key in expected}:
        raise ValueError("Every restaurant must have 25 dishes")
    if {d["id"] for d in menu} != {f"D{i:04}" for i in range(1, 3001)}:
        raise ValueError("Unexpected dish IDs")
    return stores, menu


def seed(engine, path=ARCHIVE):
    stores, menu = read_catalogue(path)
    if engine.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif engine.dialect.name == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        raise ValueError("Use PostgreSQL or SQLite")
    with engine.begin() as conn:
        schema.create_all(conn)
        for table, rows in [(restaurants, stores), (dishes, menu)]:
            # Batch multi-row upserts so remote PostgreSQL seeding finishes in seconds instead of thousands of round trips.
            for start in range(0, len(rows), 500):
                stmt = insert(table).values(rows[start:start + 500])
                changes = {c.name: stmt.excluded[c.name] for c in table.c if c.name != "id"}
                conn.execute(stmt.on_conflict_do_update(index_elements=["id"], set_=changes))
        result = counts(conn)
        if result != {"restaurants": 120, "dishes": 3000}:
            raise ValueError("Unexpected extra rows. Check the target database.")
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--download-only", action="store_true")
    args = parser.parse_args()
    if (args.download or args.download_only) and not ARCHIVE.exists():
        with urllib.request.urlopen(URL, timeout=30) as response:
            data = response.read(1_000_000)
        verify(data)
        ARCHIVE.parent.mkdir(exist_ok=True)
        ARCHIVE.write_bytes(data)
    if args.download_only:
        read_catalogue(ARCHIVE)
    else:
        print(seed(connect()))
