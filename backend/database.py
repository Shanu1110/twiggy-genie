import os

from sqlalchemy import (
    JSON, Boolean, CheckConstraint, Column, Float, ForeignKey, Integer,
    MetaData, String, Table, create_engine, event, func, select,
)


def connect(url=None):
    target = url or os.getenv("DATABASE_URL", "sqlite:///twiggy.db")
    options = {"pool_pre_ping": True}
    if target.startswith(("postgresql", "postgres")):
        # Recycle idle connections for serverless PostgreSQL (e.g., Neon) and bound pool size.
        options.update(pool_size=5, max_overflow=5, pool_recycle=300)
    db = create_engine(target, **options)
    if db.dialect.name == "sqlite":
        @event.listens_for(db, "connect")
        def enable_fk(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
    return db


schema = MetaData()
restaurants = Table(
    "restaurants", schema,
    Column("id", String, primary_key=True),
    Column("name", String, nullable=False),
    Column("city", String, index=True, nullable=False),
    Column("cuisine", String, nullable=False),
    Column("description", String, nullable=False),
    Column("lat", Float, nullable=False),
    Column("lng", Float, nullable=False),
    Column("rating", Float, nullable=False),
    Column("open_hours", String, nullable=False),
    Column("is_open", Boolean, nullable=False),
    Column("price_band", Integer, nullable=False),
    CheckConstraint("rating BETWEEN 0 AND 5 AND price_band BETWEEN 1 AND 4"),
    CheckConstraint("lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180"),
)
dishes = Table(
    "dishes", schema,
    Column("id", String, primary_key=True),
    Column("restaurant_id", ForeignKey("restaurants.id"), index=True, nullable=False),
    Column("name", String, nullable=False),
    Column("veg_type", String, nullable=False),
    Column("jain_friendly", Boolean, nullable=False),
    Column("spice_level", Integer, nullable=False),
    Column("allergens", JSON, nullable=False),
    Column("price", Integer, nullable=False),
    Column("prep_minutes", Integer, nullable=False),
    Column("rating", Float, nullable=False),
    CheckConstraint("veg_type IN ('veg','egg','nonveg')"),
    CheckConstraint("NOT jain_friendly OR veg_type = 'veg'"),
    CheckConstraint("price > 0 AND prep_minutes > 0"),
    CheckConstraint("spice_level BETWEEN 0 AND 5 AND rating BETWEEN 0 AND 5"),
)


def counts(conn):
    return {table.name: conn.scalar(select(func.count()).select_from(table))
            for table in (restaurants, dishes)}


# A single active cart per account. User row locks serialize edits and checkout.
users = Table(
    "users", schema,
    Column("id", String, primary_key=True),
    Column("email", String, unique=True),
    Column("password_hash", String),
    Column("profile", JSON, nullable=False),
    Column("cart", JSON, nullable=False, default=dict),
    Column("version", Integer, nullable=False, default=0),
)

sessions = Table(
    "sessions", schema,
    Column("digest", String, primary_key=True),
    Column("user_id", ForeignKey("users.id"), nullable=False, index=True),
    Column("expires", Integer, nullable=False),
)

previews = Table(
    "previews", schema,
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("digest", String, unique=True, nullable=False),
    Column("version", Integer, nullable=False),
    Column("snapshot", JSON, nullable=False),
    Column("expires", Integer, nullable=False),
    Column("second_step", Boolean, nullable=False),
)

orders = Table(
    "orders", schema,
    Column("id", String, primary_key=True),
    Column("user_id", ForeignKey("users.id"), index=True, nullable=False),
    Column("snapshot", JSON, nullable=False),
    Column("placed_at", Integer, nullable=False),
    Column("cancelled", Boolean, nullable=False, default=False),
)

conversations = Table(
    "conversations", schema,
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("memory", JSON, nullable=False),
    Column("lease", String, nullable=False),
    Column("busy_until", Integer, nullable=False),
)

invitations = Table(
    "invitations", schema,
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    Column("digest", String, nullable=False, unique=True),
    Column("restaurant_id", ForeignKey("restaurants.id"), nullable=False),
    Column("expires", Integer, nullable=False),
)
