"""Leitura de catálogos em arquivo Parquet com a mesma interface do MyDB.

O arquivo vira uma view do DuckDB (`CREATE VIEW ... AS SELECT * FROM
read_parquet(...)`) e as queries continuam sendo montadas pelo MyDB
(filtros de url, busca por área box, ordenação, paginação e count). Assim um
catálogo em parquet se comporta igual a uma tabela do banco.

Nada é carregado em memória: o DuckDB lê do disco a cada query, só as
colunas usadas, e descarta os row groups pelas estatísticas min/max.
"""

from pathlib import Path

from django.conf import settings
from sqlalchemy import Column
from sqlalchemy import MetaData
from sqlalchemy import Table
from sqlalchemy import create_engine
from sqlalchemy import event
from sqlalchemy import text
from sqlalchemy import types as sa_types
from sqlalchemy.pool import NullPool

from dblinea.mydb import MyDB

PARQUET_SUFFIX = ".parquet"

# Tipos do DuckDB -> tipos SQLAlchemy. Usa as classes em maiúsculas para
# que repr() fique igual ao das tabelas do Postgres ("BIGINT()", ...),
# que é o que Column.datatype guarda e o que a view usa para detectar bigint.
_DUCKDB_TYPES = {
    "BIGINT": sa_types.BIGINT,
    "HUGEINT": sa_types.BIGINT,
    "UBIGINT": sa_types.BIGINT,
    "INTEGER": sa_types.INTEGER,
    "UINTEGER": sa_types.BIGINT,
    "SMALLINT": sa_types.SMALLINT,
    "USMALLINT": sa_types.INTEGER,
    "TINYINT": sa_types.SMALLINT,
    "UTINYINT": sa_types.SMALLINT,
    "DOUBLE": sa_types.DOUBLE_PRECISION,
    "FLOAT": sa_types.REAL,
    "REAL": sa_types.REAL,
    "BOOLEAN": sa_types.BOOLEAN,
    "VARCHAR": sa_types.VARCHAR,
    "DATE": sa_types.DATE,
    "TIMESTAMP": sa_types.TIMESTAMP,
    "TIMESTAMP WITH TIME ZONE": sa_types.TIMESTAMP,
}


class ParquetPathError(ValueError):
    """Arquivo fora do diretório permitido, inexistente ou não parquet."""


def parquet_root():
    return Path(settings.PARQUET_CATALOGS_DIR).resolve()


def resolve_parquet_path(file_path):
    """Resolve `file_path` (relativo a PARQUET_CATALOGS_DIR) e garante que o
    resultado fica dentro do diretório (bloqueia `..` e symlinks que apontam
    para fora). Aceita um arquivo .parquet ou um diretório com parquets
    (dataset particionado).
    """
    if not file_path:
        msg = "A parquet file must be provided."
        raise ParquetPathError(msg)

    root = parquet_root()
    path = (root / file_path).resolve()
    if path != root and root not in path.parents:
        msg = f"Parquet file {file_path!r} is outside of the catalogs directory."
        raise ParquetPathError(msg)
    if path.is_file() and path.suffix == PARQUET_SUFFIX:
        return path
    if path.is_dir() and any(path.rglob(f"*{PARQUET_SUFFIX}")):
        return path
    msg = f"Parquet file {file_path!r} not found."
    raise ParquetPathError(msg)


def list_parquet_files():
    """Arquivos .parquet (e diretórios de dataset) em PARQUET_CATALOGS_DIR,
    como paths relativos: [{"file", "size"}]. Um diretório com parquets
    conta como um catálogo só, e seus arquivos não são listados um a um.
    """
    root = parquet_root()
    if not root.is_dir():
        return []

    results = []
    for entry in sorted(root.iterdir()):
        if entry.is_file() and entry.suffix == PARQUET_SUFFIX:
            results.append({"file": entry.name, "size": entry.stat().st_size})
        elif entry.is_dir():
            files = list(entry.rglob(f"*{PARQUET_SUFFIX}"))
            if files:
                size = sum(f.stat().st_size for f in files)
                results.append({"file": entry.name, "size": size})
    return results


def _sql_string(value):
    return "'" + str(value).replace("'", "''") + "'"


class _DuckDBParquetDatabase:
    """Faz o papel do DBPostgresql para o DBBase: entrega engine e dialeto."""

    def __init__(self, path, viewname):
        self.path = path
        self.viewname = viewname
        self._engine = None

    def read_parquet_sql(self):
        if self.path.is_dir():
            pattern = _sql_string(f"{self.path}/**/*{PARQUET_SUFFIX}")
            return (
                f"read_parquet({pattern}, hive_partitioning = true, "
                "union_by_name = true)"
            )
        return f"read_parquet({_sql_string(self.path)})"

    def get_engine(self):
        if self._engine is None:
            # NullPool: cada connect() é um banco DuckDB em memória novo e
            # isolado; a view é criada em todo connect.
            engine = create_engine("duckdb:///:memory:", poolclass=NullPool)
            # viewname é validado (_assert_safe_identifier) e o path vai
            # escapado como literal (_sql_string).
            view_sql = (
                f'CREATE OR REPLACE VIEW "{self.viewname}" AS '  # noqa: S608
                f"SELECT * FROM {self.read_parquet_sql()}"
            )
            threads = int(settings.DUCKDB_THREADS)
            memory_limit = _sql_string(settings.DUCKDB_MEMORY_LIMIT)

            @event.listens_for(engine, "connect")
            def _on_connect(dbapi_con, _record):
                cursor = dbapi_con.cursor()
                cursor.execute(f"SET threads = {threads}")
                cursor.execute(f"SET memory_limit = {memory_limit}")
                cursor.execute(view_sql)
                cursor.close()

            self._engine = engine
        return self._engine

    def get_dialect(self):
        return self.get_engine().dialect


