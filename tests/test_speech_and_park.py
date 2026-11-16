"""分段说话（模型决定怎么分、每段停多久）和定点待着（角落 / 任意位置 / 拖到哪待哪）。用户 2026-11-16 的两条真机反馈。"""

from __future__ import annotations

from iterator_pet.brain.director import Director, speech_parts
from iterator_pet.brain.planner import SAY_MAX_CHARS, Planner, split_speech
from iterator_pet.simulation import constants as C
from iterator_pet.simulation.state import SimulationState

WIDE = (0.0, 0.0, 1138.0, 608.0)


class NoClient:
    def complete(self, messages, **_):
        return "{}", {}


# -- 分段说话 ------------------------------------------------------------------

def test_long_text_is_split_by_sentence_not_cut():
    text = "第一句话说清楚了。" * 15                     # 135 字，比一个气泡放得下的多
    parts = split_speech(text)
    assert len(parts) >= 2 and all(len(p) <= SAY_MAX_CHARS for p in parts)
    assert "".join(parts) == text.strip(), "拆开但一个字不少"


def test_speech_parts_keeps_model_segments_and_seconds():
    parts = speech_parts(["先说这个。", {"text": "再说那个，这句长一点。", "s": 7}, "", {"text": "  "}])
    assert parts == [("先说这个。", None), ("再说那个，这句长一点。", 7.0)]
    assert speech_parts("就一句") == [("就一句", None)]
    assert speech_parts(None) == [] and speech_parts({"s": 3}) == []


def test_model_hold_seconds_reach_the_bubble():
    sim = SimulationState(WIDE)
    assert sim.say("短句", hold_s=8)
    assert sim.dialogue.hold == 8 * C.GAME_HZ
    sim.say("x" * 40)
    default_hold = sim.dialogue.hold
    assert default_hold >= 5 * C.GAME_HZ, "默认按读的速度：40 字停 5 秒以上"
    sim.say("短", hold_s=999)
    assert sim.dialogue.hold == 30 * C.GAME_HZ, "模型给太离谱的秒数会被夹到 30 秒"


def test_director_says_segments_one_after_another():
    now = [100.0]
    director = Director(NoClient(), clock=lambda: now[0])
    sim = SimulationState(WIDE)
    sim.pool_lines = False
    director.apply(sim, {"say": ["第一段。", {"text": "第二段。", "s": 3}, "第三段。"]}, "chat", user_text="说吧")
    assert sim.dialogue.text == "第一段。"
    assert [t for t, _, _ in director._speech_queue] == ["第二段。", "第三段。"]
    sim.dialogue.cancel()                               # 第一段的气泡收起
    director._tick_parts(sim, now[0])
    assert sim.dialogue.text == "第二段。" and sim.dialogue.hold == 3 * C.GAME_HZ
    director._tick_parts(sim, now[0])
    assert sim.dialogue.text == "第二段。", "气泡还在：不抢"
    sim.dialogue.cancel()
    now[0] += 1.0
    director._tick_parts(sim, now[0])
    assert sim.dialogue.text == "第三段。" and not director._speech_queue


def test_new_reply_drops_unsaid_segments():
    director = Director(NoClient(), clock=lambda: 100.0)
    sim = SimulationState(WIDE)
    sim.pool_lines = False
    director.apply(sim, {"say": ["一。", "二。", "三。"]}, "chat", user_text="说")
    sim.dialogue.cancel()
    director.apply(sim, {"say": "换个话题。"}, "chat", user_text="别说了")
    assert sim.dialogue.text == "换个话题。" and not director._speech_queue


# -- 定点待着 ------------------------------------------------------------------

def test_corner_is_a_spot_not_a_whole_edge():
    sim = SimulationState(WIDE)
    sim.set_territory("top-left")
    t = sim.territory
    assert t["spot"] == (0.1, 0.12) and t["side"] in ("left", "top")
    x, y, w, h = sim._inset()
    rx, ry, rw, rh = sim._territory_rect()
    assert rx < x + 0.3 * w and ry < y + 0.4 * h, "活动范围在左上角，不是整条边"
    assert rw < 0.3 * w and rh < 0.3 * h
    assert sim.territory_config().startswith("spot:0.100,0.120")
    assert "top-left" in sim.territory_text()


def test_territory_config_round_trips():
    sim = SimulationState(WIDE)
    sim.set_territory(None, spot=(0.7, 0.2))
    saved = sim.territory_config()
    other = SimulationState(WIDE)
    other.set_territory(saved)
    assert other.territory["spot"] == sim.territory["spot"]
    other.set_territory("left")
    assert other.territory_config() == "left"
    other.set_territory(None)
    assert other.territory_config() == "" and other.territory_text() is None


def test_planner_park_at_corner_and_point():
    seen = []
    planner = Planner(lambda: 0.0, on_territory=seen.append)
    sim = SimulationState(WIDE)
    planner.load([{"do": "park", "at": "bottom-right"}], sim)
    planner.tick(sim)
    assert sim.territory["spot"] == (0.9, 0.88) and seen[-1].startswith("spot:")
    planner.load([{"do": "park", "at": {"x": 0.5, "y": 0.1}}], sim)
    planner.tick(sim)
    assert sim.territory["spot"] == (0.5, 0.1) and sim.territory["side"] == "top"
    planner.load([{"do": "park", "side": "free"}], sim)
    planner.tick(sim)
    assert sim.territory is None


def test_drop_after_drag_becomes_the_new_spot():
    sim = SimulationState(WIDE, warmup=0)
    version = sim.territory_version
    assert sim.begin_drag("body", sim.creature.chunk0)
    sim.end_drag(fling=False)
    for _ in range(3):
        sim.step(1 / C.GAME_HZ)
    assert sim.territory is not None and "spot" in sim.territory, "松手的地方就是新位置"
    assert sim.territory_version > version, "窗口层看版本号存盘"
