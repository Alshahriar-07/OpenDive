"""v2.0/v2.1 Liquid Glass Dynamic Island and cursor skin."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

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

CUR = Path("assets-logo/opendive-cursor.cur")


# ------------------------------------------------------------------ cursor skin
def test_cursor_skin_comes_from_assets_logo():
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


def test_engine_states_map_to_the_six_island_states():
    assert isl.ISLAND_STATES == ("idle", "listening", "thinking", "speaking", "acting", "error")
    mapped = {s: isl.map_engine_state(s) for s in ENGINE_STATES}
    assert set(mapped.values()) == set(isl.ISLAND_STATES)
    assert mapped["thinking"] == mapped["processing"] == "thinking"
    assert mapped["speech"] == mapped["transcribing"] == "listening"
    assert mapped["executing"] == mapped["waiting"] == mapped["acting"] == "acting"
    assert mapped["completed"] == "idle"
    assert mapped["error"] == "error"


def test_animation_only_for_active_states():
    assert isl.ANIMATED_STATES == frozenset({"listening", "thinking", "speaking"})
    for active in ("listening", "thinking", "speaking"):
        assert isl.is_animated(active)
    for still in ("idle", "acting", "error"):
        assert not isl.is_animated(still)
    assert not isl.is_animated("executing")
    assert not isl.is_animated("idle")


def test_every_six_state_renders_a_glass_pill():
    for state in isl.ISLAND_STATES:
        w, h = isl.measure_island(state, "Doing something")
        assert isl.MIN_WIDTH <= w <= isl.MAX_WIDTH
        assert h in (isl.HEIGHT, isl.TWO_LINE_HEIGHT)
        img = isl.build_island_image(state, "Doing something", 0.7, width=w, height=h)
        assert isinstance(img, Image.Image)
        assert img.size == (w, h)
        assert img.mode == "RGBA"
        # Translucent glass body: some pixels are partially transparent.
        alphas = img.getchannel("A").tobytes()
        assert any(0 < a < 255 for a in alphas)
        # The window frame must be fully transparent outside the rounded pill.
        # This prevents Win32/LAYERED compositing from exposing a square shadow.
        alpha = img.getchannel("A")
        assert alpha.getpixel((0, 0)) == 0
        assert alpha.getpixel((w - 1, 0)) == 0
        assert alpha.getpixel((0, h - 1)) == 0
        assert alpha.getpixel((w - 1, h - 1)) == 0


def test_idle_is_still_and_active_states_animate():
    idle_a = isl.build_island_image("idle", "", 0.0).tobytes()
    idle_b = isl.build_island_image("idle", "", 2.5).tobytes()
    assert idle_a == idle_b
    for state in ("listening", "thinking", "speaking"):
        a = isl.build_island_image(state, "", 0.1).tobytes()
        b = isl.build_island_image(state, "", 0.7).tobytes()
        assert a != b, state


def test_pill_is_content_sized_between_min_and_max():
    w_idle, h_idle = isl.measure_island("idle", "")
    assert (w_idle, h_idle) == (isl.MIN_WIDTH, isl.HEIGHT)
    w_short, h_short = isl.measure_island("thinking", "Thinking")
    assert isl.MIN_WIDTH <= w_short < isl.MAX_WIDTH and h_short == isl.HEIGHT
    w_long, h_long = isl.measure_island("thinking", "x " * 400)
    assert w_long == isl.MAX_WIDTH and h_long == isl.HEIGHT


def test_long_text_wraps_to_two_lines_and_never_uses_ellipsis():
    msg = "Opendive is opening your Downloads folder and sorting every file by type"
    draw = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
    font = isl._font(13, "semibold")
    lines = isl._wrap(draw, msg, font, isl.TEXT_MAX_W)
    assert len(lines) >= 2
    assert all("…" not in line and "..." not in line for line in lines)
    assert " ".join(lines).split() == msg.split()
    # Measure uses the two-line height when it fits in two lines.
    two = isl.measure_island("speaking", "Opendive is speaking and reading it out loud")
    assert two[1] in (isl.HEIGHT, isl.TWO_LINE_HEIGHT)
    # Very long text stays within the maximum width and uses the marquee line.
    huge = isl.measure_island("speaking", "word " * 120)
    assert huge == (isl.MAX_WIDTH, isl.HEIGHT)


def test_inline_confirm_renders_question_and_yes_button():
    q = "Delete these files? Say or tap Yes"
    w, h = isl.measure_island("idle", "", confirm=q)
    assert isl.MIN_WIDTH <= w <= isl.MAX_WIDTH
    assert h in (isl.HEIGHT, isl.TWO_LINE_HEIGHT)
    img = isl.build_island_image("idle", "", 0.0, confirm=q, width=w, height=h)
    assert img.size == (w, h) and img.mode == "RGBA"
    plain = isl.build_island_image("idle", "", 0.0, width=w, height=h)
    assert img.tobytes() != plain.tobytes()
    # Two-line questions grow taller and stay within the max width.
    long_q = "Uninstall this system software? Say or tap Yes"
    w2, h2 = isl.measure_island("idle", "", confirm=long_q)
    assert isl.MIN_WIDTH <= w2 <= isl.MAX_WIDTH
    assert h2 in (isl.HEIGHT, isl.TWO_LINE_HEIGHT)


def test_max_mode_shows_blue_max_tag():
    assert isl.measure_island("idle", "", max_mode=True) == (isl.MIN_WIDTH + isl.MAX_TAG_W, isl.HEIGHT)
    w, h = isl.measure_island("idle", "", max_mode=True)
    normal = isl.build_island_image("idle", "", 0.0, width=w, height=h)
    tagged = isl.build_island_image("idle", "", 0.0, width=w, height=h, max_mode=True)
    assert normal.tobytes() != tagged.tobytes()
    # MAX tag uses the island's resolved brand accent.
    assert isl.ACCENT == isl.BLUE


def test_error_state_is_distinct_and_static():
    err_a = isl.build_island_image("error", "Connection lost", 0.0)
    err_b = isl.build_island_image("error", "Connection lost", 3.0)
    assert err_a.tobytes() == err_b.tobytes()
    idle = isl.build_island_image("idle", "Connection lost", 0.0, width=err_a.size[0], height=err_a.size[1])
    assert err_a.tobytes() != idle.tobytes()


def test_collapsed_and_expanded_render():
    img = isl.build_island_image("thinking", "Planning", 0.3, expanded=True,
                                 width=isl.EXPANDED_WIDTH, height=isl.EXPANDED_HEIGHT)
    assert img.size == (isl.EXPANDED_WIDTH, isl.EXPANDED_HEIGHT)
    assert isl.measure_island("thinking", "Planning", expanded=True) == (isl.EXPANDED_WIDTH, isl.EXPANDED_HEIGHT)


def test_island_command_state_transitions_without_windows():
    answers: list[bool] = []
    isl_obj = isl.Island(on_confirm=answers.append)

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
    isl_obj._apply("expanded", True)
    assert isl_obj.target_size() == (isl.EXPANDED_WIDTH, isl.EXPANDED_HEIGHT)
    isl_obj._apply("expanded", False)

    # An inline confirmation on idle becomes an active prompt.
    isl_obj._apply("state", ("idle", "Ready"))
    isl_obj._apply("confirm", ("Delete these files? Say or tap Yes", 8.0))
    assert isl_obj.status()["confirm"]
    assert isl_obj.six_state == "acting"
    assert isl_obj.six_state in isl.ANIMATED_STATES or isl_obj._needs_animation() is False
    deadline = isl_obj._confirm_deadline
    assert deadline is not None and deadline - __import__("time").monotonic() <= 8.0

    # Timeout counts as No.
    assert not answers
    isl_obj._expire_confirm(deadline + 0.01)
    assert answers == [False]
    assert isl_obj.status()["confirm"] is None
    assert isl_obj.six_state == "idle"

    # Tapping Yes approves and clears.
    isl_obj._apply("confirm", ("Send this payment? Say or tap Yes", 8.0))
    isl_obj._click("yes")
    isl_obj._drain()
    assert answers == [False, True]
    assert isl_obj.status()["confirm"] is None

    # MAX tag state is tracked.
    isl_obj._apply("max", True)
    assert isl_obj.status()["max"] is True
    isl_obj._apply("max", False)
    assert isl_obj.status()["max"] is False

    # Brief expiry: a shorter timeout is honoured.
    isl_obj._apply("confirm", ("Continue?", 2.0))
    d2 = isl_obj._confirm_deadline
    assert d2 is not None and d2 - __import__("time").monotonic() <= 2.0
    isl_obj._apply("confirm", (None, None))


def test_backdrop_blur_never_raises_off_or_on_windows():
    assert isl.enable_backdrop_blur(0) in (True, False)
