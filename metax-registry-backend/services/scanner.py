"""tar 目录扫描器 - 只扫描"镜像合集"目录，忽略隐藏目录和无关子目录"""

import os
import asyncio
import logging
from datetime import datetime

from config import settings
from database import get_db

logger = logging.getLogger("scanner")

_scan_status = {
    "scanning": False,
    "last_scan_at": None,
    "files_found": 0,
    "message": "",
}


def get_scan_status() -> dict:
    return _scan_status.copy()


def _is_tar_file(filename: str) -> bool:
    lower = filename.lower()
    return any(lower.endswith(ext) for ext in settings.TAR_EXTENSIONS)


def _should_ignore_dir(dirname: str) -> bool:
    if dirname.startswith('.'):
        return True
    if dirname in settings.IGNORE_DIRS:
        return True
    return False


def _is_relevant_product(dirname: str) -> bool:
    keywords = [k.strip() for k in settings.PRODUCT_FILTER_KEYWORDS if k.strip()]
    if not keywords:
        return True
    return any(kw in dirname for kw in keywords)


def _walk_directory(root: str):
    vendors = []
    products = []
    files = []

    if not os.path.isdir(root):
        return vendors, products, files

    for vendor_name in sorted(os.listdir(root)):
        vendor_path = os.path.join(root, vendor_name)
        if not os.path.isdir(vendor_path):
            continue
        if _should_ignore_dir(vendor_name):
            continue

        vendor_info = {"name": vendor_name, "path": vendor_path, "total_size": 0, "file_count": 0}
        vendors.append(vendor_info)

        _walk_products(
            vendor_path=vendor_path, vendor_name=vendor_name,
            parent_path=vendor_path, products=products,
            files=files, vendor_info=vendor_info,
        )

    return vendors, products, files


def _walk_products(vendor_path, vendor_name, parent_path, products, files, vendor_info):
    try:
        entries = sorted(os.listdir(parent_path))
    except PermissionError:
        return

    for entry in entries:
        entry_path = os.path.join(parent_path, entry)
        if not os.path.isdir(entry_path):
            continue
        if _should_ignore_dir(entry):
            continue
        if not _is_relevant_product(entry):
            continue

        rel_path = os.path.relpath(entry_path, vendor_path)
        product_info = {
            "vendor_name": vendor_name, "name": entry,
            "path": entry_path, "rel_path": rel_path,
            "total_size": 0, "file_count": 0, "parent_dir": parent_path,
        }
        products.append(product_info)

        _collect_tar_files(entry_path, vendor_name, product_info, vendor_info, files)
        _walk_products_inner(vendor_path, vendor_name, entry_path, products, files, vendor_info)


def _walk_products_inner(vendor_path, vendor_name, parent_path, products, files, vendor_info):
    try:
        entries = sorted(os.listdir(parent_path))
    except PermissionError:
        return

    for entry in entries:
        entry_path = os.path.join(parent_path, entry)
        if not os.path.isdir(entry_path):
            continue
        if _should_ignore_dir(entry):
            continue

        rel_path = os.path.relpath(entry_path, vendor_path)
        product_info = {
            "vendor_name": vendor_name, "name": entry,
            "path": entry_path, "rel_path": rel_path,
            "total_size": 0, "file_count": 0, "parent_dir": parent_path,
        }
        products.append(product_info)

        _collect_tar_files(entry_path, vendor_name, product_info, vendor_info, files)
        _walk_products_inner(vendor_path, vendor_name, entry_path, products, files, vendor_info)


def _collect_tar_files(dir_path, vendor_name, product_info, vendor_info, files):
    try:
        entries = os.listdir(dir_path)
    except PermissionError:
        return

    for entry in entries:
        entry_path = os.path.join(dir_path, entry)
        if not os.path.isfile(entry_path):
            continue
        if not _is_tar_file(entry):
            continue
        try:
            stat = os.stat(entry_path)
        except OSError:
            continue

        file_info = {
            "vendor_name": vendor_name,
            "product_rel_path": product_info["rel_path"],
            "filename": entry, "filepath": entry_path,
            "size": stat.st_size,
            "mtime": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        }
        files.append(file_info)
        product_info["total_size"] += stat.st_size
        product_info["file_count"] += 1
        vendor_info["total_size"] += stat.st_size
        vendor_info["file_count"] += 1


