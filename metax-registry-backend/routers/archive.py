"""归档管理 API"""

from typing import Optional

from fastapi import APIRouter, Query, HTTPException

from database import get_db
from models.schemas import (
    Vendor, Product, ArchiveFile, ArchiveTree, ArchiveSummary,
    ScanStatus, PaginatedFiles, CacheStatusModel,
)
from services import scanner
from services.downloader import stream_file
from services.importer import check_registry_cache

router = APIRouter(tags=["archives"])


@router.get("/archives/tree", response_model=ArchiveTree)
async def get_archive_tree(
    vendor: Optional[str] = Query(None, description="按厂商名过滤"),
    keyword: Optional[str] = Query(None, description="搜索关键词"),
    expand: bool = Query(False, description="是否展开完整树（含文件列表）"),
):
    """返回完整的厂商→产品线→文件树结构"""
    db = await get_db()

    # 查询 vendors
    vendor_sql = "SELECT * FROM vendors"
    vendor_params = []
    if vendor:
        vendor_sql += " WHERE name LIKE ?"
        vendor_params.append(f"%{vendor}%")

    vendor_rows = await db.execute_fetchall(vendor_sql, vendor_params)
    vendors_list = []
    total_files = 0
    total_size = 0

    for vrow in vendor_rows:
        v = dict(vrow)
        vendor_data = Vendor(
            id=v["id"],
            name=v["name"],
            path=v["path"],
            total_size=v["total_size"],
            file_count=v["file_count"],
            scanned_at=v["scanned_at"],
        )

        total_files += v["file_count"]
        total_size += v["total_size"]

        if expand:
            # 查询该 vendor 下的 products
            product_rows = await db.execute_fetchall(
                "SELECT * FROM products WHERE vendor_id = ? ORDER BY name",
                (v["id"],),
            )
            products_list = _build_product_tree(
                [dict(p) for p in product_rows],
                v["id"],
                keyword=keyword,
                include_files=expand,
            )
            vendor_data.products = products_list

        vendors_list.append(vendor_data)

    return ArchiveTree(
        vendors=vendors_list,
        summary=ArchiveSummary(
            total_vendors=len(vendors_list),
            total_files=total_files,
            total_size=total_size,
        ),
    )


def _build_product_tree(
    products: list[dict],
    vendor_id: int,
    keyword: Optional[str] = None,
    include_files: bool = False,
) -> list[Product]:
    """构建产品线树（支持嵌套）"""
    # 按 parent_id 分组
    children_map: dict[Optional[int], list[dict]] = {}
    for p in products:
        pid = p.get("parent_id")
        children_map.setdefault(pid, []).append(p)

    def _make_product(pdata: dict) -> Product:
        product = Product(
            id=pdata["id"],
            vendor_id=pdata["vendor_id"],
            name=pdata["name"],
            path=pdata["path"],
            total_size=pdata["total_size"],
            file_count=pdata["file_count"],
            parent_id=pdata.get("parent_id"),
        )

        # 递归构建子产品线
        children = children_map.get(pdata["id"], [])
        if children:
            product.children = [_make_product(c) for c in children]

        return product

    # 从顶层开始构建
    top_level = children_map.get(None, [])
    result = [_make_product(p) for p in top_level]

    # 如果有搜索关键词且不展开文件，在 product 层面过滤
    if keyword and not include_files:
        result = _filter_products_by_keyword(result, keyword)

    return result


def _filter_products_by_keyword(products: list[Product], keyword: str) -> list[Product]:
    """按关键词过滤产品线"""
    kw = keyword.lower()
    filtered = []
    for p in products:
        if kw in p.name.lower():
            filtered.append(p)
        elif p.children:
            sub = _filter_products_by_keyword(p.children, keyword)
            if sub:
                p.children = sub
                filtered.append(p)
    return filtered


