"""ParquetDB: um catálogo em parquet lido via DuckDB com a mesma interface
de query do MyDB (filtros de url, busca por área box, ordenação, paginação
e count).
"""

import pytest

from dblinea.parquetdb import ParquetDB
from dblinea.parquetdb import ParquetPathError
from dblinea.parquetdb import list_parquet_files
from dblinea.parquetdb import resolve_parquet_path

# Colunas: id, ra, dec, z, survey.
ROWS = [
    (1, 10.0, -5.0, 0.10, "DESI"),
    (2, 10.1, -5.1, 0.50, "SDSS"),
    (3, 10.2, -4.9, 0.90, "DESI"),
    (4, 359.95, 0.0, 0.30, "2MRS"),  # perto de RA = 0/360
    (5, 0.05, 0.0, 0.40, "DESI"),
    (6, 200.0, 45.0, None, "SDSS"),  # longe de tudo, z nulo
]


@pytest.fixture
def parquet_dir(tmp_path, settings):
    duckdb = pytest.importorskip("duckdb")
    settings.PARQUET_CATALOGS_DIR = str(tmp_path)
    values = ", ".join(
        f"({i}, {ra}, {dec}, {'NULL' if z is None else z}, '{s}')"
        for i, ra, dec, z, s in ROWS
    )
    con = duckdb.connect()
    con.execute(
        'COPY (SELECT id::BIGINT AS "CRD_ID", ra::DOUBLE AS ra, '  # noqa: S608
        "dec::DOUBLE AS dec, z::DOUBLE AS z, survey FROM (VALUES "
        f"{values}) t(id, ra, dec, z, survey)) "
        f"TO '{tmp_path / 'ref_z.parquet'}' (FORMAT parquet)",
    )
    con.close()
    return tmp_path


@pytest.fixture
def db(parquet_dir):
    return ParquetDB(file_path="ref_z.parquet", tablename="ref_z")


def _ids(rows):
    return sorted(r["CRD_ID"] for r in rows)


def _box(ra, dec, radius):
    return {
        "method": "box",
        "ra": ra,
        "dec": dec,
        "radius": radius,
        "ra_col": "ra",
        "dec_col": "dec",
    }


def test_describe_table_maps_types(db):
    cols = {c["name"]: c for c in db.describe_table()}
    assert list(cols) == ["CRD_ID", "ra", "dec", "z", "survey"]
    # Mesmo repr das tabelas do Postgres: a view detecta bigint por ele.
    assert repr(cols["CRD_ID"]["type"]) == "BIGINT()"
    assert cols["ra"]["python_type"] is float
    assert cols["survey"]["python_type"] is str


def test_count_and_status(db, parquet_dir):
    assert db.get_count() == len(ROWS)
    status = db.get_table_status()
    assert status["row_estimate"] == len(ROWS)
    assert status["total_bytes"] == (parquet_dir / "ref_z.parquet").stat().st_size


def test_query_without_filters_paginates(db):
    rows, count = db.query("ref_z", limit=2, offset=2, ordering="CRD_ID")
    assert count == len(ROWS)
    assert [r["CRD_ID"] for r in rows] == [3, 4]


def test_query_ordering_desc(db):
    rows, _ = db.query("ref_z", limit=1, ordering="-CRD_ID")
    assert rows[0]["CRD_ID"] == 6  # noqa: PLR2004


def test_query_rejects_unknown_ordering(db):
    with pytest.raises(ValueError, match="ordering"):
        db.query("ref_z", ordering="(SELECT 1)")


@pytest.mark.parametrize(
    ("url_filters", "expected"),
    [
        ({"survey": "DESI"}, [1, 3, 5]),
        ({"z__gte": "0.3", "z__lte": "0.5"}, [2, 4, 5]),
        ({"survey__in": "SDSS,2MRS"}, [2, 4, 6]),
        ({"survey__contains": "ES"}, [1, 3, 5]),
        ({"z__isnull": "true"}, [6]),
        ({"CRD_ID__ne": "1", "survey": "DESI"}, [3, 5]),
    ],
)
def test_query_url_filters(db, url_filters, expected):
    rows, count = db.query("ref_z", url_filters=url_filters, limit=100)
    assert _ids(rows) == expected
    assert count == len(expected)


def test_query_box_area(db):
    rows, count = db.query("ref_z", area=_box(10.1, -5.0, 0.3), limit=100)
    assert _ids(rows) == [1, 2, 3]
    assert count == 3  # noqa: PLR2004


