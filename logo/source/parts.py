"""The EarNotes logo as drawing data. Everything is drawn here by hand: no font and no traced artwork."""
INK, PAPER, CORAL, SOFT = "#14081F", "#FFFFFF", "#FF5A3C", "#FF9C94"
WEIGHT = 13
LOOP = "M77.81 42.50 C76.16 23.11 63.81 11.00 48 11 C30 11 17 26 17 46 C17 60 23 67 28 75 C33 83 41 91 50 90 C59 89 64 82 63 73"
JOINED, SPLIT = "M39 47 H78", "M38.5 47 H57"


def letters():
    """'arnotes', with its left edge at 0. Round letters are 68 tall on the centre line, standing on y = 88."""
    x, out = 0, []
    def ring(c): return f"M{c - 34} 54 A34 34 0 1 1 {c + 34} 54 A34 34 0 1 1 {c - 34} 54 Z"
    c = x + 40.5; out.append(ring(c) + f" M{c + 34} 20 V88"); x = c + 40.5 + 19                       # a
    s = x + 6.5; out.append(f"M{s} 20 V88 M{s} 52 C{s} 32 {s + 11} 20 {s + 30} 20.5"); x = s + 36.5 + 10  # r
    s = x + 6.5; out.append(f"M{s} 20 V88 M{s} 50 C{s} 31 {s + 12} 20 {s + 29} 20 C{s + 46} 20 {s + 57} 31 {s + 57} 50 V88"); x = s + 63.5 + 15  # n
    c = x + 40.5; out.append(ring(c)); x = c + 40.5 + 7                                               # o
    s = x + 21; out.append(f"M{s} 0 V68 C{s} 81 {s + 7} 88 {s + 20} 88 M{s - 14.5} 20 H{s + 20}"); x = s + 26.5 + 8  # t
    c = x + 40.5; out.append(f"M{c - 34} 54 H{c + 34} A34 34 0 1 0 {c + 25} 77"); x = c + 40.5 + 12     # e
    s = x + 6.5; out.append(f"M{s + 47} 32 C{s + 42} 24 {s + 34} 20 {s + 25} 20 C{s + 11} 20 {s + 2} 27 {s + 2} 37 C{s + 2} 48 {s + 13} 51 {s + 25} 54 "
                            f"C{s + 38} 57 {s + 49} 60 {s + 49} 71 C{s + 49} 81 {s + 39} 88 {s + 25} 88 C{s + 13} 88 {s + 4} 83 {s} 74"); x = s + 55.5  # s
    return out, x


def path(d, colour, width=WEIGHT, extra=""):
    return f'<path d="{d}" fill="none" stroke="{colour}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"{extra}/>'


def ear(ink, accent=None, bar=JOINED):
    return path(LOOP, ink) + path(bar, accent or ink)
