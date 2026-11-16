"""命令里的路径判断：委托任务的命令审批、习惯脚本的拦截共用。

规则（设计稿 §2.3）：命令里出现的路径只涉及习惯工作区 / 任务文件夹 / 授权文件夹，就不算“越界”；
像写或删、又涉及其他地方，就要问（委托任务）或不跑（习惯脚本）。
这只拦住“明着写出来”的路径，是提醒不是沙箱——真正的防线仍是逐条审批。
"""

from __future__ import annotations

import re

from .paths import OTHER, Env, classify
from .policy import ALLOW, decide

OUTSIDE = "涉及任务文件夹以外的路径"            # executor.DANGER 里那一条的说明
WRITE_LIKE = re.compile(
    r"\b(copy|move|remove|rename|set|add|out|new|clear|tee|export)-[a-z]+|\b(cp|mv|rm|del|ren|copy|move|mkdir|md)\b|>",
    re.I)
SCRIPT_PATHS = re.compile(r'"([A-Za-z]:[\\/][^"]+)"|\'([A-Za-z]:[\\/][^\']+)\'|([A-Za-z]:[\\/][^\s;|>&]+)')
DYNAMIC = re.compile(r"\$env:|~[\\/]|\.\.[\\/]|\\\\", re.I)


def command_paths(text: str) -> list[str]:
    return [next(part for part in hit if part) for hit in SCRIPT_PATHS.findall(text)]


def paths_known(text: str, env: Env | None, who: str) -> bool:
    """命令里写明的绝对路径是不是都落在前三类里（且没有动态路径）。没有路径 / 没有环境 → False。"""
    if env is None:
        return False
    paths = command_paths(text)
    if not paths or DYNAMIC.search(text):
        return False
    writing = bool(WRITE_LIKE.search(text))
    for path in paths:
        if classify(env, path) == OTHER:
            return False
        if decide(who, "read", path, env)[0] != ALLOW:
            return False
        if writing and decide(who, "write", path, env)[0] != ALLOW:
            return False
    return True