@router.get("/archives/files", response_model=PaginatedFiles)
async def list_files(
    path: str = Query(..., description="目录路径（必填）"),
    keyword: Optional[str] = Query(None, description="搜索关键词"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(50, ge=1, le=200, description="每页数量"),
    status: Optional[str] = Query(None, description="按状态过滤"),
):
    """列出指定目录下的文件（分页），包含镜像元数据和缓存状态"""
    db = await get_db()

    # 根据路径查找 product_id
    product_row = await db.execute_fetchall(
        "SELECT id FROM products WHERE path = ?", (path,)
    )
    product_id = dict(product_row[0])["id"] if product_row else None

    # 构建查询
    conditions = []
    params = []

    if product_id is not None:
        conditions.append("product_id = ?")
        params.append(product_id)
    else:
        # 尝试通过 filepath 前缀匹配
        conditions.append("filepath LIKE ?")
        params.append(f"%{path}%")

    if keyword:
        conditions.append("filename LIKE ?")
        params.append(f"%{keyword}%")

    if status:
        conditions.append("status = ?")
        params.append(status)

    where_clause = " AND ".join(conditions) if conditions else "1=1"

    # 总数
    count_row = await db.execute_fetchall(
        f"SELECT COUNT(*) as cnt FROM archive_files WHERE {where_clause}", params
    )
    total = dict(count_row[0])["cnt"]

    # 分页查询（包含新增的镜像元数据和缓存字段）
    offset = (page - 1) * page_size
    rows = await db.execute_fetchall(
        f"""SELECT id, filename, filepath, size, mtime, sha256, status,
                   imported_repo, imported_tag, imported_at,
                   image_repo, image_tag, is_docker_image,
                   cache_status, cache_repo, cache_tag, cache_at
            FROM archive_files WHERE {where_clause}
            ORDER BY filename LIMIT ? OFFSET ?""",
        params + [page_size, offset],
    )

    files = [
        ArchiveFile(
            id=r["id"],
            filename=r["filename"],
            filepath=r["filepath"],
            size=r["size"],
            mtime=r["mtime"],
            sha256=r["sha256"],
            status=r["status"],
            imported_repo=r["imported_repo"],
            imported_tag=r["imported_tag"],
            imported_at=r["imported_at"],
            image_repo=r["image_repo"],
            image_tag=r["image_tag"],
            is_docker_image=r["is_docker_image"],
            cache_status=r["cache_status"] or "none",
            cache_repo=r["cache_repo"],
            cache_tag=r["cache_tag"],
            cache_at=r["cache_at"],
        )
        for r in rows
    ]

    return PaginatedFiles(items=files, total=total, page=page, page_size=page_size)


@router.get("/archives/vendors")
async def list_vendors():
    """返回厂商列表（按文件数降序），含汇总统计"""
    db = await get_db()

    rows = await db.execute_fetchall(
        """SELECT v.id, v.name, v.file_count, v.total_size
           FROM vendors v
           ORDER BY v.file_count DESC"""
    )

    vendors = [
        {
            "id": r["id"],
            "name": r["name"],
            "file_count": r["file_count"],
            "total_size": r["total_size"],
        }
        for r in rows
    ]

    # 汇总统计
    summary_row = await db.execute_fetchall(
        "SELECT COALESCE(SUM(file_count), 0) as total_files, COALESCE(SUM(total_size), 0) as total_size FROM vendors"
    )
    summary = dict(summary_row[0])

    return {
        "vendors": vendors,
        "total_files": summary["total_files"],
        "total_size": summary["total_size"],
    }


@router.get("/archives/files-by-vendor")
async def list_files_by_vendor(
    vendor: Optional[str] = Query(None, description="厂商名，为空或'全部'则返回所有文件"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(200, ge=1, le=500, description="每页数量"),
):
    """按厂商名获取文件列表（分页），包含 product_name"""
    db = await get_db()

    # 判断是否需要按厂商过滤
    filter_by_vendor = vendor and vendor.strip() and vendor.strip() != "全部"
    vendor_name = vendor.strip() if filter_by_vendor else None

    # 构建查询条件
    conditions = ["af.status != 'deleted'"]
    params = []

    if vendor_name:
        conditions.append("v.name = ?")
        params.append(vendor_name)

    where_clause = " AND ".join(conditions)

    # 总数
    count_row = await db.execute_fetchall(
        f"""SELECT COUNT(*) as cnt
            FROM archive_files af
            JOIN vendors v ON af.vendor_id = v.id
            WHERE {where_clause}""",
        params,
    )
    total = dict(count_row[0])["cnt"]

    # 分页查询
    offset = (page - 1) * page_size
    rows = await db.execute_fetchall(
        f"""SELECT af.id, af.filename, af.filepath, af.size, af.mtime,
                   af.image_repo, af.image_tag, af.is_docker_image,
                   af.cache_status, af.cache_repo, af.cache_tag, af.cache_at,
                   p.name as product_name
            FROM archive_files af
            LEFT JOIN products p ON af.product_id = p.id
            JOIN vendors v ON af.vendor_id = v.id
            WHERE {where_clause}
            ORDER BY af.filename
            LIMIT ? OFFSET ?""",
        params + [page_size, offset],
    )

    items = [
        {
            "id": r["id"],
            "filename": r["filename"],
            "filepath": r["filepath"],
            "size": r["size"],
            "mtime": r["mtime"],
            "image_repo": r["image_repo"],
            "image_tag": r["image_tag"],
            "is_docker_image": r["is_docker_image"],
            "cache_status": r["cache_status"] or "none",
            "cache_repo": r["cache_repo"],
            "cache_tag": r["cache_tag"],
            "cache_at": r["cache_at"],
            "product_name": r["product_name"],
        }
        for r in rows
    ]

    return {
        "vendor": vendor_name if vendor_name else "全部",
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/archives/files/{file_id}", response_model=ArchiveFile)
async def get_file_detail(file_id: int):
    """获取单个文件详情（含镜像元数据和缓存状态）"""
    db = await get_db()
    row = await db.execute_fetchall(
        """SELECT id, filename, filepath, size, mtime, sha256, status,
                  imported_repo, imported_tag, imported_at,
                  image_repo, image_tag, is_docker_image,
                  cache_status, cache_repo, cache_tag, cache_at
           FROM archive_files WHERE id = ?""",
        (file_id,),
    )
    if not row:
        raise HTTPException(status_code=404, detail="文件不存在")

    r = dict(row[0])
    return ArchiveFile(
        id=r["id"],
        filename=r["filename"],
        filepath=r["filepath"],
        size=r["size"],
        mtime=r["mtime"],
        sha256=r["sha256"],
        status=r["status"],
        imported_repo=r["imported_repo"],
        imported_tag=r["imported_tag"],
        imported_at=r["imported_at"],
        image_repo=r["image_repo"],
        image_tag=r["image_tag"],
        is_docker_image=r["is_docker_image"],
        cache_status=r["cache_status"] or "none",
        cache_repo=r["cache_repo"],
        cache_tag=r["cache_tag"],
        cache_at=r["cache_at"],
    )


@router.post("/archives/scan", response_model=ScanStatus)
async def trigger_scan():
    """触发重新扫描"""
    status = scanner.get_scan_status()
    if status["scanning"]:
        raise HTTPException(status_code=409, detail="扫描正在进行中")

    # 异步执行扫描
    import asyncio
    asyncio.create_task(scanner.scan_all())

    return ScanStatus(
        scanning=True,
        last_scan_at=status.get("last_scan_at"),
        files_found=status["files_found"],
        message="扫描已启动",
    )


@router.get("/archives/scan/status", response_model=ScanStatus)
async def get_scan_status():
    """查看扫描状态"""
    status = scanner.get_scan_status()
    return ScanStatus(
        scanning=status["scanning"],
        last_scan_at=status.get("last_scan_at"),
        files_found=status["files_found"],
        message=status["message"],
    )


@router.get("/archives/cache-status", response_model=CacheStatusModel)
async def get_cache_status(
    repo: str = Query(..., description="镜像仓名"),
    tag: str = Query(..., description="镜像标签"),
):
    """检查某个镜像是否在 Registry 缓存中"""
    cached = await check_registry_cache(repo, tag)

    # 尝试查找缓存时间
    db = await get_db()
    row = await db.execute_fetchall(
        "SELECT cache_at FROM archive_files WHERE cache_repo=? AND cache_tag=? LIMIT 1",
        (repo, tag),
    )
    cache_at = dict(row[0])["cache_at"] if row else None

    return CacheStatusModel(
        repo=repo,
        tag=tag,
        cached=cached,
        cache_at=cache_at,
    )


@router.get("/archives/download/{file_id}")
async def download_file(file_id: int):
    """下载归档文件"""
    db = await get_db()
    row = await db.execute_fetchall(
        "SELECT filepath FROM archive_files WHERE id = ?", (file_id,)
    )
    if not row:
        raise HTTPException(status_code=404, detail="文件不存在")

    filepath = dict(row[0])["filepath"]
    return stream_file(filepath)
