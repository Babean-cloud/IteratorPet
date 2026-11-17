"""F3：窗口感知平时不唤醒（on_call），轻拖一下才看屏幕；auto 下 window 唤醒有 120 秒间隔。"""

import json

from iterator_pet.brain.director import LOW_REASON_GAP, Director

from test_brain import Clock, FakeClient, _director, _settle, _sim


class Eyes:
    """假 perception：数 OCR / request_full 次数，poll 可以假装换了窗口。"""
    level = "ocr"
    stats = None

    def __init__(self):
        class W:
            hwnd, app, title, private, since = 1, "Code.exe", "a.py", False, 0.0
        self.window = W()
        self.changed = False
        self.ocr_calls = 0
        self.full_calls = 0
        self._full_requested = False
        self._ocr_busy = False
        self.text = None

    def poll(self):
        changed, self.changed = self.changed, False
        return self.window, changed

    def describe(self):
        return {"app": "Code", "title": self.window.title, "minutes": 1}

    def ocr_text(self, max_age=90):
        return self.text

    def screen_delta(self, full=False, limit=0):
        return {"screen_text": self.text} if self.text and full else {}

    def request_full(self):
        self.full_calls += 1
        self._full_requested = True

    def maybe_ocr(self, now=None):
        self.ocr_calls += 1
        self._full_requested = False
        self.text = "终端 / 正在编译"
        return True

    def maybe_probe(self, now=None):
        self.ocr_calls += 100


def _wake_director(tmp_path, mode, clock):
    director = _director(tmp_path, {"say": None, "plan": [{"do": "wait", "s": 300}]}, clock=clock)
    director.perception = Eyes()
    director.perception_wake = mode
    director.idle_seconds = 1e9                       # 只看事件，不看"闲久了自己醒"
    return director


def test_on_call_window_switches_never_wake_or_read(tmp_path):
    clock = Clock()
    sim = _sim()
    director = _wake_director(tmp_path, "on_call", clock)
    director.planner.load([{"do": "wait", "s": 3000}], sim)    # 日程占着：只有分数 ≥ 6 才会打断
    for _ in range(12):
        clock.now += 20
        director.perception.changed = True
        director.perception.window.title = f"w{clock.now}"
        director.tick(sim)
    assert not director.client.calls and director.perception.ocr_calls == 0
    assert any("用户切到" in line for line in director.context.activity), "仍然记活动日志"


def _drag(sim, far, ticks):
    sim.pending_events.append("drag")               # 按下时 events 会发这个
    sim.begin_drag("body", (100.0, 100.0))
    sim.drag_to((100.0 + far, 100.0))
    sim.ticks += ticks
    sim.end_drag()


def test_light_drag_peeks_without_moving_territory(tmp_path):
    clock = Clock()
    sim = _sim()
    director = _wake_director(tmp_path, "on_call", clock)
    version = sim.territory_version
    clock.now += 30
    _drag(sim, far=5.0, ticks=10)                   # 5×1.5=7.5 像素、0.25 秒
    assert sim.pending_events == ["drag", "peek"]
    director.tick(sim)
    _settle(director, sim)
    assert director.perception.full_calls == 1 and director.perception.ocr_calls == 1
    assert len(director.client.calls) == 1
    obs = json.loads(director.client.calls[0][-1]["content"])
    assert "轻拖" in obs["event"] and obs["screen_text"] == "终端 / 正在编译"
    assert sim._drop_pending is False and sim.territory_version == version and sim.territory is None


def test_far_or_slow_drag_is_a_move_not_a_peek(tmp_path):
    for far, ticks in ((200.0, 10), (5.0, 80)):     # 拖得远 / 按得久
        clock = Clock()
        sim = _sim()
        director = _wake_director(tmp_path, "on_call", clock)
        clock.now += 30
        _drag(sim, far=far, ticks=ticks)
        assert sim.pending_events == ["drag", "drag_end"]
        director.tick(sim)
        _settle(director, sim)
        assert len(director.client.calls) == 1
        assert "拖" in json.loads(director.client.calls[0][-1]["content"])["event"]
        assert director.perception.ocr_calls == 0 and director.perception.full_calls == 0
        assert sim._drop_pending is True


def test_on_call_drag_does_not_wake_before_release(tmp_path):
    clock = Clock()
    sim = _sim()
    director = _wake_director(tmp_path, "on_call", clock)
    clock.now += 30
    sim.pending_events.append("drag")
    director.tick(sim)
    assert not director.client.calls and director.salience < 6


def test_peek_respects_quiet(tmp_path):
    clock = Clock()
    sim = _sim()
    director = _wake_director(tmp_path, "on_call", clock)
    director.quiet = True
    clock.now += 30
    sim.pending_events.append("peek")
    director.tick(sim)
    assert director.perception.ocr_calls == 0


def test_auto_window_wake_has_a_minimum_gap(tmp_path):
    clock = Clock()
    sim = _sim()
    director = _wake_director(tmp_path, "auto", clock)
    director.planner.clear(sim)                     # 日程空了才会因 window 醒
    clock.now += 30
    director.bump("window")
    director.tick(sim)
    assert not director.client.calls, "离上次请求才 30 秒：window 不够格"
    clock.now += LOW_REASON_GAP
    director.tick(sim)
    _settle(director, sim)
    assert len(director.client.calls) == 1
