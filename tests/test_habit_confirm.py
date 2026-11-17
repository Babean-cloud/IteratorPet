"""H18：习惯改动可以口头确认（habit_draft → 用户一句"就这样写" → habit_edit confirm）。"""

import json

from iterator_pet.brain.director import DRAFT_WINDOW

from test_habit_author import HABIT, SKILL, World, reply

DRAFT_CREATE = {"op": "create", "brief": "每晚回顾想法", "plan": "建一个习惯：每晚 22:30 回顾当天记下的想法，说一两句。"}
DRAFT = {"habit_draft": DRAFT_CREATE, "say": "我打算这样写……这样写吗？"}
CONFIRM = {"habit_edit": {"op": "create", "confirm": True}, "say": "好。"}


def author_payload(w):
    return json.loads(w.client.calls[0][-1]["content"])


def drafted(tmp_path, *replies):
    w = World(tmp_path, *(replies or (reply(),)))
    w.apply(DRAFT, user_text="我想每晚回顾一下想法，你觉得怎么做")
    assert w.director._habit_pending is not None and not w.client.calls, "草稿只存着，不请求作者"
    return w


def test_confirm_next_turn_writes_with_plan_and_source(tmp_path):
    w = drafted(tmp_path)
    w.apply(CONFIRM, user_text="就这样写")
    w.settle()
    payload = author_payload(w)
    assert payload["user_said"] == "就这样写"
    assert payload["confirmed_plan"]["plan"] == DRAFT_CREATE["plan"]
    assert "上一轮你向用户提议" in payload["confirmed_plan"]["source"] and "就这样写" in payload["confirmed_plan"]["source"]
    habit = w.store.get("idea-review")
    assert habit.title == "想法回顾"
    assert "确认的方案：每晚回顾想法" in w.store.requests("idea-review")
    assert w.director._last_habit_change["name"] == "idea-review", "照常能改回去"
    assert w.director._habit_pending is None


def test_short_confirm_word_works_without_the_model(tmp_path):
    w = drafted(tmp_path)
    w.apply({"say": "嗯"}, user_text="行")
    w.settle()
    assert w.store.get("idea-review").title == "想法回顾" and "confirmed_plan" in author_payload(w)


def test_draft_from_non_chat_reason_is_dropped(tmp_path):
    w = World(tmp_path)
    for reason in ("window", "screen", "agent", "idle"):
        w.apply(DRAFT, reason=reason)
    w.apply(DRAFT, reason="chat", user_text=None)
    assert w.director._habit_pending is None


def test_confirm_from_non_chat_turn_is_invalid(tmp_path):
    w = drafted(tmp_path)
    w.apply(CONFIRM, reason="window")                           # 屏幕引出的"确认"
    w.apply({"say": "嗯"}, reason="idle", user_text="行")
    w.settle()
    assert not w.client.calls and not w.store.list()
    assert w.director._habit_pending is not None, "非聊天轮次不作废草稿"


def test_confirm_after_a_skipped_turn_or_timeout_is_invalid(tmp_path):
    w = drafted(tmp_path)
    w.apply({"say": "哦，这个啊"}, user_text="先不说这个，今天天气怎么样")
    w.apply(CONFIRM, user_text="就这样写")                     # 隔了一轮
    w.settle()
    assert not w.client.calls and not w.store.list()
    w = drafted(tmp_path / "b")
    w.director.clock = lambda c=w.director.clock(): c + DRAFT_WINDOW + 1
    w.apply(CONFIRM, user_text="就这样写")                     # 超过 10 分钟
    w.settle()
    assert not w.client.calls and not w.store.list()


def test_new_draft_overrides_the_old_one(tmp_path):
    w = drafted(tmp_path)
    newer = dict(DRAFT_CREATE, brief="改到 23:00", plan="每晚 23:00 回顾。")
    w.apply({"habit_draft": newer, "say": "那改成 23:00，这样写吗？"}, user_text="改成 23:00 吧")
    assert not w.client.calls and not w.store.list(), "改成……不是确认，也不会直接写"
    w.apply(CONFIRM, user_text="可以")
    w.settle()
    assert author_payload(w)["confirmed_plan"]["plan"] == "每晚 23:00 回顾。"


def test_confirm_without_pending_is_ignored_and_short_word_alone_does_nothing(tmp_path):
    w = World(tmp_path)
    w.apply(CONFIRM, user_text="就这样写")
    w.apply({"say": "嗯"}, user_text="行")
    w.settle()
    assert not w.client.calls and not w.store.list()


def test_update_draft_needs_an_existing_habit_and_confirms_as_update(tmp_path):
    w = World(tmp_path, reply(skill=SKILL + "\n补一句\n"))
    w.store.write("idea-review", SKILL, HABIT, "v1", kind="create")
    w.apply({"habit_draft": {"op": "update", "name": "nope", "plan": "x"}}, user_text="改一下")
    assert w.director._habit_pending is None
    w.apply({"habit_draft": {"op": "update", "name": "idea-review", "brief": "补一句", "plan": "末尾补一句"}},
            user_text="末尾加一句吧")
    w.apply({"habit_edit": {"op": "update", "name": "idea-review", "confirm": True}}, user_text="改吧")
    w.settle()
    assert "补一句" in w.store.get("idea-review").body
    assert author_payload(w)["confirmed_plan"]["brief"] == "补一句"


def test_pending_is_shown_to_the_model_only_on_the_next_user_turn(tmp_path):
    w = drafted(tmp_path)
    obs = w.director.observe(w.sim, "chat", "就这样写")
    assert obs["habit_pending"]["plan"] == DRAFT_CREATE["plan"]
    assert "habit_pending" not in w.director.observe(w.sim, "window")
