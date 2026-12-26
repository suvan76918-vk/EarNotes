"""How EarNotes looks: a slow "fractal glass" gradient with quiet glass cards and buttons on top.

Everything is drawn on one canvas, because ordinary Windows buttons cannot be see-through. The picture is made with numpy:
six colours from cool to warm, bent by vertical glass ribs, one ice-blue light, darker edges and a little grain.
Only the top band moves, slowly, and only while the window is in use and no notes are being written.
"""

import ctypes
import functools
import math
import time
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageTk

import motion

BLACK, WELL, INK, SOFT, MUTED = "#050208", "#0C0514", "#F6F2FA", "#CFC6D8", "#A79DB3"
CORAL, RED, DARK = "#FF9C94", "#D9241A", "#14081F"
STOPS = ((0, "#140533"), (.30, "#5B1BE0"), (.50, "#D04ADB"), (.62, "#FF9E6B"), (.78, "#FF2A1F"), (1, "#5A0410"))
ICE = (207, 230, 255)
TEXT, STRONG = ("Segoe UI", 10), ("Segoe UI Semibold", 10)
ART = Path(__file__).resolve().parent / "logo"
NAME, ICON = ART / "logo/earnotes-logo-on-dark.png", ART / "app-icon/earnotes.ico"
FRAME = 125  # milliseconds between pictures: enough for a slow drift


def rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _palette():
    at = np.linspace(0, 1, 512)
    places, colours = [place for place, _ in STOPS], np.array([rgb(colour) for _, colour in STOPS], float)
    return np.stack([np.interp(at, places, colours[:, i]) for i in range(3)], 1).astype(np.float32)


PALETTE = _palette()


def glass_colours(width, height, band, drift, rows, rib, strength=1.0):
    """The first `rows` pixel rows of the picture, without grain. drift moves the top band and fades out at its lower
    edge, so the moving part and the still part always meet."""
    lines = math.ceil(rows / 4) + 2  # colours change slowly downwards: every 4th row is enough
    y = ((np.arange(lines, dtype=np.float32) + .5) * 4)[:, None]
    columns = (width + 1) // 2  # and every 2nd column
    x = ((np.arange(columns, dtype=np.float32) * 2 + 1) / width)[None]
    down = y / band
    move = np.clip(1 - down, 0, 1)
    move = drift * move * move * (3 - 2 * move)
    ribs = width / rib
    place = (x + 9 / width * np.sin(down * 4.5 - 1.6 * move)) * ribs
    whole = np.floor(place)
    inside = place - whole - .5
    bent = (whole + .5 + inside * .3) / ribs  # each rib squeezes the colour behind it
    below = np.clip((y - band) / max(1, height - band), 0, 1)
    flow = np.sin(bent * 5 + .9 * move) + .6 * np.sin(bent * 9 - down * 2 + 1.3 - .7 * move)
    tone = .10 + .55 * np.minimum(down, 1) + .35 * below + .08 * flow + .16 * (bent - .5)
    colour = PALETTE[(np.clip(tone, 0, 1) * 511).astype(np.int32)]
    light = np.exp(-((bent - .67 - .04 * move) ** 2 / .022 + (down - .34) ** 2 / .16))[..., None] * .8
    colour = colour + (np.array(ICE, np.float32) - colour) * light
    dim = np.interp(down[:, 0], (0, .2, .8, 1.35), (.72, 1, .92, .4)).astype(np.float32)[:, None]
    side = (np.interp(x[0], (0, .42, .68), (.38, .56, 1)) * (1 - .45 * np.abs(2 * x[0] - 1) ** 4)).astype(np.float32)[None]
    rounded = (.9 + .14 * np.cos(inside * 6.283)) * dim * side * strength
    edge = (inside < -.5 + 2 / rib) * 34 * dim * side * strength
    colour = colour * rounded[..., None] + edge[..., None]
    small = Image.fromarray(np.clip(colour, 0, 255).astype(np.uint8))
    return small.resize((columns * 2, lines * 4), Image.Resampling.BILINEAR).crop((0, 0, width, rows))


