"""Escolhe o reader de dados de um catálogo registrado: tabela do banco
(MyDB) ou arquivo parquet (ParquetDB). As duas classes têm a mesma
interface de leitura (query, describe_table, get_count, ...).
"""

from dblinea import MyDB
from dblinea import ParquetDB


def get_reader_db(table, user):
    if table.is_parquet:
        return ParquetDB(file_path=table.file_path, tablename=table.name)
    if table.schema.is_public:
        return MyDB(schema=table.schema.name)
    return MyDB(username=user.username)
