"""brain/tools/fs.py：list_dir / read_file / search。回显绝对路径、固定的“没找到”格式、权限、截断、软链接。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from iterator_pet.brain.habits.grants import GrantStore
from iterator_pet.brain.tools import fs
from iterator_pet.brain.tools.fs import DATA_NOTE, ReadTools, not_found
from iterator_pet.brain.tools.paths import Env
from test_tools_paths import make_link


def real(path) -> Path:
    return Path(os.path.realpath(path))


@pytest.fixture
def world(tmp_path):
    ws = tmp_path / "ws"
    notes = ws / "habits" / "idea-capture" / "notes"
    notes.mkdir(parents=True)
    (notes / "ideas.md").write_text("## 2026-11-10\n- 做一个雨世界地图\n- 给桌宠加听写\n\n## 2026-11-12\n- 研究 Ollama 本地模型\n",
                                    encoding="utf-8")
    (notes / "research.md").write_text("Ollama 的显存要求，见下表\n", encoding="utf-8")
    (ws / "habits" / "idea-capture" / "SKILL.md").write_text("---\nname: idea-capture\n---\n", encoding="utf-8")
    (ws / ".git").mkdir()
    (ws / ".git" / "config").write_text("Ollama 秘密", encoding="utf-8")
    task = tmp_path / "task"
    task.mkdir()
    (task / "待续.md").write_text("明天继续写报告\n", encoding="utf-8")
    grant = tmp_path / "grant"
    grant.mkdir()
    (grant / "课表.txt").write_text("周三 下午 Ollama 工作坊\n", encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    (other / "私人.txt").write_text("Ollama 私人日记\n", encoding="utf-8")
    grants = GrantStore(tmp_path / "grants.json")
    grants.add(grant)
    env = Env(ws, task, grants)
    return env, {"ws": ws, "notes": notes, "task": task, "grant": grant, "other": other}


def chat(env, max_chars=1500):
    return ReadTools(env, "chat", max_chars)


# -- 固定格式 -----------------------------------------------------------------------

def test_not_found_format_is_fixed():
    assert not_found("x.md", ["A", "B"]) == "没找到 x.md。找过：A、B。提示：习惯的笔记在 习惯:<名字>/notes/"


def test_read_missing_file_uses_fixed_format_with_absolute_path(world):
    env, d = world
    got = chat(env).read_file("习惯:idea-capture/notes/nothing.md")
    assert got == not_found("习惯:idea-capture/notes/nothing.md", [real(d["notes"] / "nothing.md")])
    assert got.startswith("没找到 习惯:idea-capture/notes/nothing.md。找过：") and "习惯:<名字>/notes/" in got


def test_missing_habit_uses_fixed_format_and_lists_existing(world):
    env, d = world
    got = chat(env).read_file("习惯:ideas/notes/ideas.md")
    assert got.startswith("没找到 习惯:ideas/notes/ideas.md。找过：" + str(d["ws"] / "habits"))
    assert "idea-capture" in got and "提示：习惯的笔记在" in got


def test_list_missing_dir_uses_fixed_format(world):
    env, _ = world
    assert chat(env).list_dir("任务:不存在").startswith("没找到 任务:不存在。找过：")


def test_search_without_hits_uses_fixed_format_and_names_where_it_looked(world):
    env, d = world
    got = chat(env).search("完全不存在的词")
    assert got.startswith("没找到 完全不存在的词。找过：") and "提示：习惯的笔记在" in got
    for root in (d["ws"], d["task"], d["grant"]):
        assert str(real(root)) in got
    assert str(real(d["other"])) not in got


def test_bad_path_gives_plain_chinese_reason_not_empty(world):
    env, _ = world
    assert "路径有问题" in chat(env).read_file("笔记:x")
    assert "路径有问题" in chat(env).list_dir("")
    assert chat(env).search("  ").startswith("search 要给 query")


# -- list_dir -----------------------------------------------------------------------

def test_list_dir_echoes_absolute_path_and_hides_git(world):
    env, d = world
    got = chat(env).list_dir("习惯:idea-capture/notes")
    assert got.startswith(DATA_NOTE + "\n目录：" + str(real(d["notes"])) + "（习惯工作区）")
    assert "ideas.md  (" in got and "research.md" in got
    top = chat(env).list_dir(str(d["ws"]))
    assert "habits/" in top and ".git" not in top


def test_list_dir_on_a_file_points_to_read_file(world):
    env, d = world
    assert "read_file" in chat(env).list_dir(str(d["notes"] / "ideas.md"))


def test_list_dir_caps_entries(world, monkeypatch):
    env, d = world
    monkeypatch.setattr(fs, "LIST_LIMIT", 3)
    for i in range(6):
        (d["task"] / f"f{i}.txt").write_text("x", encoding="utf-8")
    assert "另有 4 项没列出" in chat(env).list_dir("任务:")           # 共 7 项（含待续.md）


# -- read_file ----------------------------------------------------------------------

def test_read_file_by_every_spelling(world):
    env, d = world
    for spelling in ("习惯:idea-capture/notes/ideas.md", str(d["notes"] / "ideas.md")):
        got = chat(env).read_file(spelling)
        assert got.startswith(DATA_NOTE + "\n文件：" + str(real(d["notes"] / "ideas.md")) + "（习惯工作区）\n")
        assert "做一个雨世界地图" in got
    got = chat(env).read_file("任务:待续.md")
    assert "明天继续写报告" in got and "（任务文件夹）" in got
    assert "（授权文件夹）" in chat(env).read_file(str(d["grant"] / "课表.txt"))


def test_read_file_truncates_and_says_how_much_is_left(world):
    env, d = world
    (d["task"] / "长.txt").write_text("甲" * 100 + "乙" * 100, encoding="utf-8")
    got = chat(env, max_chars=60).read_file("任务:长.txt")
    assert "甲" * 60 in got and "乙" not in got
    assert "共 200 字，还有 140 字没给" in got and "search" in got
    nxt = chat(env, max_chars=60).read_file("任务:长.txt", offset=100)
    assert "乙" * 60 in got + nxt and "第 101–160 字" in nxt
    small = chat(env, max_chars=500).read_file("任务:长.txt", limit=10)           # limit 只能更小，不能更大
    assert "甲" * 10 in small and "甲" * 11 not in small


def test_task_limit_is_larger_than_chat_limit(world):
    env, d = world
    (d["task"] / "长.txt").write_text("字" * 5000, encoding="utf-8")
    assert "还有" in ReadTools(env, "chat", 1500).read_file("任务:长.txt")
    assert "还有" not in ReadTools(env, "task", 20000).read_file("任务:长.txt")


def test_read_file_binary_and_empty_and_directory(world):
    env, d = world
    (d["task"] / "x.bin").write_bytes(b"\x00\x01\x02" * 10)
    (d["task"] / "空.txt").write_text("", encoding="utf-8")
    assert "二进制文件" in chat(env).read_file("任务:x.bin")
    assert "这个文件是空的" in chat(env).read_file("任务:空.txt")
    assert "list_dir" in chat(env).read_file("任务:")


def test_read_file_converts_documents(world, monkeypatch):
    env, d = world
    (d["task"] / "课件.pdf").write_bytes(b"%PDF-1.4 fake")
    monkeypatch.setattr(fs, "read_document", lambda path: f"转出来的文字：{Path(path).name}")
    assert "转出来的文字：课件.pdf" in chat(env).read_file("任务:课件.pdf")
    monkeypatch.setattr(fs, "read_document", lambda path: (_ for _ in ()).throw(fs.DocError("这不是有效的 PDF 文件")))
    assert "这不是有效的 PDF 文件" in chat(env).read_file("任务:课件.pdf")


# -- 权限 ---------------------------------------------------------------------------

def test_chat_cannot_read_outside_the_three_places_and_gets_the_reason(world):
    env, d = world
    for call in (lambda t: t.read_file(str(d["other"] / "私人.txt")), lambda t: t.list_dir(str(d["other"])),
                 lambda t: t.search("Ollama", where=str(d["other"]))):
        got = call(chat(env))
        assert got.startswith("不能读：") and "只能读习惯工作区、任务文件夹和授权文件夹" in got
        assert "私人日记" not in got
    assert "私人日记" in ReadTools(env, "task").read_file(str(d["other"] / "私人.txt"))        # 任务可以读其他地方


def test_protected_dirs_are_refused(world):
    env, d = world
    assert chat(env).read_file(str(d["ws"] / ".git" / "config")).startswith("不能读：")
    assert chat(env).list_dir(str(d["ws"] / ".git")).startswith("不能读：")


def test_symlink_pointing_out_is_refused_for_chat(world):
    env, d = world
    make_link(d["task"] / "out", d["other"])
    assert chat(env).read_file("任务:out/私人.txt").startswith("路径有问题")                 # 前缀写法直接拒
    absolute = chat(env).read_file(str(d["task"] / "out" / "私人.txt"))
    assert absolute.startswith("不能读：") and "私人日记" not in absolute                      # 绝对路径按真身判断
    hits = chat(env).search("私人日记")
    assert "私人.txt" not in hits and hits.startswith("没找到")                                 # 搜索不会顺着链接翻出去


# -- search -------------------------------------------------------------------------

def test_search_returns_path_line_snippet_across_the_three_places(world):
    env, d = world
    got = chat(env).search("ollama")                                  # 不分大小写
    assert got.startswith(DATA_NOTE)
    lines = [ln for ln in got.splitlines() if ":" in ln and str(real(d["ws"])) in ln or str(real(d["grant"])) in ln]
    assert f"{real(d['notes'] / 'ideas.md')}:6:- 研究 Ollama 本地模型" in got
    assert f"{real(d['notes'] / 'research.md')}:1:Ollama 的显存要求，见下表" in got
    assert f"{real(d['grant'] / '课表.txt')}:1:周三 下午 Ollama 工作坊" in got
    assert "私人" not in got and "秘密" not in got, "其他地方和 .git 不搜"
    assert lines


def test_search_needs_all_words_on_the_same_line(world):
    env, _ = world
    assert "研究 Ollama" in chat(env).search("研究 ollama")
    assert chat(env).search("雨世界 Ollama").startswith("没找到")


def test_search_where_narrows_to_a_folder_or_file(world):
    env, d = world
    got = chat(env).search("Ollama", where="习惯:idea-capture/notes/research.md")
    assert "research.md:1" in got and "ideas.md" not in got and "课表" not in got
    got = chat(env).search("Ollama", where="任务:")
    assert got.startswith("没找到")


def test_search_skips_binary_big_files_and_documents(world, monkeypatch):
    env, d = world
    (d["task"] / "a.bin").write_bytes(b"\x00Ollama\x00")
    (d["task"] / "课件.pdf").write_text("Ollama in a pdf", encoding="utf-8")
    monkeypatch.setattr(fs, "SEARCH_FILE_BYTES", 1000)
    (d["task"] / "巨大.txt").write_text("Ollama " * 400, encoding="utf-8")
    got = chat(env).search("Ollama", where="任务:")
    assert got.startswith("没找到")


def test_search_hit_cap_says_there_is_more(world, monkeypatch):
    env, d = world
    (d["task"] / "多.txt").write_text("\n".join(f"点子{i} Ollama" for i in range(30)), encoding="utf-8")
    got = chat(env, 5000).search("点子", where="任务:", limit=5)
    assert got.count("多.txt:") == 5 and "还有更多命中没列出" in got
    exact = chat(env, 5000).search("点子", where="任务:", limit=30)               # 上限 20（SEARCH_HITS）
    assert exact.count("多.txt:") == 20
    (d["task"] / "少.txt").write_text("唯一的\n", encoding="utf-8")
    assert "还有更多" not in chat(env).search("唯一的", where="任务:")


def test_search_with_no_roots_still_answers(tmp_path):
    got = ReadTools(Env(), "chat").search("x")
    assert got.startswith("没找到 x。找过：（没有可搜的文件夹）")


def test_search_results_are_clipped(world):
    env, d = world
    (d["task"] / "多.txt").write_text("\n".join("点子" + "很长" * 30 for _ in range(15)), encoding="utf-8")
    got = chat(env, max_chars=300).search("点子", where="任务:")
    assert "还有" in got and len(got) < 700
