from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from routers import archive, import_task, system
from database import init_db, close_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    await init_db()
    yield
    await close_db()


app = FastAPI(title="Metax Registry Backend", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(archive.router, prefix="/api")
app.include_router(import_task.router, prefix="/api")
app.include_router(system.router, prefix="/api")


@app.get("/")
async def root():
    """健康检查端点"""
    return {"status": "ok", "service": "metax-registry-backend", "version": "1.0.0"}


if __name__ == "__main__":
    import uvicorn
    from config import settings
    uvicorn.run(app, host="0.0.0.0", port=settings.PORT)
