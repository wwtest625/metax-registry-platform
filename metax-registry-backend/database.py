"""SQLite 数据库连接和表定义"""

import os
import aiosqlite
from config import settings

# 全局数据库连接
_db: aiosqlite.Connection | None = None


async def get_db() -> aiosqlite.Connection:
    """获取数据库连接，如果不存在则创建"""
    global _db
    if _db is None:
        # 确保数据目录存在
        db_dir = os.path.dirname(settings.DB_PATH)
        if db_dir:
            os.makedirs(db_dir, exist_ok=True)
        _db = await aiosqlite.connect(settings.DB_PATH)
        _db.row_factory = aiosqlite.Row
        # 开启 WAL 模式提升并发读性能
        await _db.execute("PRAGMA journal_mode=WAL")
        await _db.execute("PRAGMA foreign_keys=ON")
    return _db


async def close_db():
    """关闭数据库连接"""
    global _db
    if _db is not None:
        await _db.close()
        _db = None


async def init_db():
    """初始化数据库，创建所有表"""
    db = await get_db()

    await db.execute("""
        CREATE TABLE IF NOT EXISTS vendors (
            id INTEGER PRIMARY KEY,
            name TEXT UNIQUE NOT NULL,
            path TEXT NOT NULL,
            total_size BIGINT DEFAULT 0,
            file_count INTEGER DEFAULT 0,
            scanned_at TIMESTAMP
        )
    """)

    await db.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY,
            vendor_id INTEGER REFERENCES vendors(id),
            name TEXT NOT NULL,
            path TEXT NOT NULL,
            total_size BIGINT DEFAULT 0,
            file_count INTEGER DEFAULT 0,
            parent_id INTEGER REFERENCES products(id)
        )
    """)

    await db.execute("""
        CREATE TABLE IF NOT EXISTS archive_files (
            id INTEGER PRIMARY KEY,
            vendor_id INTEGER REFERENCES vendors(id),
            product_id INTEGER REFERENCES products(id),
            filename TEXT NOT NULL,
            filepath TEXT UNIQUE NOT NULL,
            size BIGINT NOT NULL,
            mtime TIMESTAMP NOT NULL,
            sha256 TEXT,
            status TEXT DEFAULT 'available',
            imported_repo TEXT,
            imported_tag TEXT,
            imported_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            image_repo TEXT,
            image_tag TEXT,
            image_digest TEXT,
            image_size BIGINT,
            manifest_json TEXT,
            cache_status TEXT DEFAULT 'none',
            cache_repo TEXT,
            cache_tag TEXT,
            cache_at TIMESTAMP,
            cache_expire_at TIMESTAMP,
            is_docker_image BOOLEAN DEFAULT NULL
        )
    """)

    await db.execute("""
        CREATE TABLE IF NOT EXISTS import_tasks (
            id INTEGER PRIMARY KEY,
            task_id TEXT UNIQUE NOT NULL,
            status TEXT DEFAULT 'pending',
            files TEXT NOT NULL,
            target_repo TEXT NOT NULL,
            tag TEXT,
            dry_run BOOLEAN DEFAULT FALSE,
            progress INTEGER DEFAULT 0,
            current_file TEXT,
            result TEXT,
            error TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 创建常用索引
    await db.execute("CREATE INDEX IF NOT EXISTS idx_archive_files_vendor ON archive_files(vendor_id)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_archive_files_product ON archive_files(product_id)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_archive_files_status ON archive_files(status)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_archive_files_filepath ON archive_files(filepath)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_archive_files_image_repo ON archive_files(image_repo)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_archive_files_cache_status ON archive_files(cache_status)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_archive_files_is_docker_image ON archive_files(is_docker_image)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_products_vendor ON products(vendor_id)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_products_parent ON products(parent_id)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_import_tasks_status ON import_tasks(status)")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_import_tasks_task_id ON import_tasks(task_id)")

    # 为已有数据库添加新列（ALTER TABLE，忽略已存在的列）
    new_columns = [
        ("image_repo", "TEXT"),
        ("image_tag", "TEXT"),
        ("image_digest", "TEXT"),
        ("image_size", "BIGINT"),
        ("manifest_json", "TEXT"),
        ("cache_status", "TEXT DEFAULT 'none'"),
        ("cache_repo", "TEXT"),
        ("cache_tag", "TEXT"),
        ("cache_at", "TIMESTAMP"),
        ("cache_expire_at", "TIMESTAMP"),
        ("is_docker_image", "BOOLEAN DEFAULT NULL"),
    ]
    for col_name, col_type in new_columns:
        try:
            await db.execute(f"ALTER TABLE archive_files ADD COLUMN {col_name} {col_type}")
        except Exception:
            pass  # 列已存在，忽略

    # import_tasks 表去掉 delete_after_import 列（旧列保留不影响）
    try:
        await db.execute("ALTER TABLE import_tasks ADD COLUMN dry_run BOOLEAN DEFAULT FALSE")
    except Exception:
        pass

    await db.commit()
