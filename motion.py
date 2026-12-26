"""The small movements of EarNotes' options: soft fades, gliding switches and tabs, and smooth scrolling.

Nothing here waits: a click does its work at once and the movement plays beside it. A timer only runs while something moves.
"""

import math
import time
import tkinter as tk

import look

STEP = 15        # milliseconds between pictures
LONGEST = .04    # a busy moment slows a movement down for a blink instead of making it jump
OVER, OUT, PRESS, RELEASE, TURN, SLIDE = 120, 180, 70, 160, 180, 200
moving = set()   # what is moving now; the background waits for it


class Moving:
    """Calls step(seconds) again and again until it returns False."""
    job = None

    def __init__(self, widget):
        self.widget = widget
        self.clock = widget._root()  # a small window's own timers would vanish with it, and never finish

    def start(self):
        if self.job is None:
            moving.add(self)
            self.last = None
            self.job = self.clock.after(STEP, self._tick)

    def stop(self):
        if self.job is not None:
            self.clock.after_cancel(self.job)
            self.job = None
        moving.discard(self)

    def _tick(self):
        self.job = None
        now = time.perf_counter()
        passed = STEP / 1000 if self.last is None else min(LONGEST, now - self.last)
        self.last = now
        going = False
        try:
            going = self.widget.winfo_exists() and self.step(passed)
        except tk.TclError:  # its window was closed
            pass
        if going and self.job is None:
            self.job = self.clock.after(STEP, self._tick)
        elif not going:
            moving.discard(self)


class Glide(Moving):
    """A number that moves softly to its goal: quick at first, then settling. draw() is called on the way."""

    def __init__(self, widget, value, draw):
        super().__init__(widget)
        self.value = self.goal = value
        self.draw = draw

    def jump(self, goal):
        """Be there now, without drawing."""
        self.stop()
        self.value = self.goal = goal

    def to(self, goal, milliseconds):
        if goal == self.goal:
            return
        if not look.motion_wanted():
            self.jump(goal)
            self.draw()
            return
        self.begin, self.goal, self.gone, self.takes = self.value, goal, 0, milliseconds / 1000
        self.start()

    def step(self, seconds):
        self.gone += seconds
        left = max(0, 1 - self.gone / self.takes)
        self.value = self.goal + (self.begin - self.goal) * left ** 3 if left else self.goal
        self.draw()
        return left > 0


class Wheel(Moving):
    """Makes the mouse wheel glide. notch: how far one notch goes, in units ("pixels" for a Text, "units" for rows)."""

    def __init__(self, widget, notch, units):
        super().__init__(widget)
        self.notch, self.units, self.left, self.place = notch, units, 0.0, None
        widget.bind("<MouseWheel>", self._turned)

    def _turned(self, event):
        if not look.motion_wanted():
            self.stop()
            return None  # Windows' own scrolling
        way = -event.delta / 120 * self.notch
        self.left = way if self.job is None or self.left * way < 0 else self.left + way
        if self.job is None:
            self.place = self._where()
        self.start()
        return "break"

    def _where(self):
        return self.widget.index("@0,0") if self.units == "pixels" else self.widget.yview()[0]

    def step(self, seconds):
        if self._where() != self.place:  # the program or the scroll bar moved it: leave it there
            return False
        first, last = self.widget.yview()
        if (self.left < 0 and first <= 0) or (self.left > 0 and last >= 1):
            return False
        part = self.left * (1 - math.exp(-seconds / .055))
        whole = round(part) or (int(math.copysign(1, self.left)) if self._due(part) else 0)
        if whole:
            self.widget.yview_scroll(whole, self.units)
            self.left -= whole
            self.owed = 0.0
            self.place = self._where()
        return abs(self.left) >= .5

    owed = 0.0

    def _due(self, part):
        """Collects parts too small to show, until they make one row or pixel."""
        self.owed += abs(part)
        return self.owed >= .5


class Slider:
    """The light behind a row of choices. It moves from the old choice to the new one."""

    def __init__(self, glass):
        self.glass = glass
        self.item = glass.create_image(0, 0, anchor="nw", state="disabled")  # the mouse only meets the choices
        self.old = self.box = None
        self.height, self.made, self.picture = 0, None, None
        self.way = Glide(glass, 1.0, self.draw)

    def _now(self):
        return tuple(a + (b - a) * self.way.value for a, b in zip(self.old, self.box))

    def rest(self, box, height):
        """The chosen one was put in place."""
        self.height = height
        if self.way.job is None:
            self.old = box
        self.box = box
        self.draw()

    def go(self, box):
        if self.box is None or not box[2]:
            return
        self.old, self.box = self._now(), box
        self.way.jump(0.0)
        self.way.to(1.0, SLIDE)

    def draw(self):
        if self.box is None:
            return
        x, y, width = (round(value) for value in self._now())
        self.glass.coords(self.item, x, y)
        if (width, self.height) != self.made:
            self.made = (width, self.height)
            self.picture = look.pill(self.glass, width, self.height, "#FFFFFF", 44, 30)
            self.glass.itemconfigure(self.item, image=self.picture)
