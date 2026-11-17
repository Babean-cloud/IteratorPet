"""U3-2：回答依据的核对——sources 里写的文件，这次工具真读过才算查证；没读过的标"未查证"，但不拦回复。"""

from iterator_pet.brain.director import verify_sources
from iterator_pet.brain.tools.fs import ReadTools
from iterator_pet.brain.tools.paths import Env

from test_chat_files import Script, make_director, run_chat, sim_for, world  # noqa: F401  (world 是 fixture)

IDEAS = "习惯:idea-capture/notes/ideas.md"
RESEARCH = "习惯:idea-capture/notes/research.md"


def test_read_a_sources_a_and_b_marks_b_unchecked(world):
    client = Script({"need": [{"tool": "read_file", "path": IDEAS}]},
                    {"say": "记过雨世界地图。", "sources": [IDEAS, RESEARCH]})
    director = make_director(world, client)
    _, action, _, error, *_ = run_chat(director, director._chat_tools(None))
    assert error is None and list(action["sources"]) == [IDEAS, RESEARCH]
    director.apply(sim_for(), action, "chat", user_text="之前帮我记过哪些点子")
    said = director.last_said
    assert said["text"] == "记过雨世界地图。", "核对不拦回复"
    assert said["sources"] == [IDEAS, RESEARCH] and said["unchecked"] == [RESEARCH]
    assert director.status()["last_said"]["unchecked"] == [RESEARCH]


def test_absolute_path_in_sources_matches_a_prefixed_read(world):
    absolute = str(world["habits"].path("idea-capture") / "notes" / "ideas.md")
    client = Script({"need": [{"tool": "read_file", "path": IDEAS}]}, {"say": "好。", "sources": [absolute]})
    director = make_director(world, client)
    _, action, *_ = run_chat(director, director._chat_tools(None))
    director.apply(sim_for(), action, "chat")
    assert director.last_said["unchecked"] == []


def test_search_hits_and_listing_count_as_read(world):
    client = Script({"need": [{"tool": "search", "query": "听写", "where": "习惯:idea-capture"}]},
                    {"say": "有。", "sources": [IDEAS, RESEARCH]})
    director = make_director(world, client)
    _, action, *_ = run_chat(director, director._chat_tools(None))
    director.apply(sim_for(), action, "chat")
    assert director.last_said["unchecked"] == [], "search 命中的两个文件都算搜到过"
    tools = ReadTools(Env(world["habits"].root, world["task"], world["grants"]), "chat", 1500)
    tools.list_dir("习惯:idea-capture/notes")
    assert str(world["habits"].path("idea-capture") / "notes") in tools.touched


def test_nothing_read_means_everything_unchecked_and_unresolvable_is_kept_raw(world):
    director = make_director(world, Script({"say": None}))
    director.apply(sim_for(), {"say": "我记过。", "sources": [IDEAS, "乱写的:路径"]}, "chat")
    assert director.last_said["unchecked"] == [IDEAS, "乱写的:路径"]
    assert verify_sources([], [], None) == []
    assert verify_sources(["x"], ["x"], None) == []          # 没有环境就按原样比


def test_refused_reads_do_not_count(world):
    client = Script({"need": [{"tool": "read_file", "path": str(world["other"] / "私人.txt")}]},
                    {"say": "读不了。", "sources": [str(world["other"] / "私人.txt")]})
    director = make_director(world, client)
    _, action, *_ = run_chat(director, director._chat_tools(None))
    director.apply(sim_for(), action, "chat")
    assert director.last_said["unchecked"] == [str(world["other"] / "私人.txt")]


def test_panel_and_menu_show_unchecked():
    from iterator_pet.platform.basis import basis_badge, basis_line

    said = {"sources": [IDEAS, RESEARCH], "unchecked": [RESEARCH]}
    assert basis_line(said) == f"依据：{IDEAS}；{RESEARCH}（未查证）"
    assert basis_badge(said) == "（依据 1 个文件，1 条未查证）"
    assert basis_badge({"sources": [IDEAS], "unchecked": []}) == "（依据 1 个文件）"
    assert basis_badge({"sources": [IDEAS]}) == "（依据 1 个文件）", "旧记录没有 unchecked 字段也行"
    assert basis_line({}) == "" and basis_badge({"sources": []}) == ""