def test_query_box_area_crossing_ra_zero(db):
    rows, _ = db.query("ref_z", area=_box(0.0, 0.0, 0.2), limit=100)
    assert _ids(rows) == [4, 5]


def test_query_box_area_with_z_range(db):
    rows, count = db.query(
        "ref_z",
        area=_box(10.1, -5.0, 0.3),
        url_filters={"z__gte": "0.2", "z__lte": "1.0"},
        limit=100,
    )
    assert _ids(rows) == [2, 3]
    assert count == 2  # noqa: PLR2004


def test_query_box_area_orders_by_distance_to_center(db):
    # Sem ordering explícito, as mais próximas do centro vêm primeiro.
    rows, count = db.query("ref_z", area=_box(10.1, -5.0, 0.3), limit=100)
    assert [r["CRD_ID"] for r in rows] == [1, 2, 3]

    # Truncado pelo limit, sobra a mais próxima, e o count segue o total.
    rows, count = db.query("ref_z", area=_box(10.2, -4.9, 0.3), limit=1)
    assert [r["CRD_ID"] for r in rows] == [3]
    assert count == 3  # noqa: PLR2004


def test_query_box_area_is_a_circle(db):
    # id 2 (10.1, -5.1) está no quadrado de 0.12° ao redor de (10.0, -5.0),
    # mas a 0.141° do centro: fora do círculo.
    rows, count = db.query("ref_z", area=_box(10.0, -5.0, 0.12), limit=100)
    assert _ids(rows) == [1]
    assert count == 1

    rows, count = db.query("ref_z", area=_box(10.0, -5.0, 0.15), limit=100)
    assert _ids(rows) == [1, 2]
    assert count == 2  # noqa: PLR2004


def test_query_box_area_explicit_ordering_wins(db):
    rows, _ = db.query(
        "ref_z",
        area=_box(10.1, -5.0, 0.3),
        ordering="-CRD_ID",
        limit=100,
    )
    assert [r["CRD_ID"] for r in rows] == [3, 2, 1]


def test_query_q3c_is_rejected(db):
    area = {**_box(10.1, -5.0, 0.3), "method": "q3c"}
    with pytest.raises(ValueError, match="q3c"):
        db.query("ref_z", area=area)


def test_distinct_values(db):
    assert db.distinct_values("ref_z", "survey") == ["2MRS", "DESI", "SDSS"]
    assert db.distinct_values("ref_z", "survey", limit=1) == ["2MRS"]
    # Nulos ficam de fora.
    assert len(db.distinct_values("ref_z", "z")) == len(ROWS) - 1
    with pytest.raises(ValueError, match="not found"):
        db.distinct_values("ref_z", "nope")


def test_read_only(db):
    with pytest.raises(NotImplementedError):
        db.update_row("ref_z", "CRD_ID", 1, {"z": 1})


def test_resolve_rejects_paths_outside_root(tmp_path, settings):
    root = tmp_path / "catalogs"
    root.mkdir()
    (tmp_path / "secret.parquet").write_bytes(b"PAR1")
    settings.PARQUET_CATALOGS_DIR = str(root)

    with pytest.raises(ParquetPathError, match="outside"):
        resolve_parquet_path("../secret.parquet")
    with pytest.raises(ParquetPathError, match="outside"):
        resolve_parquet_path(str(tmp_path / "secret.parquet"))

    (root / "link.parquet").symlink_to(tmp_path / "secret.parquet")
    with pytest.raises(ParquetPathError, match="outside"):
        resolve_parquet_path("link.parquet")


def test_resolve_requires_existing_parquet(tmp_path, settings):
    settings.PARQUET_CATALOGS_DIR = str(tmp_path)
    (tmp_path / "data.csv").write_text("a,b")
    with pytest.raises(ParquetPathError, match="not found"):
        resolve_parquet_path("data.csv")
    with pytest.raises(ParquetPathError, match="not found"):
        resolve_parquet_path("missing.parquet")
    with pytest.raises(ParquetPathError):
        resolve_parquet_path("")


def test_list_parquet_files(tmp_path, settings):
    settings.PARQUET_CATALOGS_DIR = str(tmp_path)
    (tmp_path / "b.parquet").write_bytes(b"PAR1PAR1")
    (tmp_path / "notes.txt").write_text("x")
    dataset = tmp_path / "a_dataset" / "Norder=0"
    dataset.mkdir(parents=True)
    (dataset / "part0.parquet").write_bytes(b"PAR1")
    (tmp_path / "empty_dir").mkdir()

    assert list_parquet_files() == [
        {"file": "a_dataset", "size": 4},
        {"file": "b.parquet", "size": 8},
    ]
