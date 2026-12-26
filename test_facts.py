import pytest

import facts
import summarize as s
import transcribe as t

SHOP = ("Rahul Verma says every new person should greet a customer within ten seconds. He asks them to practise with a partner "
        "each morning. Managers must praise people in public and correct them in private. After six months, sales rose from "
        "forty to fifty five a day. Shops that waited closed 31 percent of visitors, and shops that offered a discount first "
        "closed 24 percent. They dropped one meeting. Productivity went up by 35 percent.")


def test_numbers_read_the_same_in_words_and_digits():
    assert facts.read("forty to fifty-five")[0] == facts.read("40 to fifty five")[0] == facts.read("40 to 55")[0] == {40, 55}
    assert facts.read("1,200 at 10:30")[0] == {1200, "10:30"} and not facts.read("one of them")[0]


@pytest.mark.parametrize("point", ["Praise people in public.", "Rahul Verma asks new people to practise each morning."])
def test_points_without_figures_are_left_alone(point):
    assert facts.checked([point], SHOP) == [point]


@pytest.mark.parametrize("point, quote", [
    ("Sales increased from forty-five to fifty-five dollars a day.", "“After six months, sales rose from forty to fifty five a day.”"),
    ("Shops that offered a discount first closed 31 percent.", "“Shops that waited closed 31 percent of visitors, and shops that "
     "offered a discount first closed 24 percent.”"),
    ("Dropping a meeting raised productivity by 35%.", "“They dropped one meeting. Productivity went up by 35 percent.”"),
    ("Greeting a customer doubled sales for every new person.", "“Rahul Verma says every new person should greet a customer within ten seconds.”"),
    ("Every new person should greet a customer, says Priya.", "“Rahul Verma says every new person should greet a customer within ten seconds.”")])
def test_figures_and_unknown_names_become_the_speakers_own_words(point, quote):
    assert facts.checked([point], SHOP) == [quote]


def test_what_nobody_said_is_dropped_and_nothing_is_quoted_twice():
    assert facts.checked(["Bananas grew by 900 tonnes."], SHOP) == []
    assert len(facts.checked(["Sales rose from 40 a day.", "Sales rose to 55 a day after six months."], SHOP)) == 1


def test_captions_without_full_stops_give_a_short_quote():
    words = "we tracked shops " + "and people kept talking about other things " * 12 + "then the average bill was 3200 rupees in total"
    kept = facts.checked(["The average bill was 2,300 rupees."], words)
    assert len(kept) == 1 and "average bill was 3200 rupees" in kept[0] and len(kept[0].split()) < 50


def test_an_overlapping_quote_is_kept_when_it_has_a_new_figure():
    words = "shops that waited closed 31 percent of visitors and the others closed 24 percent and the average bill was 3200 rupees against 2700"
    kept = facts.checked(["Shops that waited closed 31% of visitors.", "The average bill was 2700 rupees."], "so " * 20 + words)
    assert "31 percent" in kept[0] and "3200 rupees against 2700" in " ".join(kept)


def test_every_figure_in_the_summary_was_said(tmp_path, monkeypatch):
    class Model:
        def __init__(self, *_):
            self.answers = ["- Sales rose from 45 to 55 dollars a day.\n- Praise people in public.",
                            "This recording covers sales. Sales rose by 900 percent."]

        def ask(self, *_): return self.answers.pop(0)
    monkeypatch.setattr(s, "Local", Model)
    (tmp_path / "transcript.txt").write_text("[00:00] " + SHOP, "utf-8")
    assert s.summarize(tmp_path) == ("SUMMARY\nThis recording covers sales.\n\nKEY POINTS\n\n"
                                     "•  “After six months, sales rose from forty to fifty five a day.”\n•  Praise people in public.")


def test_low_memory_is_explained():
    assert "Close some programs" in str(t.cannot_load("summary", 2, MemoryError("bad allocation")))
    assert "needs internet" in str(t.cannot_load("summary", 2, OSError("offline")))
