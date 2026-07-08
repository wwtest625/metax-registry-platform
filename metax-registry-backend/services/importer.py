"""Registry 缓存加载逻辑 — 将 tar 文件懒加载到 Docker Registry 缓存"""

import asyncio
import json
import shutil
import uuid
from datetime import datetime, timedelta
from typing import Optional

from config import settings
from database import get_db


# 运行中的任务跟踪
_active_tasks: dict[str, asyncio.Task] = {}


async def check_skopeo() -> bool:
    """检查 skopeo 是否可用"""
    try:
        proc = await asyncio.create_subprocess_exec(
            "skopeo", "--version",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await proc.wait()
        return proc.returncode == 0
    except FileNotFoundError:
        return False


async def _run_command(cmd: list[str]) -> tuple[int, str, str]:
    """执行命令并返回 (returncode, stdout, stderr)"""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    return proc.returncode, stdout.decode(errors="replace"), stderr.decode(errors="replace")


async def _import_with_skopeo(filepath: str, repo: str, tag: str) -> tuple[bool, str]:
    """使用 skopeo 导入镜像到 Registry 缓存"""
    registry_url = settings.REGISTRY_URL.rstrip("/")
    dest = f"{registry_url}/{repo}:{tag}"
    cmd = [
        "skopeo", "copy",
        f"docker-archive:{filepath}",
        f"docker://{dest}",
        "--dest-tls-verify=false",
    ]
    returncode, stdout, stderr = await _run_command(cmd)
    if returncode == 0:
        return True, f"skopeo 导入成功: {dest}"
    else:
        return False, f"skopeo 导入失败: {stderr}"


async def _import_with_docker(filepath: str, repo: str, tag: str) -> tuple[bool, str]:
    """使用 docker load/tag/push 导入镜像（降级方案）"""
    registry_url = settings.REGISTRY_URL.rstrip("/")

    # docker load
    rc, stdout, stderr = await _run_command(["docker", "load", "-i", filepath])
    if rc != 0:
        return False, f"docker load 失败: {stderr}"

    # 从输出中解析镜像名
    loaded_image = stdout.strip()
    if not loaded_image:
        return False, "无法从 docker load 输出中解析镜像名"

    # docker tag
    dest = f"{registry_url}/{repo}:{tag}"
    rc, _, stderr = await _run_command(["docker", "tag", loaded_image, dest])
    if rc != 0:
        return False, f"docker tag 失败: {stderr}"

    # docker push
    rc, _, stderr = await _run_command(["docker", "push", dest])
    if rc != 0:
        return False, f"docker push 失败: {stderr}"

    # 清理本地镜像
    await _run_command(["docker", "rmi", loaded_image, dest])

    return True, f"docker 导入成功: {dest}"


async def check_registry_cache(repo: str, tag: str) -> bool:
    """检查镜像是否已在 Registry 缓存中"""
    import aiohttp
    registry_url = settings.REGISTRY_URL.rstrip("/")
    url = f"{registry_url}/v2/{repo}/manifests/{tag}"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.head(url) as resp:
                return resp.status == 200
    except Exception:
        return False


async def import_to_registry(task_id: str):
    """
    异步执行缓存加载任务。
    优先使用 skopeo，不可用时降级为 docker load/tag/push。
    导入成功后设置缓存状态信息，永远不删除原始 tar 文件。
    """
    db = await get_db()

    # 读取任务信息
    row = await db.execute_fetchall(
        "SELECT * FROM import_tasks WHERE task_id = ?", (task_id,)
    )
    if not row:
        return

    task = dict(row[0])
    files = json.loads(task["files"])
    target_repo = task["target_repo"]
    tag = task.get("tag")
    dry_run = task.get("dry_run", False)
    total_files = len(files)

    # 检查磁盘空间
    disk = shutil.disk_usage(settings.SCAN_ROOT)
    free_gb = disk.free / (1024 ** 3)
    if free_gb < settings.MIN_FREE_SPACE_GB:
        await db.execute(
            "UPDATE import_tasks SET status='failed', error=? WHERE task_id=?",
            (f"磁盘剩余空间不足（{free_gb:.1f}GB < {settings.MIN_FREE_SPACE_GB}GB）", task_id),
        )
        await db.commit()
        return

    # 检查并发数
    running_count = sum(
        1 for t in _active_tasks.values() if not t.done()
    )
    if running_count > settings.MAX_CONCURRENT_IMPORTS:
        await db.execute(
            "UPDATE import_tasks SET status='failed', error=? WHERE task_id=?",
            ("超出最大并发导入任务数", task_id),
        )
        await db.commit()
        return

    # 更新状态为运行中
    await db.execute(
        "UPDATE import_tasks SET status='running', updated_at=? WHERE task_id=?",
        (datetime.now().isoformat(), task_id),
    )
    await db.commit()

    # 检查 skopeo
    use_skopeo = await check_skopeo()

    results = []
    now = datetime.now()
    expire_at = now + timedelta(days=settings.CACHE_EXPIRE_DAYS)

    for i, filepath in enumerate(files):
        # 检查是否已取消
        row = await db.execute_fetchall(
            "SELECT status FROM import_tasks WHERE task_id = ?", (task_id,)
        )
        if row and dict(row[0])["status"] == "cancelled":
            break

        # 更新进度和当前文件
        progress = int((i / total_files) * 100)
        await db.execute(
            "UPDATE import_tasks SET progress=?, current_file=?, updated_at=? WHERE task_id=?",
            (progress, filepath, datetime.now().isoformat(), task_id),
        )
        await db.commit()

        # 从数据库获取该文件的 image_repo 和 image_tag（优先使用 tar 中的元数据）
        file_row = await db.execute_fetchall(
            "SELECT image_repo, image_tag, is_docker_image FROM archive_files WHERE filepath=?",
            (filepath,),
        )
        file_meta = dict(file_row[0]) if file_row else {}

        # 确定目标 repo 和 tag
        actual_repo = target_repo or file_meta.get("image_repo")
        actual_tag = tag or file_meta.get("image_tag") or "latest"

        if not actual_repo:
            results.append({
                "file": filepath,
                "success": False,
                "message": "无法确定目标仓库（未指定 target_repo 且无法从 tar 中解析）",
                "tag": None,
            })
            continue

        if dry_run:
            # 试运行模式，只输出预估信息
            results.append({
                "file": filepath,
                "action": "dry_run",
                "target": f"{settings.REGISTRY_URL}/{actual_repo}:{actual_tag}",
                "method": "skopeo" if use_skopeo else "docker",
            })
            continue

        # 执行导入
        success = False
        message = ""
        if use_skopeo:
            success, message = await _import_with_skopeo(filepath, actual_repo, actual_tag)
        else:
            success, message = await _import_with_docker(filepath, actual_repo, actual_tag)

        results.append({
            "file": filepath,
            "success": success,
            "message": message,
            "tag": actual_tag,
        })

        if success:
            # 更新缓存状态（不删除原始 tar 文件）
            await db.execute(
                """UPDATE archive_files SET
                   cache_status='cached', cache_repo=?, cache_tag=?,
                   cache_at=?, cache_expire_at=?
                   WHERE filepath=?""",
                (actual_repo, actual_tag, now.isoformat(),
                 expire_at.isoformat(), filepath),
            )

        else:
            # 导入失败，标记为 failed
            await db.execute(
                "UPDATE archive_files SET cache_status='failed' WHERE filepath=?",
                (filepath,),
            )

        await db.commit()

    # 完成任务
    progress = 100
    current_status = "completed"
    row = await db.execute_fetchall(
        "SELECT status FROM import_tasks WHERE task_id = ?", (task_id,)
    )
    if row and dict(row[0])["status"] == "cancelled":
        current_status = "cancelled"

    await db.execute(
        """UPDATE import_tasks SET
           status=?, progress=?, result=?, current_file=NULL, updated_at=?
           WHERE task_id=?""",
        (current_status, progress, json.dumps(results, ensure_ascii=False),
         datetime.now().isoformat(), task_id),
    )
    await db.commit()

    # 清理任务跟踪
    _active_tasks.pop(task_id, None)


def create_task_id() -> str:
    """生成任务 ID"""
    return str(uuid.uuid4())


def register_task(task_id: str, task: asyncio.Task):
    """注册后台任务"""
    _active_tasks[task_id] = task


def get_active_task(task_id: str) -> Optional[asyncio.Task]:
    """获取活跃任务"""
    return _active_tasks.get(task_id)


def cancel_task(task_id: str) -> bool:
    """取消任务"""
    task = _active_tasks.get(task_id)
    if task and not task.done():
        task.cancel()
        return True
    return False
