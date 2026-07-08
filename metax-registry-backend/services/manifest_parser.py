"""从 docker save 导出的 tar 文件中提取镜像元数据

docker save 导出的 tar 文件结构：
  manifest.json    — 包含 repoTags (如 ["repo:tag1", "repo:tag2"]) 和 config 文件名
  <config>.json    — 镜像配置（包含镜像大小等）
  <layer>.tar      — 各层文件

我们只需要读取 manifest.json，它很小（几KB），不需要解压整个 tar。
"""

import asyncio
import json
import tarfile
import io
import os
from typing import Optional


async def parse_tar_manifest(filepath: str) -> Optional[dict]:
    """
    从 tar 文件中读取 manifest.json，提取镜像元数据。
    返回 None 表示这不是 docker save 导出的文件。

    返回格式：
    {
        "is_docker_image": True,
        "repo_tags": ["cr.metax-tech.com/public-ai-release/maca/modelzoo.llm.vllm:latest"],
        "image_repo": "cr.metax-tech.com/public-ai-release/maca/modelzoo.llm.vllm",
        "image_tag": "latest",
        "manifest_json": "{...}"  # 原始 manifest.json 内容
    }
    """
    def _parse():
        try:
            # 支持 .tar 和 .tar.gz
            mode = 'r:gz' if filepath.endswith(('.tar.gz', '.tgz')) else 'r:'
            with tarfile.open(filepath, mode) as tf:
                # 只读取 manifest.json（很小，几KB）
                try:
                    member = tf.getmember('manifest.json')
                except KeyError:
                    return None  # 不是 docker save 导出的

                f = tf.extractfile(member)
                if f is None:
                    return None

                content = f.read().decode('utf-8')
                manifest_list = json.loads(content)

                if not isinstance(manifest_list, list) or len(manifest_list) == 0:
                    return None

                manifest = manifest_list[0]
                repo_tags = manifest.get('RepoTags', [])

                if not repo_tags:
                    # 没有 RepoTags，可能是 <none> 镜像
                    return {
                        "is_docker_image": True,
                        "repo_tags": [],
                        "image_repo": None,
                        "image_tag": None,
                        "manifest_json": content,
                    }

                # 取第一个 repo:tag
                first_tag = repo_tags[0]
                if ':' in first_tag:
                    repo, tag = first_tag.rsplit(':', 1)
                else:
                    repo = first_tag
                    tag = 'latest'

                return {
                    "is_docker_image": True,
                    "repo_tags": repo_tags,
                    "image_repo": repo,
                    "image_tag": tag,
                    "manifest_json": content,
                }
        except (tarfile.TarError, json.JSONDecodeError, OSError, EOFError):
            return None

    # 在线程中执行（tarfile 是同步的）
    return await asyncio.to_thread(_parse)
