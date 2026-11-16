"""路径解析：把模型写的路径落成真实的绝对路径，并说明它属于哪一类。

三种写法：
* 绝对路径：盘符开头的完整路径；
* ``习惯:<名字>/<相对路径>``：对应 ``<习惯工作区>/habits/<名字>/…``，``习惯:`` 单独写就是 habits 文件夹本身；
* ``任务:<相对路径>``：对应 ``<委托任务的默认文件夹>/…``。
带前缀的写法不许用 ``..`` 跑出各自的根；所有结果都过 ``realpath``，软链接 / 联接点绕不出去。
没有前缀的相对路径不认（模型容易凭空猜）。
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from ..habits.grants import inside

WORKSPACE = "习惯工作区"
TASK = "任务文件夹"
GRANT = "授权文件夹"
OTHER = "其他"

PREFIX = re.compile(r"^(习惯|任务)\s*[:：]\s*(.*)$", re.S)
NOTES_HINT = "习惯的笔记在 习惯:<名字>/notes/"


class PathError(ValueError):
    """路径写得不对 / 对不上。消息是给模型看的中文；``searched`` 非空表示“没找到”（走固定格式）。"""

    def __init__(self, message: str, searched: list[str] | None = None):
        super().__init__(message)
        self.searched = searched or []


@dataclass
class Env:
    """当前的“地图”：每次请求用真实值现建，不缓存。"""

    workspace: Path | None = None          # 习惯工作区根（里面有 habits/）
    task_dir: Path | None = None           # 委托任务的默认文件夹
    grants: object | None = None           # GrantStore（要有 covering / expired_covering / list），可以没有

    def habits_dir(self) -> Path | None:
        return None if self.workspace is None else Path(self.workspace) / "habits"

    def grant_folders(self) -> list[Path]:
        """现在有效的授权文件夹（按路径排序）。"""
        rows = self.grants.list() if self.grants is not None else []
        return sorted((Path(row["path"]) for row in rows if row.get("active")), key=lambda p: str(p).lower())


@dataclass
class Resolved:
    path: Path          # realpath 之后的绝对路径
    kind: str           # WORKSPACE / TASK / GRANT / OTHER


def classify(env: Env, path: str | Path) -> str:
    """真实路径属于哪一类（先看习惯工作区，再任务文件夹，再授权文件夹）。"""
    if env.workspace is not None and inside(path, env.workspace):
        return WORKSPACE
    if env.task_dir is not None and inside(path, env.task_dir):
        return TASK
    if env.grants is not None and env.grants.covering(path) is not None:
        return GRANT
    return OTHER


def _under(base: Path, rel: str, label: str) -> Path:
    parts = [p for p in rel.replace("\\", "/").split("/") if p.strip()]
    target = Path(os.path.realpath(os.path.join(str(base), *parts)))
    if not inside(target, base):
        raise PathError(f"{label} 里的路径不能跑到它外面去（{rel}）")
    return target


def resolve(env: Env, raw) -> Resolved:
    """解析模型给的路径。写错了抛 ``PathError``（中文原因）。"""
    text = str(raw or "").strip()
    if not text:
        raise PathError("路径是空的。写法：绝对路径、习惯:<名字>/<路径>、任务:<路径>")
    match = PREFIX.match(text)
    if match:
        prefix, rest = match.group(1), match.group(2).replace("\\", "/").strip().strip("/")
        if prefix == "任务":
            if env.task_dir is None:
                raise PathError("没有设置委托任务的默认文件夹，用不了 任务: 前缀（可以写绝对路径）")
            path = _under(Path(env.task_dir), rest, "任务:")
        else:
            habits = env.habits_dir()
            if habits is None:
                raise PathError("没有习惯工作区，用不了 习惯: 前缀")
            name, _, sub = rest.partition("/")
            if not name:
                path = _under(habits, "", "习惯:")
            else:
                folder = habits / name
                if name in (".", "..") or not folder.is_dir():
                    names = sorted(p.name for p in habits.iterdir() if p.is_dir()) if habits.is_dir() else []
                    raise PathError(f"没有叫「{name}」的习惯" + (f"（现有：{'、'.join(names)}）" if names else ""),
                                    searched=[str(habits)])
                path = _under(folder, sub, f"习惯:{name}")
    elif os.path.isabs(text):
        path = Path(os.path.realpath(text))
    elif ":" in text:
        raise PathError(f"路径前缀不认识（{text.split(':')[0]}:）。只认 习惯: 和 任务:，或者写绝对路径")
    else:
        raise PathError(f"相对路径「{text}」不知道从哪算起。请写 习惯:<名字>/{text}、任务:{text}，或者绝对路径")
    return Resolved(path, classify(env, path))
