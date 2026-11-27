"""Sondes de source : lecture complète, fidèle, confrontée à la déclaration."""

from pathlib import Path

import pytest

from conftest import REAL_DUMP, requires_real_data
from indusense.source import SourceInspectionError, SourceSpec
from indusense.source_probe import CsvSourceProbe, SqlDumpSourceProbe


def _sql(path: Path, table: str) -> SourceSpec:
    return SourceSpec(path=path, format="SQL", encoding="utf-8", table=table)


def _csv(path: Path, row_delimiter: str = "\n") -> SourceSpec:
    return SourceSpec(path=path, format="CSV", encoding="utf-8", field_delimiter=",", row_delimiter=row_delimiter)


@requires_real_data
def test_both_tables_of_the_dump_are_read_completely():
    probe = SqlDumpSourceProbe()
    assert probe.inspect(_sql(REAL_DUMP, "machine")).row_count == 15
    assert probe.inspect(_sql(REAL_DUMP, "maintenance")).row_count == 115
    assert len(list(probe.readRows(_sql(REAL_DUMP, "maintenance")))) == 115


@requires_real_data
def test_ddl_columns_without_insert_are_distinguished():
    schema = SqlDumpSourceProbe().inspect(_sql(REAL_DUMP, "machine"))
    assert set(schema.declared_columns) - set(schema.provided_columns) == {"is_active", "created_at", "updated_at"}


def test_insert_values_containing_separators_are_parsed(mini_dump):
    rows = list(SqlDumpSourceProbe().readRows(_sql(mini_dump, "t")))
    assert [r.row_number for r in rows] == [1, 2, 3]
    assert rows[0].values["label"] == "virgule, et (parenthese)"
    assert rows[1].values["label"] is None  # NULL SQL : absent, pas une chaîne
    assert rows[1].values["val"] == "-2"
    assert rows[2].values["label"] == "c'est"


def test_the_dump_is_never_executed(mini_dump):
    schema = SqlDumpSourceProbe().inspect(_sql(mini_dump, "t"))
    assert schema.provided_columns == ("id", "label", "at", "val")
    assert "created_at" in schema.declared_columns


def test_unknown_table_lists_the_tables_present(mini_dump):
    with pytest.raises(SourceInspectionError, match="tables présentes : empty_t, t"):
        SqlDumpSourceProbe().inspect(_sql(mini_dump, "ghost"))


def test_bom_is_removed_from_the_first_column(tmp_path):
    path = tmp_path / "bom.csv"
    path.write_bytes("﻿a,b\n1,2\n".encode("utf-8"))
    assert CsvSourceProbe().inspect(_csv(path)).provided_columns == ("a", "b")


def test_duplicate_header_is_rejected(tmp_path):
    path = tmp_path / "dup.csv"
    path.write_text("a,b,a\n1,2,3\n", encoding="utf-8")
    with pytest.raises(SourceInspectionError, match="en double"):
        CsvSourceProbe().inspect(_csv(path))


def test_declared_row_delimiter_is_checked(tmp_path):
    path = tmp_path / "crlf.csv"
    path.write_bytes(b"a,b\r\n1,2\r\n")
    with pytest.raises(SourceInspectionError, match="row_delimiter"):
        CsvSourceProbe().inspect(_csv(path, "\n"))
    assert CsvSourceProbe().inspect(_csv(path, "\r\n")).provided_columns == ("a", "b")


def test_quoted_newline_stays_in_the_value(tmp_path):
    path = tmp_path / "quoted.csv"
    path.write_bytes(b'a,b\n1,"ligne 1\nligne 2"\n2,x\n')
    rows = list(CsvSourceProbe().readRows(_csv(path)))
    assert len(rows) == 2
    assert rows[0].values["b"] == "ligne 1\nligne 2"
