"""Catálogos de photo-z em arquivo parquet: registro (só admin, só photoz,
arquivo dentro de PARQUET_CATALOGS_DIR), listagem e endpoint data/ iguais
aos de uma tabela do banco.
"""

from http import HTTPStatus
from unittest import mock

import pytest
from rest_framework.test import APIClient

from target.metadata.catalog_admin import CATALOG_SYSTEM_USERNAME
from target.metadata.catalog_admin import parquet_table_name
from target.metadata.models import Column
from target.metadata.models import Schema
from target.metadata.models import Table
from target.users.tests.factories import UserFactory

URL = "/api/metadata/user_tables/"


@pytest.fixture
def catalogs_dir(tmp_path, settings):
    settings.PARQUET_CATALOGS_DIR = str(tmp_path)
    return tmp_path


@pytest.fixture
def admin(db):
    return UserFactory(username="admin", is_staff=True)


@pytest.fixture
def user(db):
    return UserFactory(username="alice")


def _client(user):
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.fixture
def parquet_schema(settings, db):
    return Schema.objects.create(
        owner=UserFactory(username=CATALOG_SYSTEM_USERNAME),
        name=settings.PARQUET_SCHEMA_NAME,
        is_public=True,
    )


@pytest.fixture
def parquet_table(catalogs_dir, parquet_schema):
    (catalogs_dir / "ref_z.parquet").write_bytes(b"PAR1")
    table = Table.objects.create(
        schema=parquet_schema,
        name="ref_z",
        title="Ref z",
        catalog_type=Table.CATALOG_TYPE_PHOTOZ,
        source_kind=Table.SOURCE_KIND_PARQUET,
        file_path="ref_z.parquet",
        is_completed=True,
        nrows=10,
    )
    for name, ucd, datatype in (
        ("id", "meta.id;meta.main", "VARCHAR()"),
        ("ra", "pos.eq.ra;meta.main", "DOUBLE_PRECISION()"),
        ("dec", "pos.eq.dec;meta.main", "DOUBLE_PRECISION()"),
        ("z", Table.PHOTOZ_UCD, "DOUBLE_PRECISION()"),
    ):
        Column.objects.create(table=table, name=name, ucd=ucd, datatype=datatype)
    return table


@pytest.mark.parametrize(
    ("file_path", "expected"),
    [
        ("REF_Z_CLEAN_07_jul_2026.parquet", "ref_z_clean_07_jul_2026"),
        ("2mrs v2.parquet", "_2mrs_v2"),
        ("hats_dataset", "hats_dataset"),
    ],
)
def test_parquet_table_name(file_path, expected):
    assert parquet_table_name(file_path) == expected


@pytest.mark.django_db
def test_registrable_parquet_files_lists_unregistered(
    admin,
    parquet_table,
    catalogs_dir,
):
    (catalogs_dir / "new.parquet").write_bytes(b"PAR1PAR1")

    response = _client(admin).get(f"{URL}registrable_parquet_files/")

    # ref_z.parquet já está registrado e não aparece.
    assert response.status_code == HTTPStatus.OK
    assert response.json() == [{"file": "new.parquet", "size": 8}]


@pytest.mark.django_db
def test_registrable_parquet_files_is_admin_only(user, catalogs_dir):
    response = _client(user).get(f"{URL}registrable_parquet_files/")
    assert response.status_code == HTTPStatus.FORBIDDEN


