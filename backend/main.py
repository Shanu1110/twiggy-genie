from contextlib import asynccontextmanager
import os
import re

from fastapi import FastAPI, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from . import auth, routes, chat, bonus
from .mcp_server import create_mcp
from .database import connect, counts, dishes, restaurants


def create_app(engine=None):
    db = engine or connect()
    server, gateway = create_mcp(db)

    @asynccontextmanager
    async def lifespan(app):
        async with server.session_manager.run():
            yield

    app = FastAPI(title="Twiggy Genie", version="1.0.0", lifespan=lifespan)
    app.add_route("/mcp", gateway, include_in_schema=False)

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Content-Security-Policy",
            "frame-ancestors 'none'; base-uri 'self'; object-src 'none'",
        )
        return response

    app.state.db = db
    app.include_router(auth.router)
    app.include_router(routes.router)
    app.include_router(chat.router)
    app.include_router(bonus.router)

    @app.get("/health")
    def health(response: Response):
        revision = os.getenv("RENDER_GIT_COMMIT", "")
        if re.fullmatch("[a-f0-9]{40}", revision):
            response.headers["X-Twiggy-Revision"] = revision
        response.headers["Cache-Control"] = "no-store"
        try:
            with db.connect() as conn:
                result = counts(conn)
        except SQLAlchemyError:
            raise HTTPException(503, "Database unavailable or not seeded") from None
        if result != {"restaurants": 120, "dishes": 3000}:
            raise HTTPException(503, "Incomplete catalogue")
        return {"status": "ok", **result}

    @app.get("/api/restaurants")
    def listings(city: str | None = None, cuisine: str | None = None,
                 open_only: bool = True):
        # Free-form supplier descriptions stay outside the tool and chat context.
        stmt = select(*(c for c in restaurants.c if c.name != "description"))
        if city:
            stmt = stmt.where(restaurants.c.city == city.strip().title())
        if cuisine:
            stmt = stmt.where(restaurants.c.cuisine == cuisine.strip().title())
        if open_only:
            stmt = stmt.where(restaurants.c.is_open.is_(True))
        with db.connect() as conn:
            return [dict(r) for r in conn.execute(stmt.order_by(restaurants.c.id)).mappings()]

    @app.get("/api/restaurants/{restaurant_id}/menu")
    def menu(restaurant_id: str):
        with db.connect() as conn:
            available = conn.scalar(select(restaurants.c.is_open).where(
                restaurants.c.id == restaurant_id))
            if available is None:
                raise HTTPException(404, "Restaurant not found")
            rows = conn.execute(select(dishes).where(
                dishes.c.restaurant_id == restaurant_id).order_by(dishes.c.id)).mappings()
            return {"restaurant_id": restaurant_id, "is_open": available,
                    "items": [dict(row) for row in rows]}

    return app


app = create_app()
