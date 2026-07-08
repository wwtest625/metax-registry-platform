"""应用配置 - 从环境变量读取"""

import os


class Settings:
    """全局配置，所有值均可通过环境变量覆盖"""

    SCAN_ROOT: str = os.getenv("SCAN_ROOT", "/data/vendor")
    REGISTRY_URL: str = os.getenv("REGISTRY_URL", "http://localhost:5000")
    DB_PATH: str = os.getenv("DB_PATH", "/app/data/archive.db")
    PORT: int = int(os.getenv("PORT", "8001"))
    MAX_CONCURRENT_IMPORTS: int = int(os.getenv("MAX_CONCURRENT_IMPORTS", "3"))
    MIN_FREE_SPACE_GB: float = float(os.getenv("MIN_FREE_SPACE_GB", "10"))
    CACHE_EXPIRE_DAYS: int = int(os.getenv("CACHE_EXPIRE_DAYS", "30"))
    TAR_EXTENSIONS: list[str] = os.getenv(
        "TAR_EXTENSIONS", ".tar,.tar.gz,.tgz,.tar.bz2,.tbz2,.tar.xz,.txz"
    ).split(",")
    # 忽略的目录名（隐藏目录、SVN 等）
    IGNORE_DIRS: list[str] = os.getenv(
        "IGNORE_DIRS", ".svn,.git,__pycache__,node_modules"
    ).split(",")
    # 只扫描包含这些关键词的子目录（为空则扫描全部）
    PRODUCT_FILTER_KEYWORDS: list[str] = os.getenv(
        "PRODUCT_FILTER_KEYWORDS", "镜像合集,镜像"
    ).split(",")


settings = Settings()
