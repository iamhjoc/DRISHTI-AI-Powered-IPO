from fastapi import FastAPI
from .api.routes import router
from .db.session import init_db, make_engine, make_session_factory


def create_app(db_url: str | None = None) -> FastAPI:
    app = FastAPI(title="DRISHTI — AU Bank DCM Workbench", version="0.1.0")
    engine = make_engine(db_url)
    init_db(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.include_router(router)
    return app


app = create_app()
