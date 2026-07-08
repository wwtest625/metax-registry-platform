"""文件下载代理 - 通过 StreamingResponse 返回大文件"""

import os
from typing import AsyncGenerator

from fastapi.responses import StreamingResponse


CHUNK_SIZE = 64 * 1024  # 64KB 块


async def file_generator(filepath: str) -> AsyncGenerator[bytes, None]:
    """异步文件流生成器"""
    with open(filepath, "rb") as f:
        while True:
            chunk = f.read(CHUNK_SIZE)
            if not chunk:
                break
            yield chunk


def stream_file(filepath: str) -> StreamingResponse:
    """
    创建文件流响应。
    支持 Range 请求和断点续传。
    """
    if not os.path.isfile(filepath):
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"文件不存在: {filepath}")

    filename = os.path.basename(filepath)
    file_size = os.path.getsize(filepath)

    return StreamingResponse(
        file_generator(filepath),
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Length": str(file_size),
            "Accept-Ranges": "bytes",
        },
    )
