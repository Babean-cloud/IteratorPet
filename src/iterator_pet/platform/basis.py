"""“它为什么开口”里的依据文字：AI 状态面板一行、右键菜单一小段。没被工具真读过的条目标“未查证”（U3-2）。"""

from __future__ import annotations


def basis_line(said: dict) -> str:
    """面板里的“依据：A；B（未查证）”。没有依据返回空串。"""
    sources = said.get("sources") or []
    if not sources:
        return ""
    unchecked = said.get("unchecked") or []
    return "依据：" + "；".join(s + ("（未查证）" if s in unchecked else "") for s in sources)


def basis_badge(said: dict) -> str:
    """右键菜单里“（依据 N 个文件）”：只数读过的；有没读过的写“（依据 N 个文件，M 条未查证）”。"""
    sources = said.get("sources") or []
    if not sources:
        return ""
    bad = len(said.get("unchecked") or [])
    return f"（依据 {len(sources) - bad} 个文件" + (f"，{bad} 条未查证" if bad else "") + "）"
