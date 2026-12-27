"""Other names for the countries in Google's stipend table."""

from __future__ import annotations

import re
import unicodedata

# Every name in a row means the same country. Which of them Google writes may change from year to year.
_SAME = (
    ("Turkey", "Türkiye"),
    ("United Kingdom", "UK", "Great Britain", "Britain", "England", "Scotland", "Wales", "Northern Ireland"),
    ("United States", "US", "USA", "United States of America", "America"),
    ("United Arab Emirates", "UAE", "Emirates"),
    ("Netherlands", "The Netherlands", "Holland"),
    ("Czech Republic", "Czechia"),
    ("Slovak Republic", "Slovakia"),
    ("South Korea", "Korea", "Republic of Korea", "Korea, Rep."),
    ("Russian Federation", "Russia"),
    ("Vietnam", "Viet Nam"),
    ("Cote d'Ivoire", "Ivory Coast"),
    ("Cabo Verde", "Cape Verde"),
    ("Eswatini", "Swaziland"),
    ("Myanmar", "Burma"),
    ("North Macedonia", "Macedonia"),
    ("Bosnia-Herzegovina", "Bosnia and Herzegovina", "Bosnia"),
    ("Brunei Darussalam", "Brunei"),
    ("Kyrgyz Republic", "Kyrgyzstan"),
    ("Lao PDR", "Laos"),
    ("Yemen, Rep.", "Yemen"),
    ("Congo, Dem. Rep.", "Democratic Republic of the Congo", "DRC", "DR Congo"),
    ("Congo, Rep.", "Republic of the Congo", "Congo"),
    ("Macao SAR, China", "Macao", "Macau"),
    ("Hong Kong", "Hong Kong SAR, China"),
    ("West Bank and Gaza", "Palestine", "State of Palestine"),
    ("Timor-Leste", "East Timor"),
    ("Micronesia, Fed. Sts.", "Micronesia"),
    ("St. Lucia", "Saint Lucia"),
    ("St. Kitts and Nevis", "Saint Kitts and Nevis"),
    ("St. Vincent and the Grenadines", "Saint Vincent and the Grenadines"),
)


def plain(name: str) -> str:
    """Small letters without accents, signs and a leading or trailing "the"."""
    letters = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().casefold()
    words = re.findall(r"[a-z0-9]+", letters.replace("'", ""))
    return " ".join(w for w in words if w != "the")


_GROUPS = [frozenset(map(plain, names)) for names in _SAME]


def names_of(country: str) -> frozenset[str]:
    """All plain names of a country, its own included."""
    own = plain(country)
    return next((group for group in _GROUPS if own in group), frozenset([own]))
