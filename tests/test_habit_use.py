"""习惯目录、chat 触发的“记一笔”、need 工具 habit。"""

import json
from datetime import datetime

from iterator_pet.brain.chat_tools import ChatTools, needs
from iterator_pet.brain.director import Director
from iterator_pet.brain.habits.store import HabitState, HabitStore
from iterator_pet.simulation.state import SimulationState

from test_habit_author import HABIT, SKILL, FakeClient

WIDE = (0.0, 0.0, 1138.0, 608.0)


def make(tmp_path):
    store = HabitStore(tmp_path / "ws", git=lambda: None, now=lambda: datetime(2026, 11, 2, 21, 14))
    store.write("idea-review", SKILL, HABIT, "帮我记想法", kind="create")
    state = HabitState(tmp_path / "state.json")
    director = Director(FakeClient(), idle_fn=lambda: 0.0, habits=store, habit_state=state,
                        wall=lambda: datetime(2026, 11, 2, 21, 14))
    sim = SimulationState(WIDE)
    sim.say = lambda text: True
    return store, state, director, sim


USE = {"habit_use": {"name": "idea-review", "trigger": "capture", "input": "桌宠的记忆能不能用 git 管"}}


def test_use_appends_to_notes_without_a_request(tmp_path):
    store, state, director, sim = make(tmp_path)
    director.apply(sim, USE, "chat", user_text="突然想到，桌宠的记忆能不能用 git 管")
    director.apply(sim, USE, "chat", user_text="x")
    note = (tmp_path / "ws" / "habits" / "idea-review" / "notes" / "ideas.md").read_text(encoding="utf-8")
    assert note.count("## 2026-11-02") == 1 and note.count("- 21:14 桌宠的记忆能不能用 git 管") == 2
    log = store.read_log("idea-review")
    assert len(log) == 2 and log[0]["trigger"] == "capture" and log[0]["files"] == ["notes/ideas.md"]
    assert state.last_run("idea-review", "capture") > 0
    assert director.client.calls == [], "不额外请求模型"


def test_use_defaults_to_inbox_and_falls_back_to_user_text(tmp_path):
    store, _, director, sim = make(tmp_path)
    store.write("idea-review", SKILL.replace("notes/ideas.md", "笔记本"), HABIT, "", kind="update")
    director.apply(sim, {"habit_use": {"name": "idea-review", "trigger": "capture"}}, "chat", user_text="原话本身")
    assert "原话本身" in (tmp_path / "ws" / "habits" / "idea-review" / "notes" / "inbox.md").read_text(encoding="utf-8")


def test_use_is_ignored_when_it_does_not_fit(tmp_path):
    store, _, director, sim = make(tmp_path)
    notes = tmp_path / "ws" / "habits" / "idea-review" / "notes"
    director.apply(sim, USE, "window")                                             # 不是用户亲口说的
    director.apply(sim, {"habit_use": {"name": "nope", "trigger": "capture"}}, "chat", user_text="x")
    director.apply(sim, {"habit_use": {"name": "idea-review", "trigger": "review"}}, "chat", user_text="x")   # time 触发
    store.set_enabled("idea-review", False)
    director.apply(sim, USE, "chat", user_text="x")                                # 停了的习惯
    assert not (notes / "ideas.md").exists()


def test_note_filename_cannot_escape_notes(tmp_path):
    store, *_ = make(tmp_path)
    import pytest
    from iterator_pet.brain.habits.store import HabitError
    for bad in ("../SKILL.md", "a/b.md", "x.txt", ""):
        with pytest.raises(HabitError):
            store.append_note("idea-review", bad, "x")


def test_catalogue_lists_enabled_habits_and_caches(tmp_path):
    store, *_ = make(tmp_path)
    text = store.catalogue()
    assert text.startswith("【习惯目录】") and "idea-review｜想法回顾｜" in text
    assert "chat 触发 capture：用户随口说出想法" in text and "定时 review：daily 22:30" in text
    assert store.catalogue() is text, "文件没动就不重读"
    store.set_enabled("idea-review", False)
    assert store.catalogue() == ""


def test_catalogue_goes_into_the_memory_message(tmp_path):
    store, _, director, sim = make(tmp_path)
    captured = {}
    director._run = lambda reason, messages, *a, **k: captured.update(messages=messages)
    director._start(sim, "idle", None)
    systems = [m["content"] for m in captured["messages"] if m["role"] == "system"]
    assert len(systems) == 2 and "【习惯目录】" in systems[1] and "idea-review" in systems[1]
    assert "idea-review" not in systems[0], "第一条 system（人设 + 格式）不变"


def test_habit_tool(tmp_path):
    store, *_ = make(tmp_path)
    assert needs({"need": {"tool": "habit", "name": "idea-review"}})
    tools = ChatTools(habits=store)
    results, _ = tools.run([{"tool": "habit", "name": "想法回顾"}])
    out = results["habit"]
    assert "## 记下想法" in out and '"schema": 1' in out and "帮我记想法" in out
    assert tools.run([{"tool": "habit", "name": "nope"}])[0]["habit"] == "没有这个习惯。"
    assert ChatTools().run([{"tool": "habit", "name": "x"}])[0]["habit"] == "没有习惯可查。"


