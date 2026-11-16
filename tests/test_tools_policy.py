"""brain/tools/policy.py：设计稿 §2.3 的权限表逐格测试 + H14 / H15 + 受保护文件 + 软链接。"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

import pytest

from iterator_pet.brain.habits.grants import GrantStore
from iterator_pet.brain.tools.paths import Env
from iterator_pet.brain.tools.policy import ALLOW, DENY, decide
from test_tools_paths import make_link


@pytest.fixture
def world(tmp_path):
    ws = tmp_path / "ws"
    (ws / "habits" / "idea-capture" / "notes").mkdir(parents=True)
    (ws / "habits" / "idea-capture" / "scripts").mkdir()
    (ws / "habits" / "daily" / "notes").mkdir(parents=True)
    for name in ("SKILL.md", "habit.json", "request.md", "log.jsonl"):
        (ws / "habits" / "idea-capture" / name).write_text("x", encoding="utf-8")
    task, grant, other = tmp_path / "task", tmp_path / "grant", tmp_path / "other"
    for folder in (task, grant, other):
        folder.mkdir()
    grants = GrantStore(tmp_path / "grants.json")
    grants.add(grant)
    paths = {"工作区": ws / "habits" / "idea-capture" / "notes" / "ideas.md", "任务": task / "a.md",
             "授权": grant / "a.md", "其他": other / "a.md"}
    return Env(ws, task, grants), paths, {"ws": ws, "task": task, "grant": grant, "other": other, "tmp": tmp_path}


# 设计稿 §2.3 的表，每一格一个用例：(谁, 动作, 地方) → 结论
TABLE = {
    # 对话（H15）：只能读前三类，写和删一律拒绝
    ("chat", "read", "工作区"): ALLOW, ("chat", "read", "任务"): ALLOW, ("chat", "read", "授权"): ALLOW,
    ("chat", "read", "其他"): DENY,
    **{("chat", act, place): DENY for act in ("write", "delete") for place in ("工作区", "任务", "授权", "其他")},
}
for who in ("task", "habit"):
    TABLE.update({
        (who, "read", "工作区"): ALLOW, (who, "read", "任务"): ALLOW, (who, "read", "授权"): ALLOW,
        (who, "read", "其他"): ALLOW,                                        # 其他地方只读
        (who, "write", "工作区"): ALLOW, (who, "write", "任务"): ALLOW,      # 任务文件夹视为授权（H14）
        (who, "write", "授权"): ALLOW, (who, "write", "其他"): ALLOW,        # 其他地方：只能新建
        (who, "delete", "工作区"): ALLOW, (who, "delete", "任务"): ALLOW, (who, "delete", "授权"): ALLOW,
        (who, "delete", "其他"): DENY,                                       # 其他地方不能删
    })


@pytest.mark.parametrize("who, action, place", sorted(TABLE))
def test_permission_table_cell(world, who, action, place):
    env, paths, _ = world
    verdict, reason = decide(who, action, paths[place], env)
    assert verdict == TABLE[(who, action, place)], reason
    assert reason


def test_chat_denial_explains_itself(world):
    env, paths, _ = world
    assert "只能读习惯工作区、任务文件夹和授权文件夹" in decide("chat", "read", paths["其他"], env)[1]
    assert "委托任务或习惯" in decide("chat", "write", paths["任务"], env)[1]


@pytest.mark.parametrize("who", ["task", "habit"])
@pytest.mark.parametrize("rel", ["SKILL.md", "habit.json", "request.md", "log.jsonl", "scripts/run.ps1", "SKILL.md.", "skill.md "])
def test_protected_habit_files_cannot_be_written_or_deleted(world, who, rel):
    env, _, d = world
    target = d["ws"] / "habits" / "idea-capture" / rel
    for action in ("write", "delete"):
        assert decide(who, action, target, env)[0] == DENY, (rel, action)
    assert decide(who, "read", d["ws"] / "habits" / "idea-capture" / "SKILL.md", env)[0] == ALLOW      # 读不受影响


@pytest.mark.parametrize("who", ["chat", "task", "habit"])
@pytest.mark.parametrize("rel", [".git/config", ".history/20260101/x.md", ".trash/y.md"])
def test_program_managed_dirs_are_denied_for_everyone(world, who, rel):
    env, _, d = world
    for action in ("read", "write", "delete"):
        assert decide(who, action, d["ws"] / rel, env)[0] == DENY, (who, action, rel)


def test_git_dir_inside_a_granted_folder_is_also_protected(world):
    env, _, d = world
    assert decide("task", "write", d["grant"] / ".git" / "HEAD", env)[0] == DENY
    assert decide("chat", "read", d["task"] / ".git" / "config", env)[0] == DENY
    assert decide("task", "write", d["grant"] / "SKILL.md", env)[0] == ALLOW      # 受保护的文件名只管习惯工作区里


def test_gitignore_in_workspace_is_protected_but_not_elsewhere(world):
    env, _, d = world
    assert decide("task", "write", d["ws"] / ".gitignore", env)[0] == DENY
    assert decide("task", "write", d["task"] / ".gitignore", env)[0] == ALLOW


def test_habit_scope_notes_only_own_notes(world):
    env, _, d = world
    own = d["ws"] / "habits" / "idea-capture" / "notes" / "x.md"
    assert decide("habit", "write", own, env, scope="notes", habit="idea-capture")[0] == ALLOW
    assert decide("habit", "write", d["ws"] / "habits" / "daily" / "notes" / "x.md", env, scope="notes", habit="idea-capture")[0] == DENY
    assert decide("habit", "write", d["ws"] / "habits" / "idea-capture" / "other.md", env, scope="notes", habit="idea-capture")[0] == DENY
    assert decide("habit", "write", d["task"] / "a.md", env, scope="notes", habit="idea-capture")[0] == DENY
    assert decide("habit", "write", own, env, scope="notes")[0] == DENY             # 没说是哪个习惯：保守拒绝
    assert decide("habit", "read", d["task"] / "a.md", env, scope="notes", habit="idea-capture")[0] == ALLOW


def test_habit_scope_workspace_and_grants(world):
    env, _, d = world
    other_note = d["ws"] / "habits" / "daily" / "notes" / "x.md"
    assert decide("habit", "write", other_note, env, scope="workspace", habit="idea-capture")[0] == ALLOW
    assert decide("habit", "write", d["grant"] / "a.md", env, scope="workspace", habit="idea-capture")[0] == DENY
    assert decide("habit", "write", d["grant"] / "a.md", env, scope="grants", habit="idea-capture")[0] == ALLOW
    assert decide("habit", "write", d["ws"] / "habits" / "idea-capture" / "habit.json", env, scope="grants")[0] == DENY
    assert decide("habit", "write", other_note, env, scope="bogus")[0] == DENY


def test_task_folder_counts_as_grant_without_a_grants_row(world):
    env, paths, d = world
    assert env.grants.covering(d["task"]) is None
    assert decide("task", "write", paths["任务"], env)[0] == ALLOW           # H14：不用授权表里有这一行
    assert decide("task", "delete", paths["任务"], env)[0] == ALLOW


def test_expired_grant_blocks_outside_new_file_and_stops_reads_for_chat(tmp_path):
    clock = {"now": datetime(2026, 11, 1, 9, 0)}
    folder = tmp_path / "old"
    folder.mkdir()
    grants = GrantStore(tmp_path / "grants.json", now=lambda: clock["now"])
    grants.add(folder)
    env = Env(tmp_path / "ws", None, grants)
    assert decide("task", "write", folder / "a.md", env)[0] == ALLOW
    clock["now"] += timedelta(days=4)                                      # 3 天档过期
    verdict, reason = decide("task", "write", folder / "a.md", env)
    assert verdict == DENY and "过期" in reason
    assert decide("chat", "read", folder / "a.md", env)[0] == DENY          # 过期后对话也读不了
    assert decide("task", "read", folder / "a.md", env)[0] == ALLOW        # 任务读其他地方不受影响


def test_outside_write_refuses_system_and_startup_locations(world, monkeypatch, tmp_path):
    env, _, d = world
    startup = tmp_path / "appdata" / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    startup.mkdir(parents=True)
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    assert decide("task", "write", startup / "evil.bat", env)[0] == DENY
    windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
    if windir:
        assert decide("habit", "write", os.path.join(windir, "x.txt"), env)[0] == DENY
        assert decide("task", "read", os.path.join(windir, "win.ini"), env)[0] == DENY     # 系统位置不提供给任务读
    assert decide("task", "write", d["other"] / ".hidden.txt", env)[0] == DENY            # 不能新建隐藏文件
    assert decide("task", "write", d["other"] / "profile.ps1", env)[0] == DENY


def test_config_dir_is_never_readable(world):
    from iterator_pet.config import config_dir

    env, _, _ = world
    secret = config_dir() / "config.json"
    for who in ("chat", "task", "habit"):
        assert decide(who, "read", secret, env)[0] == DENY
    task_env = Env(None, config_dir().parent, None)         # 就算任务文件夹恰好选在上一层
    assert decide("chat", "read", secret, task_env)[0] == DENY


def test_symlink_out_of_task_dir_is_judged_by_real_target(world):
    env, _, d = world
    (d["other"] / "secret.txt").write_text("别人的", encoding="utf-8")
    make_link(d["task"] / "out", d["other"])
    through_link = d["task"] / "out" / "secret.txt"
    assert decide("chat", "read", through_link, env)[0] == DENY          # 看起来在任务文件夹里，真身在外面
    assert decide("task", "delete", through_link, env)[0] == DENY
    assert decide("task", "write", through_link, env)[0] == ALLOW        # 外面只能新建，和直接写那个位置一样


def test_unknown_request_is_denied(world):
    env, paths, _ = world
    assert decide("robot", "read", paths["任务"], env)[0] == DENY
    assert decide("chat", "execute", paths["任务"], env)[0] == DENY
