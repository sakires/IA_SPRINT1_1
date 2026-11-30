"""Conversion vers les types silver et normalisation (sans base de données)."""

from datetime import date
from decimal import Decimal

import numpy as np
import pytest

from indusense.silver_generator import normalizeText, toSilver


@pytest.mark.parametrize("silver_type, raw, expected", [
    ("VARCHAR(16)", "MACH-01", "MACH-01"),
    ("NUMERIC(6,3)", "46.348", Decimal("46.348")),
    ("NUMERIC(6,3)", "46.3", Decimal("46.3")),
    ("NUMERIC(6,2)", "8.0", Decimal("8.0")),
    ("SMALLINT", "4", 4),
    ("INTEGER", "-12", -12),
    ("TEXT", "  garde les espaces ", "  garde les espaces "),
])
def test_values_that_fit_are_kept_exactly(silver_type, raw, expected):
    assert toSilver(silver_type, raw, None) == (expected, None)


@pytest.mark.parametrize("silver_type, raw", [
    ("VARCHAR(4)", "MACH-01"),          # trop long : jamais tronqué
    ("NUMERIC(6,3)", "46.3481"),        # trop de décimales : jamais arrondi
    ("NUMERIC(6,3)", "1234.5"),         # partie entière trop grande
    ("SMALLINT", "40000"),
    ("INTEGER", "4.0"),
    ("NUMERIC(6,3)", "n/a"),
])
def test_values_that_do_not_fit_give_a_reason(silver_type, raw):
    value, reason = toSilver(silver_type, raw, None)
    assert value is None and reason


@pytest.mark.parametrize("raw", [None, "", "   ", np.nan])
def test_absence_is_not_an_error(raw):
    assert toSilver("NUMERIC(6,3)", raw, None) == (None, None)


def test_typed_bronze_value_is_used_for_dates():
    assert toSilver("DATE", "2025-06-01", date(2025, 6, 1)) == (date(2025, 6, 1), None)


def test_normalization_lowers_and_collapses_spaces():
    assert normalizeText("  Bruit   MÉCANIQUE\tanormal ") == "bruit mécanique anormal"
    assert normalizeText(None) is None
