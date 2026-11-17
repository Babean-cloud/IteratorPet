"""权限判断：谁（chat / task / habit）、对哪个路径、做什么（read / write / delete）→ 允许 / 要问 / 拒绝 + 原因。

规则来自 dev/习惯/统一环境与工具_设计稿.md §2.3 和决定 H14、H15：

| 地方 | 读 | 写 / 删 |
|---|---|---|
| 习惯工作区 | ✓ | ✓（SKILL.md、habit.json、request.md、log.jsonl、.git 等永远不能由任务改，H8、H9） |
| 授权文件夹（含子文件夹） | ✓ | ✓ 不问（覆盖前存旧版本、删除进回收站、续期由落地的那一层做） |
| 委托任务的默认文件夹 | ✓ | ✓ 视为授权（H14） |
| 其他地方 | 只读（程序自己的目录、系统位置除外） | 只能新建文件（重名自动改名）；删除、系统 / 启动位置一律拒绝 |

* ``chat`` 只能读，并且只能读上面前三类（H15）；写、删一律拒绝——动手要走委托任务或习惯。
* ``.git`` / ``.history`` / ``.trash`` 和程序自己的配置目录，谁都不能读写。
* 受保护文件名 / 目录的规则只在这里定义（U3 删掉了 ``habits/runner.py`` 里的旧副本），受保护文件只在习惯工作区里生效。
* 这一层只回答“路径上许不许”，不管委托任务的“只读 / 可写”模式、习惯自己的 write 档位以外的预算和限额——
  那些由调用方先判断。``ASK`` 目前表里没有格子用到；命令的路径判断在 ``tools/commands.py``。
"""

from __future__ import annotations

import os
from pathlib import Path

from ...config import config_dir
from ..habits.grants import inside, protected
from ..habits.store import PROTECTED_FILES
from .paths import GRANT, OTHER, TASK, WORKSPACE, Env, classify

ALLOW, ASK, DENY = "allow", "ask", "deny"
WHO = ("chat", "task", "habit")
ACTIONS = ("read", "write", "delete")

PROTECTED_NAMES = frozenset(name.lower() for name in PROTECTED_FILES) | {"log.jsonl", "grants.json"}
PROTECTED_DIRS = frozenset({".git", ".history", ".trash"})
SCOPES = ("notes", "workspace", "grants")        # 习惯 habit.json 里 permissions.write 的三档


def _norm(part: str) -> str:
    return part.rstrip(". ").lower()             # Windows 会吞掉名字末尾的点和空格


def decide(who: str, action: str, path, env: Env, *, scope: str | None = None,
           habit: str | None = None) -> tuple[str, str]:
    """返回 ``(结论, 原因)``。``scope`` / ``habit`` 只对 who="habit" 有意义：
    scope 是这个习惯被允许的写入档位（notes / workspace / grants），不给就只按上表判断。"""
    if who not in WHO or action not in ACTIONS:
        return DENY, f"不认识的请求（{who} / {action}）"
    real = Path(os.path.realpath(path))
    kind = classify(env, real)

    if any(_norm(part) in PROTECTED_DIRS for part in real.parts[1:]):
        return DENY, "那是程序自己管的目录（.git / .history / .trash），不提供"
    if inside(real, config_dir()):
        return DENY, "那是桌宠自己的配置和密钥目录，不提供"

    if who == "chat":
        if action != "read":
            return DENY, "对话里只能读文件；要改、要删，请走委托任务或习惯"
        if kind == OTHER:
            return DENY, "对话里只能读习惯工作区、任务文件夹和授权文件夹，别的地方读不了"
        return ALLOW, f"{kind}，可读"

    if action == "read":
        if kind != OTHER:
            return ALLOW, f"{kind}，可读"
        reason = protected(real, new_file=True)
        return (DENY, reason) if reason else (ALLOW, "其他地方，只读")

    # 以下是 task / habit 的写和删
    if who == "habit" and scope is not None and scope not in SCOPES:
        return DENY, f"不认识的写入档位：{scope}"
    if who == "habit" and scope in ("notes", "workspace") and kind != WORKSPACE:
        return DENY, f"这个习惯只能写习惯工作区里面（写入档位：{scope}）"
    if kind == WORKSPACE:
        return _workspace_write(real, env, scope if who == "habit" else None, habit)
    if kind == TASK:
        return ALLOW, "任务文件夹视为授权（H14）；覆盖前存旧版本、删除进回收站"
    if kind == GRANT:
        return ALLOW, "授权文件夹，可以写；覆盖前存旧版本、删除进回收站，每次使用续期"
    if action == "delete":
        return DENY, "其他地方只能新建文件，不能删除"
    if env.grants is not None and env.grants.expired_covering(real):
        return DENY, "这个文件夹的授权已过期，请用户重新授权"
    reason = protected(real, new_file=True)
    if reason:
        return DENY, reason
    return ALLOW, "其他地方只能新建文件，重名自动改名，不能覆盖"


def _workspace_write(real: Path, env: Env, scope: str | None, habit: str | None) -> tuple[str, str]:
    base = Path(os.path.realpath(env.workspace))
    parts = [_norm(part) for part in real.relative_to(base).parts]
    if any(part.startswith(".git") for part in parts):
        return DENY, "那是程序自己管的目录，不能写"
    if parts and parts[0] == "habits" and "scripts" in parts:
        return DENY, "scripts 里的脚本只有用户亲口要求时才能由作者写"
    if parts and parts[-1] in PROTECTED_NAMES:
        return DENY, f"{real.name} 是习惯的本体 / 记录，只有用户能改"
    if scope == "notes":
        notes = Path(os.path.realpath(base / "habits" / (habit or "") / "notes"))
        if not habit or not inside(real, notes):
            return DENY, f"这个习惯只能写自己的 notes 文件夹（habits/{habit or '<名字>'}/notes/）"
    return ALLOW, "习惯工作区，可以写"
