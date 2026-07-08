"""系统信息 API"""

import platform
import shutil

from fastapi import APIRouter

from config import settings
from models.schemas import DiskInfo

router = APIRouter(tags=["system"])


@router.get("/system/disk", response_model=DiskInfo)
async def get_disk_info():
    """返回磁盘使用信息"""
    try:
        usage = shutil.disk_usage(settings.SCAN_ROOT)
    except OSError:
        # 如果路径不可用，返回零值
        return DiskInfo(
            total=0, used=0, available=0,
            use_percent=0.0, mount_point=settings.SCAN_ROOT,
        )

    use_percent = (usage.used / usage.total * 100) if usage.total > 0 else 0.0

    return DiskInfo(
        total=usage.total,
        used=usage.used,
        available=usage.free,
        use_percent=round(use_percent, 1),
        mount_point=settings.SCAN_ROOT,
    )


@router.get("/system/info")
async def get_system_info():
    """系统基本信息"""
    return {
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "scan_root": settings.SCAN_ROOT,
        "registry_url": settings.REGISTRY_URL,
        "port": settings.PORT,
        "max_concurrent_imports": settings.MAX_CONCURRENT_IMPORTS,
        "min_free_space_gb": settings.MIN_FREE_SPACE_GB,
        "cache_expire_days": settings.CACHE_EXPIRE_DAYS,
    }


@router.get("/system/registry-status")
async def get_registry_status():
    """检查 Registry 连接状态"""
    import aiohttp
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"{settings.REGISTRY_URL}/v2/") as resp:
                return {
                    "connected": resp.status == 200,
                    "url": settings.REGISTRY_URL,
                }
    except Exception as e:
        return {"connected": False, "url": settings.REGISTRY_URL, "error": str(e)}