def rounded(width, height, radius, line=0):
    """A smooth-edged shape as a mask; with line, only its outline."""
    big = Image.new("L", (width * 4, height * 4), 0)
    draw = ImageDraw.Draw(big)
    box = (0, 0, width * 4 - 1, height * 4 - 1)
    if line:
        draw.rounded_rectangle(box, radius * 4, outline=255, width=round(line * 4))
    else:
        draw.rounded_rectangle(box, radius * 4, fill=255)
    return big.resize((width, height), Image.Resampling.BOX)


small_shape = functools.lru_cache(96)(rounded)  # a fade draws the same button many times


def pill(glass, width, height, fill, solid, edge, ring=None):
    """A button's shape: fill this solid, a thin edge, or a ring in a colour around it when the keyboard is on it."""
    picture = Image.new("RGBA", (width, height), rgb(fill) + (0,))
    alpha = small_shape(width, height, height / 2).point(lambda value: value * solid // 255)
    if edge or ring:
        line = small_shape(width, height, height / 2, 2 if ring else 1)
        alpha = ImageChops.lighter(alpha, line.point(lambda value: value if ring else value * edge // 255))
        if ring:
            picture.paste(rgb(ring) + (0,), mask=line)
    picture.putalpha(alpha)
    return ImageTk.PhotoImage(picture, master=glass)


def dark_title(window):
    """A title bar in the same black (Windows 11; older versions ignore it)."""
    window.update_idletasks()
    user = ctypes.windll.user32
    user.GetParent.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(user.GetParent(ctypes.c_void_p(window.winfo_id())))
    red, green, blue = rgb(BLACK)
    for name, value in ((20, 1), (35, red | green << 8 | blue << 16)):
        try:
            ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, name, ctypes.byref(ctypes.c_int(value)), 4)
        except OSError:
            pass


def motion_wanted():
    """False when Windows' animation effects are switched off, or its battery saver is on."""
    wanted, power = ctypes.c_int(1), (ctypes.c_ubyte * 12)()
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(wanted), 0)
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(power))
    return bool(wanted.value) and power[3] != 1