class ParquetDB(MyDB):
    """Reader de um catálogo em parquet. Somente leitura."""

    def __init__(self, file_path, tablename):
        # Não chama MyDB/DBBase.__init__: não há Postgres envolvido.
        self._debug = True
        self._engine = None
        from dblinea.operator_mapper import OperatorMapper

        self.operator_mapper = OperatorMapper()
        self._assert_safe_identifier(tablename)
        self.tablename = tablename
        self.path = resolve_parquet_path(file_path)
        self._database = _DuckDBParquetDatabase(self.path, tablename)
        # Sem schema: a view vive no schema default do DuckDB.
        self.schema = None
        self._sa_table = None

    # region Metadados
    def get_user_tables(self):
        return [self.tablename]

    def get_tables(self, schema=None):
        return [self.tablename]

    def table_exists(self, tablename, schema=None):
        return tablename == self.tablename

    def describe_table(self, tablename=None, schema=None):
        stm = text(f'DESCRIBE SELECT * FROM "{self.tablename}"')  # noqa: S608
        with self.get_engine().connect() as con:
            rows = con.execute(stm).fetchall()

        cols = []
        for order, row in enumerate(rows):
            name, duck_type = row[0], str(row[1]).upper()
            sa_type = self._sa_type(duck_type)
            try:
                python_type = sa_type.python_type
            except NotImplementedError:
                python_type = str
            cols.append(
                {
                    "name": name,
                    "type": sa_type,
                    "python_type": python_type,
                    "order": order,
                },
            )
        return cols

    def get_table_columns(self, tablename=None):
        return [c["name"] for c in self.describe_table()]

    @staticmethod
    def _sa_type(duck_type):
        if duck_type.startswith("DECIMAL"):
            return sa_types.NUMERIC()
        if duck_type.startswith("TIMESTAMP"):
            return sa_types.TIMESTAMP()
        type_cls = _DUCKDB_TYPES.get(duck_type)
        # Tipos aninhados (LIST, STRUCT, MAP...) são tratados como texto.
        return type_cls() if type_cls else sa_types.VARCHAR()

    def sa_table(self, tablename=None, schema=None):
        if self._sa_table is None:
            columns = [Column(c["name"], c["type"]) for c in self.describe_table()]
            self._sa_table = Table(self.tablename, MetaData(), *columns)
        return self._sa_table

    def get_count(self, tablename=None):
        # Sem filtro, o DuckDB responde o count(*) pelo metadata do parquet.
        stm = text(f'SELECT count(*) FROM "{self.tablename}"')  # noqa: S608
        with self.get_engine().connect() as con:
            return con.execute(stm).scalar()

    def get_table_status(self, tablename=None):
        if self.path.is_dir():
            size = sum(f.stat().st_size for f in self.path.rglob(f"*{PARQUET_SUFFIX}"))
        else:
            size = self.path.stat().st_size
        return {"row_estimate": self.get_count(), "total_bytes": size}

    # endregion

    # region Query
    def create_stm(  # noqa: PLR0913
        self,
        tbl,
        columns=None,
        filters=None,
        ordering=None,
        limit=None,
        offset=None,
    ):
        # A ordenação vai para text() no MyDB. Aqui só aceita colunas da
        # tabela: no DuckDB, SQL injetado poderia ler arquivos do servidor.
        if ordering:
            column, _direction = self.parse_ordering(ordering)
            if column not in tbl.c:
                msg = f"Invalid ordering column: {column!r}."
                raise ValueError(msg)
            ordering = ordering.replace(column, f'"{column}"', 1)
        return super().create_stm(
            tbl,
            columns=columns,
            filters=filters,
            ordering=ordering,
            limit=limit,
            offset=offset,
        )

    def q3c_clause(self, ra_col, dec_col, ra, dec, radius):
        msg = "Cone search (q3c) is not available for parquet catalogs. Use box."
        raise ValueError(msg)

    # endregion

    # region Escrita: catálogos em parquet são somente leitura.
    def _read_only(self, *args, **kwargs):
        msg = "Parquet catalogs are read-only."
        raise NotImplementedError(msg)

    add_columns = _read_only
    update_row = _read_only
    drop_table = _read_only
    drop_user_table = _read_only
    analyze_table = _read_only
    analyze_tables_without_stats = _read_only
    # endregion
