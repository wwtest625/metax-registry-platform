"""Pydantic 数据模型"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel


class Vendor(BaseModel):
    """厂商目录信息"""
    id: int
    name: str
    path: str
    total_size: int = 0
    file_count: int = 0
    scanned_at: Optional[datetime] = None
    products: Optional[list["Product"]] = None


class Product(BaseModel):
    """产品线/子目录"""
    id: int
    vendor_id: int
    name: str
    path: str
    total_size: int = 0
    file_count: int = 0
    parent_id: Optional[int] = None
    children: Optional[list["Product"]] = None
    files: Optional[list["ArchiveFile"]] = None


class ArchiveFile(BaseModel):
    """tar 归档文件"""
    id: int
    filename: str
    filepath: str
    size: int
    mtime: datetime
    sha256: Optional[str] = None
    status: str = "available"
    imported_repo: Optional[str] = None
    imported_tag: Optional[str] = None
    imported_at: Optional[datetime] = None
    # 镜像元数据字段
    image_repo: Optional[str] = None
    image_tag: Optional[str] = None
    is_docker_image: Optional[bool] = None
    # Registry 缓存状态
    cache_status: str = "none"  # none/cached/expired/failed
    cache_repo: Optional[str] = None
    cache_tag: Optional[str] = None
    cache_at: Optional[datetime] = None


class CacheLoadRequest(BaseModel):
    """加载到 Registry 缓存请求"""
    files: list[str]  # filepath 列表
    target_repo: Optional[str] = None  # 覆盖目标仓库（可选，默认用 tar 中的 image_repo）
    tag: Optional[str] = None  # 覆盖 tag（可选，默认用 tar 中的 image_tag）
    dry_run: bool = False


class CacheStatusModel(BaseModel):
    """Registry 缓存状态"""
    repo: str
    tag: str
    cached: bool
    cache_at: Optional[datetime] = None


class ImportTask(BaseModel):
    """导入任务"""
    task_id: str
    status: str = "pending"
    progress: int = 0
    current_file: Optional[str] = None
    error: Optional[str] = None
    created_at: Optional[datetime] = None


class DiskInfo(BaseModel):
    """磁盘使用信息"""
    total: int
    used: int
    available: int
    use_percent: float
    mount_point: str


class ArchiveTree(BaseModel):
    """归档树结构"""
    vendors: list[Vendor]
    summary: "ArchiveSummary"


class ArchiveSummary(BaseModel):
    """归档汇总信息"""
    total_vendors: int
    total_files: int
    total_size: int


class ScanStatus(BaseModel):
    """扫描状态"""
    scanning: bool
    last_scan_at: Optional[datetime] = None
    files_found: int = 0
    message: str = ""


class PaginatedFiles(BaseModel):
    """分页文件列表"""
    items: list[ArchiveFile]
    total: int
    page: int
    page_size: int


# 更新前向引用
Product.model_rebuild()
Vendor.model_rebuild()
ArchiveTree.model_rebuild()