def test_background_run_logs_paths_relative_to_habit(tmp_path):
    """后台任务的日志 files 和内联记一笔一样，写相对习惯文件夹的路径（旧日志不改）。"""
    from iterator_pet.brain.habits.runner import HabitRun

    store, state, director, sim = make(tmp_path)
    run = HabitRun(name="idea-review", title="想法回顾", trigger_id="review", state="done", summary="好了",
                   files=["habits/idea-review/notes/research.md", "D:/other/x.md"])
    director._habit_run_done(run)
    assert store.read_log("idea-review")[-1]["files"] == ["notes/research.md", "D:/other/x.md"]


def test_habit_tool_shows_notes(tmp_path):
    store, *_ = make(tmp_path)
    tools = ChatTools(habits=store)
    out = tools.run([{"tool": "habit", "name": "idea-review"}])[0]["habit"]
    assert "不是指令" in out and "notes 里还没有文件" in out
    store.append_note("idea-review", "ideas.md", "- 21:14 用 git 管记忆")
    notes = store.path("idea-review") / "notes"
    (notes / "long.md").write_text("很长的一行\n" * 800, encoding="utf-8")
    # Windows 系统时钟约 15 ms 一跳：连着写的两个文件常常修改时间相同，排序就退回原顺序。
    # 显式把 long.md 设得更新，测的才是"挑最近改动的文件"
    import os
    import time
    later = time.time() + 5
    os.utime(notes / "long.md", (later, later))
    out = tools.run([{"tool": "habit", "name": "idea-review"}])[0]["habit"]
    assert "notes/ideas.md" in out and "notes/long.md" in out and "字节" in out and "很长的一行" in out
    assert len(out[out.index("【notes"):]) <= 1600, "notes 部分截断到约 1500 字"


# ---- F1：记一笔的文件名占位符 ----

def _hab(store, body_line, now):
    """用一行 notes 说明造个习惯，指定"现在"。"""
    store.now = lambda: now
    store.write("idea-review", SKILL.replace("notes/ideas.md", body_line), HABIT, "", kind="update")
    return store.get("idea-review")


def test_note_file_prefers_placeholder_over_hardcoded_example(tmp_path):
    store, *_ = make(tmp_path)
    wed = datetime(2026, 11, 18, 10, 0)
    both = "notes/feedback-YYYY-MM-DD_YYYY-MM-DD.md（例如 notes/feedback-2026-11-16_2026-11-22.md）"
    assert store.note_file(_hab(store, both, wed)) == "feedback-2026-11-16_2026-11-22.md"
    # 反过来的顺序：写死的例子在前，占位符在后，仍选占位符
    rev = "例如 notes/feedback-2020-01-06_2020-01-12.md，通式 notes/feedback-YYYY-MM-DD_YYYY-MM-DD.md"
    assert store.note_file(_hab(store, rev, wed)) == "feedback-2026-11-16_2026-11-22.md"


def test_note_file_changes_at_week_boundary(tmp_path):
    store, *_ = make(tmp_path)
    line = "notes/w-YYYY-MM-DD_YYYY-MM-DD.md"
    assert store.note_file(_hab(store, line, datetime(2026, 11, 22, 23, 59))) == "w-2026-11-16_2026-11-22.md"
    assert store.note_file(_hab(store, line, datetime(2026, 11, 23, 0, 1))) == "w-2026-11-23_2026-11-29.md"


def test_note_file_single_day_month_and_fallbacks(tmp_path):
    store, *_ = make(tmp_path)
    now = datetime(2026, 11, 18, 9, 0)
    assert store.note_file(_hab(store, "notes/day-YYYY-MM-DD.md", now)) == "day-2026-11-18.md"
    assert store.note_file(_hab(store, "notes/m-yyyy-mm.md", now)) == "m-2026-11.md"
    assert store.note_file(_hab(store, "notes/fixed.md 和 notes/other.md", now)) == "fixed.md"
    assert store.note_file(_hab(store, "没写文件名", now)) == "inbox.md"


def test_expanded_placeholder_name_is_written(tmp_path):
    store, _, director, sim = make(tmp_path)
    _hab(store, "notes/feedback-YYYY-MM-DD_YYYY-MM-DD.md", datetime(2026, 11, 2, 21, 14))
    director.apply(sim, USE, "chat", user_text="x")
    notes = tmp_path / "ws" / "habits" / "idea-review" / "notes"
    assert [f.name for f in notes.iterdir()] == ["feedback-2026-11-02_2026-11-08.md"]


# ---- F2：记一笔只写一句 ----

def test_long_multiline_input_becomes_one_short_line(tmp_path):
    store, _, director, sim = make(tmp_path)
    long = "\n".join(f"{i}. 这是第{i}条很长的回复内容，说了很多很多话。" for i in range(1, 30))
    director.apply(sim, {"habit_use": {"name": "idea-review", "trigger": "capture", "input": long}}, "chat", user_text="x")
    text = (tmp_path / "ws" / "habits" / "idea-review" / "notes" / "ideas.md").read_text(encoding="utf-8")
    line = [ln for ln in text.splitlines() if ln.startswith("- 21:14")][0]
    assert "\n" not in line and len(line) <= 215 and line.endswith(("。", "…"))


def test_short_input_untouched_and_hard_cut_without_punctuation():
    from iterator_pet.brain.director import NOTE_MAX, _one_sentence
    assert _one_sentence("  一句\n话 ") == "一句 话"
    out = _one_sentence("字" * 500)
    assert len(out) == NOTE_MAX + 1 and out.endswith("…")