@pytest.mark.django_db
def test_register_parquet_requires_admin(user, catalogs_dir):
    (catalogs_dir / "ref_z.parquet").write_bytes(b"PAR1")
    response = _client(user).post(
        URL,
        {
            "source_kind": "parquet",
            "file_path": "ref_z.parquet",
            "catalog_type": "photoz",
            "title": "Ref z",
        },
        format="json",
    )
    assert response.status_code == HTTPStatus.FORBIDDEN
    assert not Table.objects.exists()


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"file_path": "ref_z.parquet", "catalog_type": "target"}, "photoz"),
        ({"file_path": "../etc/passwd.parquet", "catalog_type": "photoz"}, "outside"),
        ({"file_path": "missing.parquet", "catalog_type": "photoz"}, "not found"),
    ],
)
def test_register_parquet_validates_payload(admin, catalogs_dir, payload, message):
    (catalogs_dir / "ref_z.parquet").write_bytes(b"PAR1")
    response = _client(admin).post(
        URL,
        {"source_kind": "parquet", "title": "Ref z", **payload},
        format="json",
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert message in response.json()["error"]
    assert not Table.objects.exists()


@pytest.mark.django_db
def test_register_parquet_rejects_duplicate_file(admin, parquet_table):
    response = _client(admin).post(
        URL,
        {
            "source_kind": "parquet",
            "file_path": "ref_z.parquet",
            "catalog_type": "photoz",
            "title": "Again",
        },
        format="json",
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "already registered" in response.json()["error"]


@pytest.mark.django_db
def test_register_parquet_creates_public_catalog(admin, catalogs_dir, settings):
    duckdb = pytest.importorskip("duckdb")
    path = catalogs_dir / "REF_Z.parquet"
    duckdb.connect().execute(
        "COPY (SELECT 'a'::VARCHAR AS id, 10.0::DOUBLE AS ra, -5.0::DOUBLE AS dec, "
        f"0.4::DOUBLE AS z) TO '{path}' (FORMAT parquet)",
    )

    response = _client(admin).post(
        URL,
        {
            "source_kind": "parquet",
            "file_path": "REF_Z.parquet",
            "catalog_type": "photoz",
            "title": "Ref z",
        },
        format="json",
    )

    assert response.status_code == HTTPStatus.CREATED, response.json()
    table = Table.objects.get()
    assert table.is_parquet
    assert table.name == "ref_z"
    assert table.schema.name == settings.PARQUET_SCHEMA_NAME
    assert table.schema.is_public
    assert table.schema.owner.username == CATALOG_SYSTEM_USERNAME
    assert table.nrows == 1
    assert table.size == path.stat().st_size
    assert table.is_completed is False
    assert list(table.columns.order_by("order").values_list("name", flat=True)) == [
        "id",
        "ra",
        "dec",
        "z",
    ]
    assert hasattr(table, "settings")
    assert response.json()["source_kind"] == "parquet"


@pytest.mark.django_db
def test_list_includes_parquet_and_hides_missing_file(
    user,
    parquet_table,
    catalogs_dir,
):
    with mock.patch("target.metadata.api.views.MyDB") as mock_mydb:
        mock_mydb.return_value.get_user_tables.return_value = []
        response = _client(user).get(URL)
        assert [t["id"] for t in response.json()["results"]] == [parquet_table.id]

        (catalogs_dir / "ref_z.parquet").unlink()
        response = _client(user).get(URL)
        assert response.json()["results"] == []


@pytest.mark.django_db
def test_photoz_tables_include_parquet(user, parquet_table):
    response = _client(user).get(f"{URL}photoz_tables/")
    assert response.status_code == HTTPStatus.OK
    assert response.json()[0]["id"] == parquet_table.id
    assert response.json()[0]["z_column"] == "z"


@pytest.mark.django_db
def test_data_reads_from_parquet_reader(user, parquet_table):
    with mock.patch("target.metadata.api.views.get_reader_db") as get_reader:
        get_reader.return_value.query.return_value = (
            [{"id": "a", "ra": 10.0, "dec": -5.0, "z": 0.42}],
            1,
        )
        response = _client(user).get(
            f"{URL}{parquet_table.id}/data/",
            {
                "cone_ra": "10",
                "cone_dec": "-5",
                "cone_radius": "0.2",
                "z__gte": "0.1",
                "z__lte": "0.9",
            },
        )

    assert response.status_code == HTTPStatus.OK
    row = response.json()["results"][0]
    assert row["meta_z"] == 0.42  # noqa: PLR2004
    assert row["meta_id"] == "a"
    assert get_reader.call_args.args[0] == parquet_table
    kwargs = get_reader.return_value.query.call_args.kwargs
    assert kwargs["area"]["method"] == "box"
    assert kwargs["url_filters"] == {"z__gte": "0.1", "z__lte": "0.9"}


@pytest.mark.django_db
def test_data_rejects_q3c_on_parquet(user, parquet_table):
    response = _client(user).get(
        f"{URL}{parquet_table.id}/data/",
        {"cone_ra": "10", "cone_dec": "-5", "cone_radius": "0.2", "cone_method": "q3c"},
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "q3c" in response.json()["error"]


@pytest.mark.django_db
def test_data_returns_404_when_file_is_missing(user, parquet_table, catalogs_dir):
    (catalogs_dir / "ref_z.parquet").unlink()
    response = _client(user).get(f"{URL}{parquet_table.id}/data/")
    assert response.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.django_db
@pytest.mark.parametrize("action", ["filter_preview", "materialize"])
def test_parquet_cannot_be_materialized(user, parquet_table, action):
    response = _client(user).post(
        f"{URL}{parquet_table.id}/{action}/",
        {"filter_model": {}},
        format="json",
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST


@pytest.mark.django_db
def test_parquet_cannot_be_annotated(user, parquet_table):
    response = _client(user).patch(
        f"{URL}{parquet_table.id}/rows/a/annotation/",
        {"quality_flag": True},
        format="json",
    )
    assert response.status_code == HTTPStatus.FORBIDDEN


@pytest.mark.django_db
def test_photoz_tables_report_filter_columns(user, parquet_table):
    Column.objects.create(table=parquet_table, name="survey", datatype="VARCHAR()")
    Column.objects.create(table=parquet_table, name="Source", datatype="VARCHAR()")
    item = _client(user).get(f"{URL}photoz_tables/").json()[0]
    assert item["survey_column"] == "survey"
    assert item["source_column"] == "Source"


@pytest.mark.django_db
def test_photoz_tables_filter_columns_are_optional(user, parquet_table):
    item = _client(user).get(f"{URL}photoz_tables/").json()[0]
    assert item["survey_column"] is None
    assert item["source_column"] is None


@pytest.mark.django_db
def test_column_values_returns_distinct_values(user, parquet_table):
    Column.objects.create(table=parquet_table, name="survey", datatype="VARCHAR()")
    with mock.patch("target.metadata.api.views.get_reader_db") as get_reader:
        get_reader.return_value.distinct_values.return_value = ["2MRS", "DESI_DR1"]
        response = _client(user).get(
            f"{URL}{parquet_table.id}/column_values/",
            {"column": "survey"},
        )
    assert response.status_code == HTTPStatus.OK
    assert response.json() == {"column": "survey", "values": ["2MRS", "DESI_DR1"]}
    get_reader.return_value.distinct_values.assert_called_once_with(
        "ref_z",
        "survey",
        limit=1000,
    )


@pytest.mark.django_db
def test_column_values_rejects_unknown_column(user, parquet_table):
    response = _client(user).get(
        f"{URL}{parquet_table.id}/column_values/",
        {"column": "(select 1)"},
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
