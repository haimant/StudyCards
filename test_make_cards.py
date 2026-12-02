"""Run: python test_make_cards.py"""
import make_cards as m

reply = r"""Q: What is $\theta$ in the FRW metric?
A: The polar angle. The metric is
$$ds^2 = dt^2 - a^2\left[\frac{dr^2}{1-kr^2}+r^2 d\Omega^2\right]$$
with $\nu$ a frequency.
TAGS: frw-metric, coordinates
---
Q: Second?
A: Yes, $\beta = v/c$.
TAGS:
---
some chatter that is not a card"""

cards = m.parse_cards(reply)
assert len(cards) == 2, cards
assert cards[0]["tags"] == ["frw-metric", "coordinates"] and cards[1]["tags"] == []
back = m.clean_latex(cards[0]["back"])
assert r"\[ds^2 = dt^2 - a^2\left[\frac{dr^2}" in back, back
assert r"\(\nu\)" in back and "<br>" in back, back
assert m.clean_latex(r"costs \$5") == r"costs \$5"
assert m.clean_latex(r"$a$ and $b$") == r"\(a\) and \(b\)"
assert m.slug("Theoretical Cosmology") == "theoretical-cosmology"
deck = m.build_deck("Test", [dict(c, source="x") for c in cards + cards])
assert len(deck.notes) == 2  # duplicates dropped
print("all tests passed")
