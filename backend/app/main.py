from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .api.routes import router
from .api.documents import router as documents_router
from .api.engines import router as engines_router
from .api.pipeline import router as pipeline_router
from .api.deliverables import router as deliverables_router
from .db.session import init_db, make_engine, make_session_factory


def create_app(db_url: str | None = None) -> FastAPI:
    app = FastAPI(title="DRISHTI — AU Bank DCM Workbench", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    engine = make_engine(db_url)
    init_db(engine)
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.include_router(router)
    app.include_router(documents_router)
    app.include_router(engines_router)
    app.include_router(pipeline_router)
    app.include_router(deliverables_router)
    return app


app = create_app()
