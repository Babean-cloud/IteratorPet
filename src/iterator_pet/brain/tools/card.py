"""环境卡片：每个请求都带的“东西都在哪”（设计稿 §2.1）。

路径是程序按当前真实设置算出来的，不靠模型记忆；放在记忆那条 system 消息的末尾。
内容不变时返回的字符串逐字相同（不放秒级时间戳、授权到期只写到“日”），不破坏缓存；
设置一改、习惯一建一删、授权一变，下一次请求自动是新值。约 300 字，习惯多了只列名字和笔记文件名，超长截断。
"""

from __future__ import annotations

import os
from pathlib import Path

from .paths import Env

HABITS_CHARS = 220          # “习惯：”那一行最多多少字
NOTES_PER_HABIT = 4
GRANTS_LISTED = 3


def _notes(folder: Path) -> list[str]:
    """notes/ 下的文件（相对 notes/，正斜杠，按名字排序）。读不了就当没有。"""
    base = folder / "notes"
    try:
        found = sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())
    except OSError:
        return []
    return found


def _habit_line(habits, compact: bool) -> str:
    """每个习惯一段：名字（标题，笔记 …）；compact 时只留名字和笔记文件名。"""
    try:
        rows = habits.list()
    except OSError:
        return ""
    parts = []
    for habit in rows:
        notes = _notes(habit.path)
        shown = "、".join(f"notes/{n}" for n in notes[:NOTES_PER_HABIT]) + ("…" if len(notes) > NOTES_PER_HABIT else "")
        bits = []
        if not compact and habit.title != habit.name:
            bits.append(habit.title)
        if shown:
            bits.append(shown if compact else f"笔记 {shown}")
        if not habit.enabled:
            bits.append("已暂停")
        parts.append(habit.name + (f"（{'，'.join(bits)}）" if bits else ""))
    return "；".join(parts)


def environment_card(env: Env, habits=None) -> str:
    """生成卡片文字。什么都没有（没工作区、没任务文件夹、没授权）就返回空串。"""
    lines = ["【环境】"]
    if env.workspace is not None:
        lines.append(f"习惯工作区：{env.workspace}（习惯在 habits\\<名字>\\，笔记在 habits\\<名字>\\notes\\）")
    if env.task_dir is not None:
        lines.append(f"委托任务的默认文件夹：{env.task_dir}")
    rows = env.grants.list() if env.grants is not None else []
    active = sorted((r for r in rows if r.get("active")), key=lambda r: str(r["path"]).lower())
    if active:
        shown = []
        for row in active[:GRANTS_LISTED]:
            until = row.get("expires_at")
            shown.append(f"{row['path']}（{'到 ' + until[5:10] if until else '长期'}）")
        more = f" 等 {len(active)} 个" if len(active) > GRANTS_LISTED else ""
        lines.append("授权文件夹：" + "；".join(shown) + more)
    elif env.grants is not None:
        lines.append("授权文件夹：无")
    if habits is not None and env.workspace is not None:
        text = _habit_line(habits, compact=False)
        if len(text) > HABITS_CHARS:
            text = _habit_line(habits, compact=True)
        if len(text) > HABITS_CHARS:
            text = text[:HABITS_CHARS] + "…"
        lines.append("习惯：" + (text or "无"))
    return "\n".join(lines) if len(lines) > 1 else ""

