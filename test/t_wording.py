# Ampsteuerung · Copyright (C) 2026 Tobias McFadden · free software under the GNU AGPL v3.0 or later
"""Numbers in German texts."""

from checks import check, finish  # First: it makes the program importable

from ampcontrol.control.wording import decimal, signed_decibels

EXPECTED = (
    (20, 0, "20"),
    (500, 0, "500"),
    (1000, 0, "1000"),
    (1250, 0, "1250"),
    (20000, 0, "20000"),
    (0, 0, "0"),
    (10, 1, "10"),
    (-10.0, 1, "−10"),
    (-4.5, 1, "−4,5"),
    (-0.01, 1, "0"),
    (0.70, 2, "0,7"),
)


def main():
    for value, digits, text in EXPECTED:
        check(
            f"{value} with {digits} digits", decimal(value, digits) == text, decimal(value, digits)
        )
    check("raised level", signed_decibels(10) == "+10 dB", signed_decibels(10))
    finish()


if __name__ == "__main__":
    main()
