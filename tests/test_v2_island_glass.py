"""v2.5 Island (flat Black capsule) and cursor skin/transcript."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from opendive.desktop import island as isl
from opendive.desktop.cursor_skin import (
    BASE_CURSOR_PX,
    default_cursor_skin,
    find_skin,
    load_cursor_skin,
    read_cur_entries,
    skin_for_dpi,
)
from opendive.desktop.overlay import _cursor_skin_frame, reveal_slide, reveal_text

CUR = Path("assets/opendive-cursor.cur")


# ------------------------------------------------------------------ cursor skin
def test_cursor_skin_comes_from_assets():
    assert CUR.is_file()
    found = find_skin()
    assert found is not None and found.resolve() == CUR.resolve()


def test_cur_has_multiple_sizes_and_hotspots():
    entries = read_cur_entries(CUR.read_bytes())
    assert [e["width"] for e in entries] == [32, 48, 64, 96, 128]
    assert entries[0]["hotspot"] == (1, 2)


def test_dpi_scaling_picks_native_size_and_scales_hotspot():
    s96 = skin_for_dpi(96)
    assert s96.image.size == (32, 32) and s96.hotspot == (1, 2)
    s144 = skin_for_dpi(144)
    assert s144.image.size == (48, 48) and s144.hotspot == (1, 2)
    s192 = skin_for_dpi(192)
    assert s192.image.size == (64, 64) and s192.hotspot == (1, 3)


def test_hotspot_scales_when_target_is_between_native_sizes():
    skin = load_cursor_skin(CUR, 40)
    assert skin.image.size == (40, 40)
    assert skin.hotspot[0] in (1, 2) and 1 <= skin.hotspot[1] <= 3


def test_cursor_skin_frame_places_hotspot_on_pointer():
    skin = default_cursor_skin(BASE_CURSOR_PX)
    assert skin is not None
    img, hx, hy = _cursor_skin_frame(skin, (130, 147, 255), 0.8, 0.0)
    assert img.mode == "RGBA"
    assert hx == 4 + skin.hotspot[0] and hy == 4 + skin.hotspot[1]
    # A ripple grows the canvas but keeps the hotspot offset proportional.
    img2, hx2, hy2 = _cursor_skin_frame(skin, (130, 147, 255), 0.8, 0.5)
    assert img2.size[0] > img.size[0]
    assert hx2 == 22 + skin.hotspot[0] and hy2 == 22 + skin.hotspot[1]


# ------------------------------------------------------------------ transcript
def test_transcript_reveals_word_by_word():
    text = "Opendive is opening your downloads folder now"
    assert reveal_text(text, 0.0) == ""
    assert reveal_text(text, 0.05) == ""
    early = reveal_text(text, 0.14)
    assert early and text.startswith(early)
    assert early.endswith(early.split(" ")[-1])  # whole words only
    assert len(early) < len(text)
    assert reveal_text(text, 5.0) == text


def test_transcript_settles_upward_without_bounce():
    values = [reveal_slide(t) for t in (0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.5)]
    assert values[0] == 4 and values[-1] == 0
    assert all(a >= b for a, b in zip(values, values[1:]))


# ------------------------------------------------------------------ island states
ENGINE_STATES = ("idle", "completed", "listening", "speech", "transcribing", "interrupted",
                 "reconnecting", "thinking", "processing", "executing", "speaking", "waiting",
                 "acting", "error")


def test_engine_states_map_to_island_states():
    assert isl.ISLAND_STATES == ("idle", "listening", "thinking", "speaking", "acting", "error", "done", "stopped")
    mapped = {s: isl.map_engine_state(s) for s in ENGINE_STATES}
    assert mapped["thinking"] == mapped["processing"] == "thinking"
    assert mapped["speech"] == mapped["transcribing"] == "listening"
    assert mapped["executing"] == mapped["waiting"] == mapped["acting"] == "acting"
    assert mapped["completed"] == "done"
    assert mapped["error"] == "error"
    assert mapped["idle"] == "idle"


def test_animation_only_for_active_states():
    for active in ("listening", "thinking", "speaking", "acting"):
        assert isl.is_animated(active), active
    for still in ("idle", "error", "done", "stopped"):
        assert not isl.is_animated(still), still


def test_sizes_match_the_artboards():
    assert isl.measure_island("idle", "") == (136, 36)
    assert isl.measure_island("listening", "") == (176, 36)
    for state in ("thinking", "speaking", "acting", "error"):
        assert isl.measure_island(state, "Working") == (372, 72), state
    assert isl.measure_island("idle", "", expanded=True) == (372, 118)
    assert isl.measure_island("idle", "", confirm="Delete these files?") == (372, 135)
    w, h = isl.measure_island("done", "")
    assert h == 36 and 80 <= w <= 136
    w, h = isl.measure_island("stopped", "")
    assert h == 36 and 80 <= w <= 136


def test_layout_kinds_and_click_regions():
    assert isl.layout_kind("idle") == "idle"
    assert isl.layout_kind("listening") == "listening"
    assert isl.layout_kind("thinking") == "working"
    assert isl.layout_kind("idle", expanded=True) == "controls"
    assert isl.layout_kind("idle", confirm="Continue?") == "confirm"
    assert isl.layout_kind("completed") == "done"
    assert isl.layout_kind("stopped") == "stopped"
    names = [r[0] for r in isl.regions_for("confirm", 372, 135)]
    assert names == ["no", "yes"]
    names = [r[0] for r in isl.regions_for("controls", 372, 118)]
    assert names == ["toggle", "live", "stop", "open"]


def test_every_state_renders_a_flat_black_capsule():
    for state in isl.ISLAND_STATES:
        w, h = isl.measure_island(state, "Doing something")
        img = isl.build_island_image(state, "Doing something", 0.7, width=w, height=h, pop_t=1.0)
        assert isinstance(img, Image.Image)
        assert img.size == (w, h) and img.mode == "RGBA"
        alpha = img.getchannel("A")
        # Transparent outside the rounded capsule.
        for corner in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)):
            assert alpha.getpixel(corner) == 0
        # Flat Black surface: the interior (top centre, inside the 1 px ring) is Black.
        assert alpha.getpixel((w // 2, 4)) == 255
        assert img.getpixel((w // 2, 4))[:3] == isl.BLACK


def test_idle_is_still_and_active_states_animate():
    idle_a = isl.build_island_image("idle", "").tobytes()
    idle_b = isl.build_island_image("idle", "", 2.5).tobytes()
    assert idle_a == idle_b
    for state in ("listening", "thinking", "speaking", "acting"):
        a = isl.build_island_image(state, "", 0.1).tobytes()
        b = isl.build_island_image(state, "", 0.7).tobytes()
        assert a != b, state


def test_confirm_renders_question_and_no_yes_buttons():
    q = "Delete these files? Say or tap Yes"
    w, h = isl.measure_island("idle", "", confirm=q)
    img = isl.build_island_image("idle", "", 0.0, confirm=q, width=w, height=h)
    plain = isl.build_island_image("idle", "", 0.0, width=w, height=h)
    assert img.tobytes() != plain.tobytes()
    # The countdown bar drains over the 8 s lifetime.
    early = isl.build_island_image("idle", "", 0.0, confirm=q, width=w, height=h, confirm_elapsed=0.0)
    late = isl.build_island_image("idle", "", 0.0, confirm=q, width=w, height=h, confirm_elapsed=7.5)
    assert early.tobytes() != late.tobytes()


def test_max_mode_shows_blue_max_tag():
    normal = isl.build_island_image("idle", "", 0.0, width=136, height=36, max_mode=False)
    tagged = isl.build_island_image("idle", "", 0.0, width=136, height=36, max_mode=True)
    assert normal.tobytes() != tagged.tobytes()
    assert isl.ACCENT == isl.BLUE


def test_entrance_pop_and_done_check_animate():
    full = isl.build_island_image("idle", "", 0.0, pop_t=1.0, width=136, height=36)
    pop = isl.build_island_image("idle", "", 0.0, pop_t=0.05, width=136, height=36)
    assert full.tobytes() != pop.tobytes()
    done0 = isl.build_island_image("done", "", 0.0, done_t=0.0)
    done1 = isl.build_island_image("done", "", 0.0, done_t=1.0)
    assert done0.tobytes() != done1.tobytes()


def test_content_cross_fade_changes_frame():
    prev = {"kind": "idle", "state": "idle", "text": "", "live": False, "confirm": None, "max": False, "level": None}
    mid = isl.build_island_image("thinking", "Working", 0.2, content_t=0.5, prev=prev, pop_t=1.0)
    done = isl.build_island_image("thinking", "Working", 0.2, content_t=1.0, pop_t=1.0)
    assert mid.tobytes() != done.tobytes()


def test_spring_morph_moves_and_settles():
    spring = isl.MorphSpring(136, 36)
    spring.set_target(372, 118)
    assert spring.active
    frames = 0
    while spring.update(1.0 / 60.0) and frames < 600:
        frames += 1
    assert not spring.active
    assert (round(spring.w), round(spring.h)) == (372, 118)
    assert 5 <= frames <= 120
    pos, vel = isl.spring_step(0.0, 0.0, 100.0, 1.0 / 60.0)
    assert pos > 0 and vel > 0


def test_reduced_motion_skips_pop():
    full = isl.build_island_image("idle", "", pop_t=1.0, width=136, height=36, reduced=True)
    early = isl.build_island_image("idle", "", pop_t=0.05, width=136, height=36, reduced=True)
    assert full.tobytes() == early.tobytes()


def test_island_command_state_transitions_without_windows():
    answers: list[bool] = []
    quits: list[int] = []
    isl_obj = isl.Island(on_confirm=answers.append, on_quit=lambda: quits.append(1))

    isl_obj._apply("state", ("executing", "Delete 5 files"))
    assert isl_obj.six_state == "acting"
    isl_obj._apply("state", ("waiting", "Delete 5 files"))
    assert isl_obj.six_state == "acting"
    isl_obj._apply("state", ("error", "Connection lost"))
    assert isl_obj.six_state == "error"

    isl_obj._apply("state", ("idle", "Ready"))
    assert isl_obj.six_state == "idle"
    assert not isl_obj._needs_animation()
    isl_obj._apply("state", ("listening", "Listening"))
    assert isl_obj._needs_animation()
    isl_obj._apply("state", ("idle", "Ready"))
    isl_obj._apply("expanded", True)
    assert isl_obj.target_size() == (372, 118)
    assert isl_obj.status()["kind"] == "controls"
    isl_obj._apply("expanded", False)
    assert isl_obj.status()["kind"] == "idle"

    # An inline confirmation becomes the expanded confirm capsule.
    isl_obj._apply("state", ("idle", "Ready"))
    isl_obj._apply("confirm", ("Delete these files? Say or tap Yes", 8.0))
    assert isl_obj.status()["confirm"]
    assert isl_obj.status()["kind"] == "confirm"
    assert isl_obj.target_size() == (372, 135)
    deadline = isl_obj._confirm_deadline
    assert deadline is not None and deadline - __import__("time").monotonic() <= 8.0

    # Timeout counts as No.
    assert not answers
    isl_obj._expire_confirm(deadline + 0.01)
    assert answers == [False]
    assert isl_obj.status()["confirm"] is None
    assert isl_obj.status()["kind"] == "idle"

    # Tapping Yes approves and clears.
    isl_obj._apply("confirm", ("Send this payment? Say or tap Yes", 8.0))
    isl_obj._click("yes")
    isl_obj._drain()
    assert answers == [False, True]
    assert isl_obj.status()["confirm"] is None

    # Tapping No declines.
    isl_obj._apply("confirm", ("Continue?", 8.0))
    isl_obj._click("no")
    isl_obj._drain()
    assert answers[-1] is False

    # Right-click quit reaches on_quit.
    isl_obj._click("quit")
    assert quits == [1]

    # MAX tag state is tracked.
    isl_obj._apply("max", True)
    assert isl_obj.status()["max"] is True
    isl_obj._apply("max", False)
    assert isl_obj.status()["max"] is False


def test_island_is_flat_not_glass():
    # The v2.5 island never enables backdrop blur, glass tint or gradients.
    assert isl.enable_backdrop_blur(0) is False
    src = Path("src/opendive/desktop/island.py").read_text(encoding="utf-8")
    assert "GaussianBlur" in src  # content blur only
    assert "acrylic" not in src.lower() and "DwmSetWindowAttribute" not in src
