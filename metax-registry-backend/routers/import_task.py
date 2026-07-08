"""缓存加载任务 API"""

import asyncio
import json
from datetime import datetime

from fastapi import APIRouter, HTTPException

from database import get_db
from models.schemas import CacheLoadRequest, ImportTask
from services.importer import (
    import_to_registry,
    create_task_id,
    register_task,
    cancel_task,
    get_active_task,
)

router = APIRouter(tags=["cache-load"])


@router.post("/cache-load", response_model=ImportTask)
async def create_cache_load_task(req: CacheLoadRequest):
    """创建缓存加载任务（懒加载到 Registry）"""
    if not req.files:
        raise HTTPException(status_code=400, detail="文件列表不能为空")

    db = await get_db()
    task_id = create_task_id()

    # 验证文件存在性
    existing = []
    for filepath in req.files:
        row = await db.execute_fetchall(
            "SELECT id, filepath FROM archive_files WHERE filepath = ? AND status != 'deleted'",
            (filepath,),
        )
        if row:
            existing.append(filepath)

    if not existing:
        raise HTTPException(status_code=400, detail="没有可导入的有效文件")

    # 写入任务记录
    await db.execute(
        """INSERT INTO import_tasks
           (task_id, status, files, target_repo, tag, dry_run, created_at, updated_at)
           VALUES (?, 'pending', ?, ?, ?, ?, ?, ?)""",
        (
            task_id,
            json.dumps(existing, ensure_ascii=False),
            req.target_repo,
            req.tag,
            req.dry_run,
            datetime.now().isoformat(),
            datetime.now().isoformat(),
        ),
    )
    await db.commit()

    # 启动后台任务
    task = asyncio.create_task(import_to_registry(task_id))
    register_task(task_id, task)

    return ImportTask(
        task_id=task_id,
        status="pending",
        progress=0,
        created_at=datetime.now(),
    )


@router.get("/tasks", response_model=list[ImportTask])
async def list_tasks():
    """列出所有任务"""
    db = await get_db()
    rows = await db.execute_fetchall(
        "SELECT task_id, status, progress, current_file, error, created_at FROM import_tasks ORDER BY created_at DESC"
    )

    return [
        ImportTask(
            task_id=r["task_id"],
            status=r["status"],
            progress=r["progress"] or 0,
            current_file=r["current_file"],
            error=r["error"],
            created_at=r["created_at"],
        )
        for r in rows
    ]


@router.get("/tasks/{task_id}")
async def get_task_detail(task_id: str):
    """查询任务进度（含详细信息）"""
    db = await get_db()
    row = await db.execute_fetchall(
        "SELECT * FROM import_tasks WHERE task_id = ?", (task_id,)
    )
    if not row:
        raise HTTPException(status_code=404, detail="任务不存在")

    r = dict(row[0])
    result = None
    if r.get("result"):
        try:
            result = json.loads(r["result"])
        except json.JSONDecodeError:
            result = r["result"]

    return {
        "task_id": r["task_id"],
        "status": r["status"],
        "files": json.loads(r["files"]) if r.get("files") else [],
        "target_repo": r["target_repo"],
        "tag": r["tag"],
        "dry_run": bool(r.get("dry_run", False)),
        "progress": r["progress"] or 0,
        "current_file": r["current_file"],
        "result": result,
        "error": r["error"],
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }


@router.post("/tasks/{task_id}/cancel", response_model=ImportTask)
async def cancel_import_task(task_id: str):
    """取消任务"""
    db = await get_db()
    row = await db.execute_fetchall(
        "SELECT task_id, status, progress, current_file, error, created_at FROM import_tasks WHERE task_id = ?",
        (task_id,),
    )
    if not row:
        raise HTTPException(status_code=404, detail="任务不存在")

    r = dict(row[0])
    if r["status"] in ("completed", "failed", "cancelled"):
        raise HTTPException(status_code=400, detail=f"任务已处于 {r['status']} 状态，无法取消")

    # 取消后台任务
    cancel_task(task_id)

    # 更新数据库状态
    await db.execute(
        "UPDATE import_tasks SET status='cancelled', updated_at=? WHERE task_id=?",
        (datetime.now().isoformat(), task_id),
    )
    await db.commit()

    return ImportTask(
        task_id=task_id,
        status="cancelled",
        progress=r["progress"] or 0,
        current_file=r["current_file"],
        error=r["error"],
        created_at=r["created_at"],
    )
