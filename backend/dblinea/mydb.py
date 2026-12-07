import math

from django.conf import settings
from sqlalchemy import bindparam
from sqlalchemy import desc
from sqlalchemy import func
from sqlalchemy.sql import and_
from sqlalchemy.sql import or_
from sqlalchemy.sql import select
from sqlalchemy.sql import text
from sqlalchemy.sql.expression import literal_column

from dblinea import DBBase

AREA_METHOD_Q3C = "q3c"
AREA_METHOD_BOX = "box"
AREA_METHODS = (AREA_METHOD_Q3C, AREA_METHOD_BOX)


class MyDB(DBBase):
    def __init__(self, username=None, schema=None):
        db_settings = settings.DATABASES["mydb"]
        super().__init__(
            dbhost=db_settings["HOST"],
            dbname=db_settings["NAME"],
            dbuser=db_settings["USER"],
            dbpass=db_settings["PASSWORD"],
            dbport=db_settings["PORT"],
            dbengine="postgresql_psycopg3",
            debug=True,
        )

        self.schema = (
            schema if schema is not None else self.get_user_schema_name(username)
        )

    def get_user_schema_name(self, username):
        return f"{settings.USER_SCHEMA_PREFIX}{username}"

    def get_user_tables(self):
        return self.get_tables(schema=self.schema)

    def get_table_columns(self, tablename):
        return super().get_table_columns(schema=self.schema, tablename=tablename)

    def describe_table(self, tablename):
        return super().describe_table(schema=self.schema, tablename=tablename)

    def parse_ordering(self, ordering):
        if ordering[0] == "-":
            return ordering[1:], "desc"
        return ordering, "asc"

    def create_total_count_stm(self, tbl, filters=None):
        """
        Cria o Statement para o count total de linhas da tabela.
        :param tbl: tabela
        :param filters: filtros
        :return: statement
        """
        values = None
        stm = select(func.count()).select_from(tbl)

        if filters:
            clauses, values = self.do_filter(tbl, filters)
            stm = stm.where(and_(*clauses))

        return stm, values

    def create_stm(  # noqa: PLR0913
        self,
        tbl,
        columns=None,
        filters=None,
        ordering=None,
        limit=None,
        offset=None,
    ):
        """
        Cria a SqlAlchemy Statement, este metdo pode ser sobrescrito para
        criar querys diferentes. mais sempre deve retornar um statement.
        :return: statement
        """
        values = None

        query_columns = tbl.c
        if columns and len(columns) > 0:
            query_columns = [tbl.c[col] for col in columns]

        stm = select(query_columns).select_from(tbl)

        if len(filters) > 0:
            clauses, values = self.do_filter(tbl, filters)
            stm = stm.where(and_(*clauses))

        # Ordenacao
        if ordering:
            column, direction = self.parse_ordering(ordering)
            if direction == "asc":
                stm = stm.order_by(text(column))
            else:
                stm = stm.order_by(desc(text(column)))

        # Paginacao
        if limit:
            stm = stm.limit(literal_column(str(limit)))

            if offset:
                stm = stm.offset(literal_column(str(offset)))

        return stm, values

    def query(  # noqa: PLR0913
        self,
        tablename,
        columns=None,
        filters=None,
        ordering=None,
        limit=None,
        offset=None,
        url_filters=None,
        area=None,
    ):
        tbl = self.sa_table(schema=self.schema, tablename=tablename)

        if filters is None:
            filters = []

        if url_filters is not None:
            url_filters = self.parse_url_filters(tbl, url_filters)
            filters.extend(url_filters)

        # Cria o Statement para a query
        stm, values = self.create_stm(
            tbl=tbl,
            columns=columns,
            filters=filters,
            ordering=ordering,
            limit=limit,
            offset=offset,
        )

        # Cria o Statement para o count total de linhas da tabela.
        stm_count, _ = self.create_total_count_stm(tbl, filters)

        # Busca por área (cone q3c ou quadrado em ra/dec).
        if area is not None:
            clause = self.area_clause(tbl, area)
            stm = stm.where(clause)
            stm_count = stm_count.where(clause)
            # Sem ordenação explícita, as linhas mais próximas do centro vêm
            # primeiro: quando o resultado é truncado pelo limit, sobra um
            # disco ao redor do alvo, não um pedaço qualquer da área.
            if not ordering:
                stm = stm.order_by(self.area_distance_order(tbl, area))

        # executa o statement
        rows = []
        count = 0
        with self.get_engine().connect() as con:
            # Run  total count statement
            self._debug_query(stm_count, with_parameters=False, values=values)
            count = con.execute(stm_count, values).scalar()

            # Run main query statement
            self._debug_query(stm, with_parameters=False, values=values)
            queryset = con.execute(stm, values)
            rows.extend(self.to_dict(row) for row in queryset)

        return rows, count

    def distinct_values(self, tablename, column, limit=1000):
        """Valores distintos e não nulos de uma coluna, em ordem crescente
        (ex.: opções de um filtro por survey). No máximo `limit` valores.
        """
        tbl = self.sa_table(schema=self.schema, tablename=tablename)
        if column not in tbl.c:
            msg = f"Column {column!r} not found in table {tbl.name!r}."
            raise ValueError(msg)
        col = tbl.c[column]
        stm = (
            select(col)
            .where(col.isnot(None))
            .distinct()
            .order_by(col)
            .limit(literal_column(str(int(limit))))
        )
        with self.get_engine().connect() as con:
            self._debug_query(stm)
            return [row[0] for row in con.execute(stm)]

    def area_clause(self, tbl, area):
        """Cláusula WHERE da busca por área ao redor de (ra, dec).

        area: {"method": "q3c" | "box", "ra", "dec", "radius", "ra_col",
        "dec_col"}, com ra/dec/radius em graus.

        - q3c: q3c_radial_query (círculo exato, usa o índice espacial q3c;
          requer a extensão q3c no banco).
        - box: círculo exato sem extensão. Um quadrado em ra/dec que contém
          o círculo (BETWEEN/OR; considera o cruzamento de RA = 0/360 e o
          alargamento em RA por 1/cos(dec)) descarta quase tudo de forma
          barata (índices, estatísticas do parquet). Por cima dele, o filtro
          exato pela separação angular deixa só o círculo.
        """
        method = area.get("method", AREA_METHOD_Q3C)
        ra_col = area["ra_col"]
        dec_col = area["dec_col"]
        for col in (ra_col, dec_col):
            if col not in tbl.c:
                msg = f"Column {col!r} not found in table {tbl.name!r}."
                raise ValueError(msg)

        ra = float(area["ra"])
        dec = float(area["dec"])
        radius = float(area["radius"])

        if method == AREA_METHOD_Q3C:
            return self.q3c_clause(ra_col, dec_col, ra, dec, radius)
        if method == AREA_METHOD_BOX:
            box = self.box_clause(tbl.c[ra_col], tbl.c[dec_col], ra, dec, radius)
            # Raio >= 180° cobre o céu todo: o filtro do círculo é dispensável.
            if radius >= 180.0:  # noqa: PLR2004
                return box
            circle = self.cos_separation(tbl, area) >= math.cos(math.radians(radius))
            return and_(box, circle).self_group()

        msg = f"Invalid area method: {method!r}."
        raise ValueError(msg)

    @staticmethod
    def cos_separation(tbl, area):
        """Cosseno da separação angular entre cada linha e o centro (ra, dec)
        da área (lei dos cossenos esférica). Maior = mais perto; comparar
        cossenos dispensa o acos.
        """
        col_ra = tbl.c[area["ra_col"]]
        col_dec = tbl.c[area["dec_col"]]
        dec0 = math.radians(float(area["dec"]))
        ra0 = float(area["ra"])

        return func.sin(func.radians(col_dec)) * math.sin(dec0) + func.cos(
            func.radians(col_dec),
        ) * math.cos(dec0) * func.cos(func.radians(col_ra - ra0))

    @classmethod
    def area_distance_order(cls, tbl, area):
        """ORDER BY da busca por área: da mais próxima para a mais distante
        do centro. Só é calculado para as linhas que passaram no filtro da
        área.
        """
        return desc(cls.cos_separation(tbl, area))

    def q3c_clause(self, ra_col, dec_col, ra, dec, radius):
        # Identificadores não são parametrizáveis: valida e põe entre aspas.
        # Os valores vão como bind params.
        self._assert_safe_identifier(ra_col)
        self._assert_safe_identifier(dec_col)
        stm = text(
            f'q3c_radial_query("{ra_col}", "{dec_col}", '
            ":area_ra, :area_dec, :area_radius)",
        ).bindparams(
            bindparam("area_ra", ra),
            bindparam("area_dec", dec),
            bindparam("area_radius", radius),
        )
        return and_(stm).self_group()

    @staticmethod
    def box_clause(col_ra, col_dec, ra, dec, radius):
        dec_min = max(-90.0, dec - radius)
        dec_max = min(90.0, dec + radius)
        dec_clause = col_dec.between(dec_min, dec_max)

        # O quadrado toca um polo: qualquer RA serve.
        if dec_min <= -90.0 or dec_max >= 90.0:  # noqa: PLR2004
            return dec_clause

        # Meia-largura em RA no dec mais distante do equador do quadrado,
        # para que o quadrado contenha o círculo inteiro.
        cos_dec = math.cos(math.radians(max(abs(dec_min), abs(dec_max))))
        if cos_dec <= 0:
            return dec_clause
        dra = radius / cos_dec
        if dra >= 180.0:  # noqa: PLR2004
            return dec_clause

        ra = ra % 360.0
        ra_min = ra - dra
        ra_max = ra + dra

        if ra_min < 0:
            ra_clause = or_(col_ra >= ra_min + 360.0, col_ra <= ra_max)
        elif ra_max >= 360.0:  # noqa: PLR2004
            ra_clause = or_(col_ra >= ra_min, col_ra <= ra_max - 360.0)
        else:
            ra_clause = col_ra.between(ra_min, ra_max)

        return and_(dec_clause, ra_clause).self_group()

    def get_count(self, tablename):
        return super().get_count(tablename, schema=self.schema)

    def get_table_status(self, tablename):
        return super().get_table_status(tablename, schema=self.schema)

    def parse_url_filters(self, tbl, url_filters):
        filters = []

        for filter_key, value in url_filters.items():
            # Separar field_name e operator
            if "__" in filter_key:
                field_name, operator = filter_key.rsplit("__", 1)
                operator = f"__{operator}"
            else:
                field_name = filter_key
                operator = "__eq"

            # Recupera a coluna sqlalchemy
            tbl_col = tbl.c.get(field_name)

            filters.append(
                {"column": tbl_col, "operator": operator, "value": value},
            )

        return filters

    def drop_user_table(self, tablename):
        """Remove uma tabela do schema do usuário.

        Args:
            tablename (str): Nome da tabela a ser removida.
        """
        super().drop_table(schema=self.schema, tablename=tablename)

    def add_columns(self, tablename, columns):
        """Adiciona colunas em uma tabela do schema do usuário.

        Args:
            tablename (str): Nome da tabela a ser alterada.
            columns (dict): {nome_da_coluna: tipo_sql} a adicionar.
        """
        super().add_columns(schema=self.schema, tablename=tablename, columns=columns)

    def update_row(self, tablename, id_column, id_value, values):
        """Atualiza uma linha de uma tabela do schema do usuário.

        Args:
            tablename (str): Nome da tabela a ser atualizada.
            id_column (str): Nome da coluna usada para localizar a linha.
            id_value: Valor da coluna id_column que identifica a linha.
            values (dict): {nome_da_coluna: novo_valor} a atualizar.

        Returns:
            int: Número de linhas afetadas (0 ou 1).
        """
        return super().update_row(
            schema=self.schema,
            tablename=tablename,
            id_column=id_column,
            id_value=id_value,
            values=values,
        )

    # ---------------------------------------------

    def get_user_tables_detailed(self):
        """Retorna informações detalhadas sobre todas as tabelas do schema
        do usuário.

        Returns:
            list: Lista de dicionários com informações detalhadas de cada tabela
        """

        # Query para obter informações detalhadas das tabelas
        stm = text("""
            SELECT
                n.nspname as table_schema,
                c.relname as table_name,
                'BASE TABLE' as table_type,
                COALESCE(
                    pg_catalog.obj_description(c.oid, 'pg_class'), ''
                ) as description,
                CASE
                    WHEN c.reltuples >= 0 THEN c.reltuples::bigint
                    ELSE 0
                END as rows,
                pg_size_pretty(pg_total_relation_size(c.oid)) as total_size,
                pg_total_relation_size(c.oid) as total_bytes,
                pg_table_size(c.oid) as table_bytes,
                pg_indexes_size(c.oid) as index_bytes,
                CASE
                    WHEN c.reltuples >= 0 THEN c.reltuples::bigint
                    ELSE 0
                END as row_estimate,
                c.relpages as pages,
                c.relhasindex as has_indexes,
                c.relchecks as check_constraints,
                -- Verifica se tem chave primária
                EXISTS (
                    SELECT 1 FROM pg_catalog.pg_index i
                    WHERE i.indrelid = c.oid AND i.indisprimary
                ) as has_primary_key,
                -- Conta constraints únicas (incluindo PK)
                (
                    SELECT count(*) FROM pg_catalog.pg_constraint co
                    WHERE co.conrelid = c.oid AND co.contype IN ('p', 'u')
                ) as unique_constraints,
                -- Conta constraints de verificação
                (
                    SELECT count(*) FROM pg_catalog.pg_constraint co
                    WHERE co.conrelid = c.oid AND co.contype = 'c'
                ) as check_constraints_count,
                -- Conta foreign keys
                (
                    SELECT count(*) FROM pg_catalog.pg_constraint co
                    WHERE co.conrelid = c.oid AND co.contype = 'f'
                ) as foreign_keys,
                (SELECT count(*)
                FROM pg_catalog.pg_attribute a
                WHERE a.attrelid = c.oid
                AND a.attnum > 0
                AND NOT a.attisdropped) as column_count,
                pg_catalog.pg_stat_get_last_analyze_time(c.oid) as last_analyzed,
                pg_catalog.pg_stat_get_last_autoanalyze_time(
                    c.oid
                ) as last_autoanalyzed,
                pg_catalog.pg_stat_get_last_autovacuum_time(c.oid) as last_autovacuum,
                pg_catalog.pg_stat_get_last_vacuum_time(c.oid) as last_vacuum
            FROM pg_catalog.pg_class c
            LEFT JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = :schema
            AND c.relkind = 'r'
            ORDER BY pg_total_relation_size(c.oid) DESC;
        """)

        # Executa a query
        results = self.fetchall_dict(stm, {"schema": self.schema})

        # Processa os resultados para formatar as informações
        detailed_tables = []
        for table_info in results:
            detailed_table = {
                "schema": table_info["table_schema"],
                "table_name": table_info["table_name"],
                "table_type": table_info["table_type"],
                "description": table_info["description"] or None,
                "rows": table_info["rows"] or table_info["rows"] or 0,
                "row_estimate": table_info["rows"] or table_info["row_estimate"] or 0,
                "columns": table_info["column_count"] or 0,
                "total_bytes": table_info["total_bytes"] or 0,
                "table_bytes": table_info["table_bytes"] or 0,
                "index_bytes": table_info["index_bytes"] or 0,
                "pages": table_info["pages"] or 0,
                "has_indexes": table_info["has_indexes"],
                "has_primary_key": table_info["has_primary_key"],
                "check_constraints": table_info["check_constraints"],
                "unique_constraints": table_info["unique_constraints"],
                "check_constraints_count": table_info["check_constraints_count"],
                "foreign_keys": table_info["foreign_keys"],
                "last_analyzed": table_info["last_analyzed"],
                "last_autoanalyzed": table_info["last_autoanalyzed"],
                "last_vacuum": table_info["last_vacuum"],
                "last_autovacuum": table_info["last_autovacuum"],
            }
            detailed_tables.append(detailed_table)

        return detailed_tables

    def get_tables_without_stats(self):
        """Retorna tabelas que não possuem estatísticas atualizadas no
        schema do usuário.

        Returns:
            list: Lista de dicionários com informações das tabelas sem
            estatísticas atualizadas
            [{
                'schema_name': 'nome_do_schema',
                'table_name': 'nome_da_tabela',
                'estimated_rows': 0,
                'last_analyzed': None,
                'last_autoanalyzed': None
            }]
        """

        stm = text("""
                SELECT
                    n.nspname as schema_name,
                    c.relname as table_name,
                    c.reltuples as estimated_rows,
                    pg_catalog.pg_stat_get_last_analyze_time(c.oid) as last_analyzed,
                    pg_catalog.pg_stat_get_last_autoanalyze_time(
                        c.oid
                    ) as last_autoanalyzed
                FROM pg_catalog.pg_class c
                JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = :schema
                AND c.relkind = 'r'
                AND (
                    c.reltuples < 0
                    OR pg_catalog.pg_stat_get_last_analyze_time(c.oid) IS NULL
                )
                ORDER BY c.relname;
            """)

        # Executa a query
        return self.fetchall_dict(stm, {"schema": self.schema})

    def analyze_tables_without_stats(self):
        """Executa o comando ANALYZE nas tabelas que não possuem
        estatísticas atualizadas no schema do usuário.

        Returns:
            list: Lista de nomes das tabelas que foram analisadas
        """

        tables_without_stats = self.get_tables_without_stats()
        analyzed_tables = []

        for table in tables_without_stats:
            table_name = table["table_name"]
            self.analyze_table(self.schema, table_name)
            analyzed_tables.append(table_name)

        return analyzed_tables

    def total_size_tables(self):
        """Calcula o tamanho total ocupado por todas as tabelas no schema do usuário.

        Returns:
            int: Tamanho total em bytes
        """

        # stm = text("""
        #     SELECT
        #         SUM(pg_total_relation_size(c.oid)) as total_bytes
        #     FROM pg_catalog.pg_class c
        #     JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
        #     WHERE n.nspname = :schema
        #     AND c.relkind = 'r';
        # """)

        stm = text("""
            SELECT
                nspname AS schema_name,
                SUM(pg_total_relation_size(pg_class.oid)) AS total_bytes
            FROM
                pg_class
                JOIN pg_namespace ON relnamespace = pg_namespace.oid
            WHERE
                nspname = :schema  -- substitua pelo seu schema
                -- tabelas, materialized views, TOAST, partitions
                AND relkind IN ('r', 'm', 't', 'p')
            GROUP BY
                nspname;
        """)

        # No rows at all when the schema has no tables yet (GROUP BY with
        # nothing to group), not just a NULL total_bytes - result itself is
        # None then, not a dict with a None value.
        result = self.fetchone_dict(stm, {"schema": self.schema})
        if result is None:
            return 0
        return result["total_bytes"] if result["total_bytes"] is not None else 0