class Glass(tk.Canvas):
    """The background, and the home of everything drawn on it. arrange(width, height) puts the parts in place and returns
    (cards, wells): see-through panels, and solid places inside them for text."""

    def __init__(self, parent, band, arrange, strength=1.0, still=lambda: False):
        super().__init__(parent, bg=BLACK, highlightthickness=0, bd=0, takefocus=1)
        self.scale_by = self.winfo_fpixels("1i") / 96
        self.band_height, self.arrange, self.strength, self.still = band, arrange, strength, still
        self.parts, self.focused, self.sliders = [], None, {}
        self.size, self.later, self.moving, self.drift, self.last = (0, 0), None, None, 0.0, None
        self.phase = 0.0
        self.back = self.create_image(0, 0, anchor="nw")
        self.top = self.create_image(0, 0, anchor="nw")
        self.grain = self.picture = self.top_picture = None
        self.bind("<Configure>", self._resized)
        self.bind("<Destroy>", self._gone)
        self.bind("<Tab>", lambda _event: self._step(1))
        self.bind("<Shift-Tab>", lambda _event: self._step(-1))
        for key in ("<space>", "<Return>"):
            self.bind(key, lambda _event: self.focused and self.focused.invoke())
        self.bind("<FocusOut>", lambda _event: self._focus(None))

    def px(self, value):
        return round(value * self.scale_by)

    # ---- drawing ----

    def _resized(self, event):
        if (event.width, event.height) == self.size:
            return
        self.size = (event.width, event.height)
        self.place_parts()
        if self.later:
            self.after_cancel(self.later)
        self.later = self.after(1 if self.picture is None else 60, self.paint)  # wait for a pause while dragging

    def place_parts(self):
        """Put every part in place again, for example after a button's words changed."""
        if self.size[0] > 1:
            self.shapes = self.arrange(*self.size)

    def paint(self):
        self.later = None
        width, height = self.size
        band = min(self.px(self.band_height), height)
        rib = 28 * self.scale_by
        self.grain = np.random.default_rng(7).normal(0, 2.6, (height, width, 1)).astype(np.int16)
        picture = self._grainy(glass_colours(width, height, band, self.drift, height, rib, self.strength))
        cards, wells = self.shapes
        for x, y, w, h in cards:
            self._panel(picture, x, y, w, h, 20)
        for x, y, w, h in wells:
            shape = rounded(w, h, self.px(12))
            picture.paste(Image.new("RGB", (w, h), WELL), (x, y), shape)
        self.picture = ImageTk.PhotoImage(picture, master=self)
        self.itemconfigure(self.back, image=self.picture)
        self.top_picture = ImageTk.PhotoImage(picture.crop((0, 0, width, band)), master=self)
        self.itemconfigure(self.top, image=self.top_picture)
        if self.moving is None and self.strength == 1 and motion_wanted():
            self.moving = self.after(FRAME, self._move)

    def _grainy(self, image):
        rows = np.asarray(image).astype(np.int16) + self.grain[:image.height]
        return Image.fromarray(np.clip(rows, 0, 255).astype(np.uint8))

    def _panel(self, picture, x, y, w, h, radius):
        """Frosted glass: the picture behind it blurred and darkened, with a thin light edge."""
        behind = picture.crop((x, y, x + w, y + h))
        small = behind.resize((max(1, w // 8), max(1, h // 8)), Image.Resampling.BOX).filter(ImageFilter.GaussianBlur(4))
        frosted = Image.blend(small.resize((w, h), Image.Resampling.BICUBIC), Image.new("RGB", (w, h), "#0E0416"), .62)
        picture.paste(frosted, (x, y), rounded(w, h, self.px(radius)))
        line = rounded(w, h, self.px(radius), 1).point(lambda value: value * 14 // 100)
        picture.paste(Image.new("RGB", (w, h), "white"), (x, y), line)

    def _move(self):
        self.moving = self.after(FRAME, self._move)
        now, before = time.monotonic(), self.last
        self.last = now
        if self.later or motion.moving or self.still() or not self.winfo_viewable() or self.focus_displayof() is None:
            return
        self.phase += min(.2, now - (before or now))
        self.drift = 1.3 * math.sin(self.phase * 2 * math.pi / 28)  # 14 seconds there, 14 seconds back
        width, height = self.size
        band = min(self.px(self.band_height), height)
        if self.top_picture and self.top_picture.width() == width:
            self.top_picture.paste(self._grainy(
                glass_colours(width, height, band, self.drift, band, 28 * self.scale_by, self.strength)))

    def _gone(self, event):
        if event.widget is self:
            for job in (self.later, self.moving):
                if job:
                    self.after_cancel(job)

    # ---- keyboard ----

    def _focus(self, part):
        old, self.focused = self.focused, part
        for one in (old, part):
            if one:
                one.draw()

    def _step(self, way):
        usable = [part for part in self.parts if part.usable()]
        at = usable.index(self.focused) + way if self.focused in usable else (0 if way > 0 else len(usable) - 1)
        if 0 <= at < len(usable):
            self._focus(usable[at])
            return "break"
        self._focus(None)  # past the last one: on to the search box and the lists


class Logo:
    """The name as drawn in the logo, this many pixels wide before Windows' own scaling."""

    def __init__(self, glass, width):
        self.glass = glass
        with Image.open(NAME) as picture:
            width = glass.px(width)
            small = picture.convert("RGBA").resize((width, round(width * picture.height / picture.width)), Image.Resampling.LANCZOS)
        self.picture = ImageTk.PhotoImage(small, master=glass)
        self.item = glass.create_image(0, 0, anchor="nw", image=self.picture)

    def at(self, x, y):
        self.glass.coords(self.item, x, y)


class Words:
    """A line of text. fit: shorten it with … to the width given; otherwise it continues on the next line."""

    def __init__(self, glass, text="", font=TEXT, colour=INK, fit=False):
        self.glass, self.text, self.fit, self.width = glass, text, fit, 0
        self.font = tkfont.Font(root=glass, font=font)
        self.item = glass.create_text(0, 0, anchor="nw", text=text, font=font, fill=colour)

    def at(self, x, y, width=0, anchor="nw"):
        self.width = width
        self.glass.coords(self.item, x, y)
        self.glass.itemconfigure(self.item, anchor=anchor, width=0 if self.fit else max(0, width))
        self._draw()

    def configure(self, text):
        if text != self.text:
            self.text = text
            self._draw()

    def cget(self, _name):
        return self.text

    def _draw(self):
        shown = self.text
        if self.fit and self.width and self.font.measure(shown) > self.width:
            while shown and self.font.measure(shown + "…") > self.width:
                shown = shown[:-1]
            shown = shown.rstrip(" ·") + "…"
        self.glass.itemconfigure(self.item, text=shown)


class Button:
    """kind: white (the one main action), red (stop), glass, or quiet (no edge until the mouse is on it)."""
    KINDS = {  # fill, how solid it is: resting, mouse on it, pressed; edge; words
        "white": ("#FFFFFF", 245, 255, 215, 0, DARK), "red": (RED, 255, 235, 205, 0, "#FFFFFF"),
        "solid": ("#0E0416", 150, 190, 215, 0, INK), "glass": ("#FFFFFF", 26, 48, 70, 40, INK), "quiet": ("#FFFFFF", 0, 30, 52, 0, SOFT),
        "picked": ("#FFFFFF", 0, 10, 26, 0, "#FFFFFF")}  # on top of the light that motion.Slider draws

    def __init__(self, glass, text, command, kind="quiet", font=STRONG, height=32, pad=12):
        self.glass, self.text, self.command, self.kind = glass, text, command, kind
        self.height, self.pad = glass.px(height), glass.px(pad)
        self.font = tkfont.Font(root=glass, font=font)
        self.enabled = self.shown = True
        self.over = self.down = False
        self.box, self.made, self.picture = (0, 0, 0), None, None
        self.tag = f"part{len(glass.parts)}"
        self.image = glass.create_image(0, 0, anchor="nw", tags=self.tag)
        self.label = glass.create_text(0, 0, text=text, font=font, state="disabled")  # the mouse only meets the shape behind it
        for event, over, down in (("<Enter>", True, False), ("<Leave>", False, False), ("<ButtonPress-1>", True, True)):
            glass.tag_bind(self.tag, event, lambda _event, over=over, down=down: self._mouse(over, down))
        glass.tag_bind(self.tag, "<ButtonRelease-1>", self._released)
        glass.parts.append(self)
        self.light = motion.Glide(glass, self._solid(), self.draw)  # how solid it is
        self.dip = motion.Glide(glass, 0, self.draw)  # 1 while it is pressed: the words sink a little

    def _solid(self):
        _fill, rest, over, down, _edge, _ink = self.KINDS[self.kind]
        return (down if self.down else over if self.over else rest) if self.enabled else rest // 2

    def _ease(self, milliseconds):
        self.light.to(self._solid(), milliseconds)
        self.dip.to(int(self.down), milliseconds)

    def _settle(self):
        """What the mouse did not cause, such as being switched off, shows at once."""
        for glide, goal in ((self.light, self._solid()), (self.dip, int(self.down))):
            if glide.goal != goal:
                glide.jump(goal)

    def _words(self):
        x, y, width = self.box
        self.glass.coords(self.label, x + width // 2, y + self.height // 2 + round(self.glass.px(1) * self.dip.value))

    def needs(self):
        return self.font.measure(self.text) + 2 * self.pad

    def at(self, x, y, width=0):
        """Returns where it ends."""
        width = width or self.needs()
        self.box = (x, y, width)
        self.glass.coords(self.image, x, y)
        self.draw()
        return x + width

    def usable(self):
        return self.enabled and self.shown

    def _mouse(self, over, down):
        self.over, self.down = over, down and self.enabled
        self.glass.configure(cursor="hand2" if over and self.enabled else "")
        self._ease(motion.PRESS if self.down else motion.OVER if over else motion.OUT)

    def _released(self, event):
        pressed, self.down = self.down, False
        x, y, width = self.box
        self._ease(motion.RELEASE)
        if pressed and x <= event.x < x + width and y <= event.y < y + self.height:
            self.invoke()

    def invoke(self):
        if self.usable():
            self.command()

    def show(self, shown):
        if shown != self.shown:
            self.shown = shown
            self.glass.itemconfigure(self.image, state="normal" if shown else "hidden")
            self.glass.itemconfigure(self.label, state="disabled" if shown else "hidden")
            self.glass.place_parts()

    def configure(self, text=None, state=None, kind=None):
        words = text is not None and text != self.text
        self.text = text if words else self.text
        self.kind = kind or self.kind
        if state:
            self.enabled = state != "disabled"
        self.draw()
        if words:
            self.glass.place_parts()

    def state(self, wanted):
        self.configure(state="disabled" if "disabled" in wanted else "normal")

    def cget(self, _name):
        return self.text

    def draw(self):
        width = self.box[2]
        if not width:
            return
        self._settle()
        self._words()
        fill, _rest, _over, _down, edge, ink = self.KINDS[self.kind]
        ring = (CORAL if self.kind == "white" else "#FFFFFF") if self.glass.focused is self else None
        made = (width, fill, round(self.light.value), edge, ring)
        if made != self.made:
            self.made = made
            self.picture = pill(self.glass, width, self.height, *made[1:])
            self.glass.itemconfigure(self.image, image=self.picture)
        self.glass.itemconfigure(self.label, text=self.text, fill=ink if self.enabled else "#7E748A")


class Pick(Button):
    """One of a few views: the chosen one is lit."""

    def __init__(self, glass, text, variable, value, command):
        if str(variable) not in glass.sliders:  # made first, so it lies behind the words
            glass.sliders[str(variable)] = motion.Slider(glass)
        self.slider = glass.sliders[str(variable)]
        super().__init__(glass, text, lambda: (variable.set(value), command()))
        self.chosen = lambda: variable.get() == value
        self.kind = "picked" if self.chosen() else "quiet"
        variable.trace_add("write", self._chosen)

    def _chosen(self, *_):
        newly = self.chosen() and self.kind != "picked"
        self.configure(kind="picked" if self.chosen() else "quiet")
        if newly:
            self.slider.go(self.box)

    def at(self, x, y, width=0):
        end = super().at(x, y, width)
        if self.chosen():
            self.slider.rest(self.box, self.height)
        return end


class Choice(Button):
    """A small menu that shows what is chosen."""

    def __init__(self, glass, variable, choices, command):
        super().__init__(glass, variable.get() + "  ▾", self._open, "glass")
        self.menu = tk.Menu(glass, tearoff=0, bg="#1A0F26", fg=INK, activebackground="#4A2A8A", activeforeground="white",
                            selectcolor=CORAL, font=TEXT, bd=0)
        for choice in choices:
            self.menu.add_radiobutton(label=choice, value=choice, variable=variable, command=command)
        variable.trace_add("write", lambda *_: self.configure(text=variable.get() + "  ▾"))

    def _open(self):
        x, y, _width = self.box
        self.menu.tk_popup(self.glass.winfo_rootx() + x, self.glass.winfo_rooty() + y + self.height)


class Switch(Button):
    """An on/off switch with words beside it."""

    def __init__(self, glass, text, variable, command):
        self.variable = variable
        super().__init__(glass, text, self._turn, font=TEXT, height=24)
        self.after_turn = command
        self.knob = motion.Glide(glass, int(variable.get()), self.draw)
        glass.itemconfigure(self.label, anchor="w")
        variable.trace_add("write", self._turned)

    def _turned(self, *_):
        self.knob.to(int(self.variable.get()), motion.TURN)
        self.light.to(self._solid(), motion.TURN)

    def _solid(self):
        return (240 if self.variable.get() else 60 if self.over else 40) // (1 if self.enabled else 2)

    def _words(self):
        x, y, _width = self.box
        self.glass.coords(self.label, x + self.glass.px(44),
                          y + self.height // 2 + round(self.glass.px(1) * self.dip.value))

    def _turn(self):
        self.variable.set(not self.variable.get())
        self.after_turn()

    def needs(self):
        return self.glass.px(44) + self.font.measure(self.text)

    def draw(self):
        on, ring, px = self.variable.get(), self.glass.focused is self, self.glass.px
        self._settle()
        self._words()
        solid, way = round(self.light.value), self.knob.value
        made = (on, ring, solid, round(way, 2), self.box[2])
        if self.box[2] and made != self.made:
            self.made = made
            width, height = px(36), px(20)
            alpha = small_shape(width, height, height / 2).point(lambda value: value * solid // 255)
            line = small_shape(width, height, height / 2, 2 if ring else 1).point(lambda value: value if ring else value * 90 // 255)
            whole = Image.new("RGBA", (self.box[2], self.height), (255, 255, 255, 0))
            body = Image.new("RGBA", (width, height), rgb(CORAL if ring and on else "#FFFFFF") + (0,))
            body.putalpha(ImageChops.lighter(alpha, line))
            gap = px(3)
            knob = small_shape(height - 2 * gap, height - 2 * gap, (height - 2 * gap) / 2)
            colour = tuple(round(off + (dark - off) * way) for off, dark in zip(rgb("#FFFFFF"), rgb(DARK)))
            body.paste(Image.new("RGBA", knob.size, colour + (255,)), (gap + round((width - height) * way), gap), knob)
            whole.paste(body, (0, (self.height - height) // 2))
            self.picture = ImageTk.PhotoImage(whole, master=self.glass)
            self.glass.itemconfigure(self.image, image=self.picture)
        self.glass.itemconfigure(self.label, text=self.text, fill=INK if self.enabled else MUTED)


class Meter:
    """A thin line that shows how loud the sound is."""

    def __init__(self, glass):
        self.glass, self.level, self.place = glass, 0, (0, 0, 0)
        self.line = glass.create_line(0, 0, 0, 0, fill="#6A5C7C", width=glass.px(2))
        self.bar = glass.create_line(0, 0, 0, 0, fill="#FFFFFF", width=glass.px(4), capstyle="round", state="hidden")

    def at(self, x, y, width):
        self.place = (x, y, width)
        self.glass.coords(self.line, x, y, x + width, y)
        self.set(self.level)

    def set(self, level):
        self.level = min(1, level)
        x, y, width = self.place
        self.glass.coords(self.bar, x, y, x + width * self.level, y)
        self.glass.itemconfigure(self.bar, state="normal" if self.level > .01 else "hidden")


class Rows(ttk.Treeview):
    """The list of recordings, with comfortable rows. Used like a Listbox."""

    def __init__(self, parent):
        super().__init__(parent, show="tree", selectmode="browse", style="Rows.Treeview")
        self.known, self.titles, self.shortened = (), [], {}
        self.font = tkfont.Font(root=parent, font=TEXT)
        self.bind("<<TreeviewSelect>>", self._changed)
        self.bind("<Configure>", self._resized)

    def _resized(self, event):
        self.column("#0", width=event.width, stretch=False)
        for number, title in enumerate(self.titles):
            self.item(str(number), text=self._short(title, event.width - 24))

    def _short(self, title, room):
        if (title, room) not in self.shortened:
            self.shortened[title, room] = self._shorten(title, room)
        return self.shortened[title, room]

    def _shorten(self, title, room):
        if self.font.measure(title) <= room:
            return title
        fits, over = 0, len(title)
        while over - fits > 1:  # halving: measuring every length is slow with hundreds of recordings
            middle = (fits + over) // 2
            if self.font.measure(title[:middle] + "…") <= room:
                fits = middle
            else:
                over = middle
        return title[:fits].rstrip() + "…"

    def _changed(self, _event):
        if self.curselection() != self.known:  # chosen by a person, not by the program
            self.known = self.curselection()
            self.event_generate("<<ListboxSelect>>")

    def fill(self, titles):
        super().delete(*self.get_children())
        self.titles, room = list(titles), max(120, self.winfo_width() - 24)
        for number, title in enumerate(self.titles):
            self.insert("", "end", iid=str(number), text=self._short(title, room))
        self.known = ()

    def curselection(self):
        return tuple(int(item) for item in self.selection())

    def choose(self, index):
        self.known = (index,)
        self.selection_set(str(index))
        self.focus(str(index))
        self.see(str(index))


def styles(root):
    """Colours for the few ordinary Windows parts that are left: the list and the scroll bars."""
    style = ttk.Style(root)
    style.theme_use("clam")
    scale = root.winfo_fpixels("1i") / 96
    style.layout("Rows.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    style.layout("Rows.Treeview.Item", [("Treeitem.padding", {"sticky": "nswe", "children": [("Treeitem.text", {"sticky": "we"})]})])
    style.configure("Rows.Treeview", background=WELL, fieldbackground=WELL, foreground=SOFT, font=TEXT, borderwidth=0,
                    rowheight=round(32 * scale))
    style.configure("Rows.Treeview.Item", padding=(round(8 * scale), 0))
    style.map("Rows.Treeview", background=[("selected", "#33204F")], foreground=[("selected", "#FFFFFF")])
    style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    style.configure("Vertical.TScrollbar", troughcolor=WELL, background="#4B3F58", bordercolor=WELL, lightcolor="#4B3F58",
                    darkcolor="#4B3F58", borderwidth=0, relief="flat", gripcount=0, width=round(8 * scale), arrowsize=round(8 * scale))
    style.map("Vertical.TScrollbar", background=[("disabled", WELL), ("active", "#75688A")],
              lightcolor=[("disabled", WELL), ("active", "#75688A")], darkcolor=[("disabled", WELL), ("active", "#75688A")])


def entry(parent, **more):
    return tk.Entry(parent, bg=WELL, fg=INK, insertbackground=INK, relief="flat", bd=0, highlightthickness=0, font=TEXT,
                    selectbackground="#5B3AA8", selectforeground="white", disabledbackground=WELL, **more)


def dialog(parent, title, width, height, arrange):
    """A small window in the same look. Returns (window, glass)."""
    window = tk.Toplevel(parent, bg=BLACK)
    window.withdraw()
    window.title(title)
    window.transient(parent)
    window.resizable(False, False)
    glass = Glass(window, height, arrange, strength=.5)
    glass.pack(fill="both", expand=True)
    width, height = glass.px(width), glass.px(height)
    x = parent.winfo_rootx() + (parent.winfo_width() - width) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - height) // 3
    window.geometry(f"{width}x{height}+{max(0, x)}+{max(0, y)}")
    window.bind("<Escape>", lambda _event: window.destroy())
    return window, glass


def ask_text(parent, title, question, text):
    """One line of text, or None if it was closed."""
    answer = []

    def arrange(width, _height):
        px = glass.px
        heading.at(px(28), px(22))
        words.at(px(28), px(66), width - px(56))
        box.place(x=px(42), y=px(100), width=width - px(84), height=px(24))
        end = width - px(28)
        save.at(end - save.needs(), px(156))
        cancel.at(end - save.needs() - px(8) - cancel.needs(), px(156))
        return [], [(px(28), px(92), width - px(56), px(40))]
    window, glass = dialog(parent, title, 460, 212, arrange)
    heading = Words(glass, title, ("Segoe UI Light", 20))
    words = Words(glass, question, colour=SOFT)
    box = entry(glass)
    box.insert(0, text)

    def done(_event=None):
        answer.append(box.get())
        window.destroy()
    save = Button(glass, "Save", done, "white", pad=20)
    cancel = Button(glass, "Cancel", window.destroy)
    box.bind("<Return>", done)
    open_dialog(window, box)
    box.select_range(0, "end")
    window.grab_set()
    parent.wait_window(window)
    return answer[0] if answer else None


def open_dialog(window, first):
    window.update_idletasks()
    dark_title(window)
    window.deiconify()
    first.focus_set()