async def _parse_all_manifests():
    """后台解析所有未解析的 tar 文件的 manifest.json"""
    from services.manifest_parser import parse_tar_manifest
    try:
        db = await get_db()
        rows = await db.execute_fetchall(
            "SELECT id, filepath FROM archive_files WHERE is_docker_image IS NULL AND status != 'deleted'"
        )
        total = len(rows)
        logger.info(f"开始解析 manifest，共 {total} 个文件待处理")
        _scan_status["message"] = f"正在解析元数据，共 {total} 个文件..."

        parsed = 0
        docker_count = 0
        for row in rows:
            file_id, filepath = row[0], row[1]
            try:
                result = await parse_tar_manifest(filepath)
                if result is None:
                    await db.execute("UPDATE archive_files SET is_docker_image=0 WHERE id=?", (file_id,))
                else:
                    docker_count += 1
                    await db.execute(
                        "UPDATE archive_files SET is_docker_image=1, image_repo=?, image_tag=?, manifest_json=? WHERE id=?",
                        (result.get("image_repo"), result.get("image_tag"), result.get("manifest_json"), file_id),
                    )
                parsed += 1
                if parsed % 10 == 0:
                    await db.commit()
                    logger.info(f"解析进度: {parsed}/{total}, docker镜像: {docker_count}")
                    _scan_status["message"] = f"解析元数据中 {parsed}/{total}..."
            except Exception as e:
                logger.error(f"解析文件失败 {filepath}: {e}")
                await db.execute("UPDATE archive_files SET is_docker_image=0 WHERE id=?", (file_id,))

        await db.commit()
        msg = f"元数据解析完成，共处理 {parsed} 个文件，其中 {docker_count} 个docker镜像"
        logger.info(msg)
        _scan_status["message"] = msg
    except Exception as e:
        logger.error(f"_parse_all_manifests 异常: {e}", exc_info=True)
        _scan_status["message"] = f"解析失败: {str(e)}"


async def scan_all():
    global _scan_status
    if _scan_status["scanning"]:
        return _scan_status
    _scan_status["scanning"] = True
    _scan_status["message"] = "扫描中..."
    _scan_status["files_found"] = 0

    try:
        vendors, products, files = await asyncio.to_thread(_walk_directory, settings.SCAN_ROOT)
        db = await get_db()

        # 1. 写入 vendors
        vendor_id_map = {}
        for v in vendors:
            await db.execute(
                "INSERT INTO vendors (name, path, total_size, file_count, scanned_at) VALUES (?, ?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET total_size=excluded.total_size, file_count=excluded.file_count, scanned_at=excluded.scanned_at",
                (v["name"], v["path"], v["total_size"], v["file_count"], datetime.now().isoformat()),
            )
            row = await db.execute_fetchall("SELECT id FROM vendors WHERE name = ?", (v["name"],))
            if row:
                vendor_id_map[v["name"]] = row[0][0]

        # 2. 写入 products
        products.sort(key=lambda p: p["rel_path"].count(os.sep))
        product_id_map = {}
        # 先解除 archive_files 对 products 的外键引用，再清空 products
        await db.execute("UPDATE archive_files SET product_id=NULL")
        await db.execute("DELETE FROM products")
        for p in products:
            vid = vendor_id_map.get(p["vendor_name"])
            if vid is None:
                continue
            parent_id = None
            parent_dir = p.get("parent_dir")
            if parent_dir and parent_dir in product_id_map:
                parent_id = product_id_map[parent_dir]
            cursor = await db.execute(
                "INSERT INTO products (vendor_id, name, path, total_size, file_count, parent_id) VALUES (?, ?, ?, ?, ?, ?)",
                (vid, p["name"], p["path"], p["total_size"], p["file_count"], parent_id),
            )
            product_id_map[p["path"]] = cursor.lastrowid

        # 3. 增量写入 archive_files
        existing = {}
        rows = await db.execute_fetchall("SELECT filepath, mtime FROM archive_files")
        for row in rows:
            existing[row[0]] = row[1]

        inserted = 0
        updated = 0
        for f in files:
            vid = vendor_id_map.get(f["vendor_name"])
            if vid is None:
                continue
            pid = product_id_map.get(f.get("product_rel_path"))
            if pid is None:
                file_dir = os.path.dirname(f["filepath"])
                pid = product_id_map.get(file_dir)
            filepath = f["filepath"]
            old_mtime = existing.get(filepath)
            if filepath in existing:
                if old_mtime != f["mtime"]:
                    await db.execute("UPDATE archive_files SET size=?, mtime=?, vendor_id=?, product_id=? WHERE filepath=?", (f["size"], f["mtime"], vid, pid, filepath))
                    updated += 1
            else:
                await db.execute("INSERT INTO archive_files (vendor_id, product_id, filename, filepath, size, mtime, status) VALUES (?, ?, ?, ?, ?, ?, 'available')", (vid, pid, f["filename"], filepath, f["size"], f["mtime"]))
                inserted += 1

        current_paths = {f["filepath"] for f in files}
        for filepath in existing:
            if filepath not in current_paths:
                await db.execute("UPDATE archive_files SET status='deleted' WHERE filepath=?", (filepath,))

        await db.commit()
        _scan_status["files_found"] = len(files)
        _scan_status["last_scan_at"] = datetime.now().isoformat()
        _scan_status["message"] = f"扫描完成：新增 {inserted}，更新 {updated}，总计 {len(files)} 个文件"

        # 启动后台 manifest 解析任务
        logger.info("启动 manifest 解析后台任务")
        task = asyncio.create_task(_parse_all_manifests())
        task.add_done_callback(lambda t: t.exception() if not t.cancelled() and t.exception() else None)

    except Exception as e:
        logger.error(f"扫描失败: {e}", exc_info=True)
        _scan_status["message"] = f"扫描失败：{str(e)}"
    finally:
        _scan_status["scanning"] = False

    return _scan_status
