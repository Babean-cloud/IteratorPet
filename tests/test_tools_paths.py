"""brain/tools/paths.py：三种路径写法、分类、各种写错的情况、软链接绕出去。"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from iterator_pet.brain.habits.grants import GrantStore
from iterator_pet.brain.tools.paths import GRANT, OTHER, TASK, WORKSPACE, Env, PathError, resolve


def real(path) -> Path:
    return Path(os.path.realpath(path))


def make_link(link: Path, target: Path) -> None:
    """软链接；没有权限就退到 Windows 的联接点，都不行就跳过这条测试。"""
    try:
        os.symlink(target, link, target_is_directory=True)
        return
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        done = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True)
        if done.returncode == 0:
            return
    pytest.skip("这台机器建不了软链接 / 联接点")


@pytest.fixture
def world(tmp_path):
    ws = tmp_path / "ws"
    (ws / "habits" / "idea-capture" / "notes").mkdir(parents=True)
    (ws / "habits" / "idea-capture" / "notes" / "ideas.md").write_text("- 点子一\n", encoding="utf-8")
    (ws / "habits" / "daily").mkdir()
    task = tmp_path / "task"
    task.mkdir()
    (task / "报告.md").write_text("报告", encoding="utf-8")
    grant = tmp_path / "grant"
    grant.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    grants = GrantStore(tmp_path / "grants.json")
    grants.add(grant)
    return Env(ws, task, grants), {"ws": ws, "task": task, "grant": grant, "other": other}


def test_absolute_paths_are_classified(world):
    env, d = world
    assert resolve(env, str(d["ws"] / "habits")).kind == WORKSPACE
    assert resolve(env, str(d["task"] / "报告.md")).kind == TASK
    assert resolve(env, str(d["grant"] / "新.txt")).kind == GRANT          # 文件还不存在也能解析
    got = resolve(env, str(d["other"]))
    assert got.kind == OTHER and got.path == real(d["other"])


def test_habit_prefix(world):
    env, d = world
    got = resolve(env, "习惯:idea-capture/notes/ideas.md")
    assert got.path == real(d["ws"] / "habits" / "idea-capture" / "notes" / "ideas.md") and got.kind == WORKSPACE
    assert resolve(env, "习惯：idea-capture\\notes").path == real(d["ws"] / "habits" / "idea-capture" / "notes")   # 全角冒号、反斜杠
    assert resolve(env, "习惯:idea-capture").path == real(d["ws"] / "habits" / "idea-capture")
    assert resolve(env, "习惯:").path == real(d["ws"] / "habits")


def test_task_prefix(world):
    env, d = world
    got = resolve(env, "任务:报告.md")
    assert got.path == real(d["task"] / "报告.md") and got.kind == TASK
    assert resolve(env, "任务:").path == real(d["task"])


def test_unknown_habit_lists_existing_and_marks_not_found(world):
    env, d = world
    with pytest.raises(PathError) as err:
        resolve(env, "习惯:ideas/notes/a.md")
    assert "没有叫「ideas」的习惯" in str(err.value) and "idea-capture" in str(err.value)
    assert err.value.searched == [str(d["ws"] / "habits")]


def test_task_prefix_without_task_dir():
    with pytest.raises(PathError, match="没有设置委托任务的默认文件夹"):
        resolve(Env(workspace=None, task_dir=None), "任务:a.md")


def test_habit_prefix_without_workspace(tmp_path):
    with pytest.raises(PathError, match="没有习惯工作区"):
        resolve(Env(workspace=None, task_dir=tmp_path), "习惯:x/a.md")


@pytest.mark.parametrize("raw, message", [
    ("", "路径是空的"),
    ("   ", "路径是空的"),
    (None, "路径是空的"),
    ("笔记:idea/a.md", "路径前缀不认识"),
    ("notes/ideas.md", "不知道从哪算起"),
    ("ideas.md", "不知道从哪算起"),
])
def test_bad_writing_gives_clear_chinese_error(world, raw, message):
    env, _ = world
    with pytest.raises(PathError, match=message):
        resolve(env, raw)


@pytest.mark.parametrize("raw", ["习惯:idea-capture/../daily/x.md", "习惯:idea-capture/../../../outside.md", "任务:../other/a.md",
                                 "习惯:..", "习惯:../x"])
def test_dotdot_cannot_leave_the_root(world, raw):
    env, _ = world
    with pytest.raises(PathError):
        resolve(env, raw)


def test_symlink_out_of_task_dir_is_refused_with_prefix_and_other_with_absolute(world):
    env, d = world
    (d["other"] / "secret.txt").write_text("别人的", encoding="utf-8")
    make_link(d["task"] / "out", d["other"])
    with pytest.raises(PathError, match="不能跑到它外面"):
        resolve(env, "任务:out/secret.txt")
    got = resolve(env, str(d["task"] / "out" / "secret.txt"))        # 绝对路径：落到真实位置，归“其他”
    assert got.path == real(d["other"] / "secret.txt") and got.kind == OTHER


def test_symlink_inside_the_root_is_fine(world):
    env, d = world
    (d["task"] / "sub").mkdir()
    (d["task"] / "sub" / "a.txt").write_text("a", encoding="utf-8")
    make_link(d["task"] / "alias", d["task"] / "sub")
    got = resolve(env, "任务:alias/a.txt")
    assert got.path == real(d["task"] / "sub" / "a.txt") and got.kind == TASK
