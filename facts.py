"""Keeps invented facts out of the notes.

A small model sometimes changes a number, adds "dollars", or gives a figure to the wrong side of a comparison, and that
cannot be caught reliably afterwards. So it never gets to write one: a key point with a number in it is replaced by the
speaker's own words, and so is a point with a name nobody said. Other points stay as the model wrote them.
"""

import re

SMALL = {word: value for value, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen "
    "nineteen".split())}
TENS = {word: value * 10 for value, word in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
BIG = {"thousand": 1000, "lakh": 10**5, "lakhs": 10**5, "million": 10**6, "crore": 10**7, "crores": 10**7, "billion": 10**9}
# Amounts without a figure can be just as wrong.
AMOUNTS = set("percent percentage half third quarter twice double doubled triple tripled dozen".split()) | {"%"}
COMMON = set("a an and are as at be been but by can did do does for from had has have he her his i if in into is it its me more "
             "my not of on or our she should so than that the their them then there these they this to too up us was we were "
             "what when which who will with would you your after before about over under during per each every just only also "
             "very out all any some one".split())
TOKEN = re.compile(r"\d+(?:[.,:]\d+)*|[^\W\d_]+(?:['’][^\W\d_]+)*|%")
LONGEST, STEP = 40, 5  # words in a quote from captions, which have no full stops


def stem(word):
    """Rough on purpose: 'trains', 'trained' and 'training' should count as one word."""
    word = word.casefold().replace("’", "'").removesuffix("'s")
    for ending in ("ing", "ed", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word[:-len(ending)]
    return word


def read(text):
    """(numbers, words). 'fifty five', 'fifty-five' and '55' are the same number."""
    tokens = [match.group().casefold() for match in TOKEN.finditer(text)]
    numbers, words, at = set(), set(), 0
    while at < len(tokens):
        word = tokens[at]
        at += 1
        if word[0].isdigit():
            try:
                value = float(word.replace(",", ""))
            except ValueError:  # 10:30
                value = word
        elif word in TENS:
            value = TENS[word]
            if at < len(tokens) and 0 < SMALL.get(tokens[at], 0) < 10:
                value += SMALL[tokens[at]]
                at += 1
        elif word in SMALL and word != "one":  # "one of them" is hardly ever a figure
            value = SMALL[word]
        elif word in BIG or word == "hundred" or word in AMOUNTS:
            value = word
        else:
            if word not in COMMON and len(word) > 2:
                words.add(stem(word))
            continue
        numbers.add(value)
    return numbers, words


def sentences(text):
    """[(start, end)]. Long stretches without a full stop are cut into overlapping pieces."""
    found = []
    for match in re.finditer(r"\S.*?(?:[.!?](?=\s|$)|$)", text, re.S):
        places = [match.start() + word.start() for word in re.finditer(r"\S+", match.group())]
        if len(places) <= LONGEST + 5:
            found.append((match.start(), match.end()))
            continue
        for first in range(0, len(places) - LONGEST + STEP, STEP):
            last = first + LONGEST
            found.append((places[first], places[last] if last < len(places) else match.end()))
    return found


class Source:
    """One part of a transcript, ready to find what was really said."""

    def __init__(self, text):
        self.text, self.used = text, []
        single = sentences(text)
        # A figure often follows its subject: "They dropped one meeting. Productivity rose 35 percent."
        pairs = [(a[0], b[1]) for a, b in zip(single, single[1:]) if b[0] >= a[1]]
        self.places = [(start, end, *read(text[start:end])) for start, end in single + pairs
                       if len(text[start:end].split()) <= LONGEST + 5]
        self.said = {stem(match.group()) for match in TOKEN.finditer(text)}

    def trusted(self, point):
        names = re.findall(r"(?<=[\w,;] )[A-Z][^\W\d_]+", point)  # a capital inside a sentence
        return not read(point)[0] and all(stem(name) in self.said for name in names)

    def quote(self, point):
        """What was said about this, word for word. Empty if nothing fits or it was quoted already."""
        numbers, words = read(point)
        best, top, found = None, 0, set()
        for start, end, said_numbers, said_words in self.places:
            shared, same = len(words & said_words), len(numbers & said_numbers)
            score = shared + 1.5 * same - len(self.text[start:end].split()) / 20
            if (shared >= 2 or shared and same) and (best is None or score > top):
                best, top, found = (start, end), score, numbers & said_numbers
        if best is None:
            return ""
        start, end = best
        shown = set().union(*(read(self.text[a:b])[0] for a, b in self.used))
        if any(min(end, b) - max(start, a) > (end - start) / 2 for a, b in self.used) and found <= shown:
            return ""  # mostly quoted already, and no new figure in it
        self.used.append(best)
        said = " ".join(self.text[start:end].split())
        before = "" if not self.text[:start].strip() or self.text[:start].rstrip()[-1] in ".!?" else "… "
        return f"“{before}{said}{'' if said[-1] in '.!?' else ' …'}”"


def checked(points, text):
    """Points without figures as they are; the speaker's own words in place of the others."""
    source = Source(text)
    kept = [point if source.trusted(point) else source.quote(point) for point in points]
    return [point for place, point in enumerate(kept) if point and point not in kept[:place]]


def overview(text, source):
    """The overview without sentences that contain a figure, or a name nobody said."""
    source = Source(source)
    found = [text[start:end] for start, end in sentences(text)]
    return " ".join(sentence for sentence in found if source.trusted(sentence)) or "See the key points below."
