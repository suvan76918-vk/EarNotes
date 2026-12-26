import time
import tkinter as tk
from types import SimpleNamespace

import pytest

import look
import motion


@pytest.fixture(scope="module")
def root():
    root = tk.Tk()
    root.geometry("500x400+40+40")
    look.styles(root)
    yield root
    root.destroy()


@pytest.fixture
def glass(root, monkeypatch):
    monkeypatch.setattr(look, "motion_wanted", lambda: True)
    glass = look.Glass(root, 100, lambda w, h: ([], []), still=lambda: True)
    glass.pack(fill="both", expand=True)
    root.update()
    yield glass
    glass.destroy()
    settle(root)


def settle(root, limit=3):
    end = time.monotonic() + limit
    root.update()
    while motion.moving and time.monotonic() < end:
        root.update()
        time.sleep(.002)
    assert not motion.moving  # no timer is left running


def click(button):
    button._mouse(True, True)
    x, y, _ = button.box
    button._released(SimpleNamespace(x=x + 3, y=y + 3))


def test_a_click_works_before_the_movement_ends(root, glass):
    done = []
    button = look.Button(glass, "Go", lambda: done.append(1))
    button.at(10, 10)
    button._mouse(True, False)
    assert motion.moving and button.light.value == 0
    click(button)
    click(button)
    assert done == [1, 1]
    settle(root)
    assert button.light.value == 30 and button.dip.value == 0
    button._mouse(False, False)
    settle(root)
    assert button.light.value == 0


def test_leaving_while_pressed_does_nothing(root, glass):
    done = []
    button = look.Button(glass, "Go", lambda: done.append(1))
    button.at(10, 10)
    button._mouse(True, True)
    button._mouse(False, False)
    button._released(SimpleNamespace(x=400, y=300))
    settle(root)
    assert not done and button.light.value == 0 and button.dip.value == 0


def test_a_button_can_change_or_close_its_window_while_moving(root, glass):
    button = look.Button(glass, "Start", lambda: button.configure(text="Stop", kind="red"), "white")
    button.at(10, 10)
    click(button)
    assert button.light.value == look.Button.KINDS["red"][2]
    button.configure(state="disabled")
    settle(root)
    assert button.light.value == look.Button.KINDS["red"][1] // 2
    window = tk.Toplevel(root)
    other = look.Glass(window, 50, lambda w, h: ([], []))
    other.pack()
    last = look.Button(other, "Close", window.destroy)
    last.at(5, 5)
    click(last)
    settle(root)


def test_switch_glides_both_ways_and_ends_right(root, glass):
    on = tk.BooleanVar(root, False)
    switch = look.Switch(glass, "Keep", on, lambda: None)
    switch.at(10, 10)
    click(switch)
    assert on.get() and switch.knob.value == 0
    settle(root)
    assert switch.knob.value == 1 and switch.light.value == 240
    click(switch)
    click(switch)
    click(switch)
    settle(root)
    assert not on.get() and switch.knob.value == 0 and switch.light.value == 60


def test_the_light_follows_the_chosen_view(root, glass):
    view, shown = tk.StringVar(root, "a"), []
    one, two = (look.Pick(glass, name, view, name, lambda: shown.append(view.get())) for name in ("a", "b"))
    two.at(one.at(10, 10) + 2, 10, 90)
    slider = one.slider
    assert slider is two.slider and slider._now() == one.box
    click(two)
    assert shown == ["b"] and slider._now() == one.box
    settle(root)
    assert slider._now() == two.box and (one.kind, two.kind) == ("quiet", "picked")
    click(one)
    click(two)
    click(one)
    settle(root)
    assert slider._now() == one.box


def test_everything_is_instant_without_motion(root, glass, monkeypatch):
    monkeypatch.setattr(look, "motion_wanted", lambda: False)
    on, view = tk.BooleanVar(root, False), tk.StringVar(root, "a")
    switch = look.Switch(glass, "Keep", on, lambda: None)
    switch.at(10, 10)
    one, two = (look.Pick(glass, name, view, name, lambda: None) for name in ("a", "b"))
    two.at(one.at(10, 60) + 2, 60)
    click(switch)
    click(two)
    assert not motion.moving
    assert switch.knob.value == 1 and one.slider._now() == two.box


def turn(widget, notches):
    widget.event_generate("<MouseWheel>", delta=-120 * notches, x=5, y=5)


@pytest.fixture
def page(root, glass):
    text = tk.Text(glass, width=30, height=8, wrap="word")
    text.insert("1.0", "\n".join(f"line {i}" for i in range(300)))
    text.place(x=0, y=0, width=300, height=150)
    root.update()
    text.count("1.0", "end", "update", "ypixels")
    motion.Wheel(text, 40, "pixels")
    return text


def pixels(text):
    return (text.count("1.0", "@0,0", "ypixels") or (0,))[0] - text.dlineinfo("@0,0")[1]


def test_the_wheel_goes_exactly_as_far_as_before(root, page):
    start = pixels(page)
    turn(page, 1)
    assert pixels(page) == start
    settle(root)
    assert abs(pixels(page) - start - 40) <= 1
    for _ in range(5):
        turn(page, 1)
    settle(root)
    assert abs(pixels(page) - start - 240) <= 1
    turn(page, -20)
    settle(root)
    assert page.yview()[0] == 0


def test_the_wheel_gives_way_to_the_program(root, page):
    turn(page, 10)
    page.after(60, lambda: page.yview_moveto(.5))
    root.after(70, lambda: None)
    end = time.monotonic() + .2
    while time.monotonic() < end:
        root.update()
    settle(root)
    assert abs(page.yview()[0] - .5) < .01


def test_the_list_rolls_by_three_rows(root, glass):
    rows = look.Rows(glass)
    rows.fill(f"Recording {i}" for i in range(100))
    rows.place(x=0, y=0, width=200, height=200)
    motion.Wheel(rows, 3, "units")
    root.update()
    turn(rows, 1)
    settle(root)
    assert round(rows.yview()[0] * 100) == 3
    turn(rows, 60)
    settle(root)
    assert rows.yview()[1] == 1
