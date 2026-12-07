---
title: "Catálogos de photo-z em arquivo Parquet"
status: "Implementado"
date: 2026-11-19
---

# Catálogos de photo-z em arquivo Parquet

## Contexto

O photo-z do Aladin do Cluster Detail vem de uma tabela registrada
(`docs/photoz-table-plan.md`). O mesmo dado também pode vir de um arquivo
Parquet, e para o usuário não há diferença: o catálogo é registrado, aparece
na lista, abre no grid (filtro, ordenação, paginação), faz busca por área e
funciona no overlay de photo-z.

## Regras

- Só admin registra.
- O catálogo é público e somente leitura: não tem anotação nem
  "Create Catalog from Subset".
- O arquivo é escolhido entre os `*.parquet` de `PARQUET_CATALOGS_DIR`
  (default `/data`). Um diretório com parquets (dataset particionado) também
  conta como catálogo.
- Só `catalog_type = "photoz"`, definido em `Table.PARQUET_CATALOG_TYPES`.
- Os catálogos ficam no schema lógico `PARQUET_SCHEMA_NAME`
  (`parquet_catalogs`), cujo dono é o usuário `catalog_system`. Esse schema
  só existe no Canvas, não no banco.

## Backend

- `Table.source_kind` (`database` | `parquet`) e `Table.file_path` (relativo
  a `PARQUET_CATALOGS_DIR`), adicionados na migration 0021.
- `dblinea/parquetdb.py`: `ParquetDB(MyDB)`.
  - O arquivo vira uma view do DuckDB (`read_parquet`), recriada a cada
    conexão em memória.
  - As queries são montadas pelo próprio `MyDB`: filtros de url, box,
    ordenação, `limit`/`offset` e count.
  - Não aceita q3c e é somente leitura.
  - Só aceita ordenar por coluna da tabela, porque SQL injetado no DuckDB
    poderia ler arquivos do servidor.
  - `resolve_parquet_path` bloqueia paths fora de `PARQUET_CATALOGS_DIR`,
    incluindo `..` e symlinks.
- `target/metadata/readers.py`: `get_reader_db(table, user)` escolhe entre
  `ParquetDB` e `MyDB`.
- `catalog_admin.register_parquet_table`. O `register()` despacha por
  `source_kind`.
- Endpoints:
  - `GET user_tables/registrable_parquet_files/` (admin);
  - `POST user_tables/` com `{source_kind: "parquet", file_path,
    catalog_type: "photoz", title}`;
  - `data/` responde 400 para q3c e 404 se o arquivo sumiu;
  - `filter_preview`/`materialize` respondem 400.
- `list()` checa se o arquivo existe em disco em vez de procurar a tabela no
  banco.
- Settings: `PARQUET_CATALOGS_DIR`, `PARQUET_SCHEMA_NAME`, `DUCKDB_THREADS`
  (2), `DUCKDB_MEMORY_LIMIT` ("1GB").

## Frontend

- Register Catalog: o select de admin tem a opção "Parquet files". Com ela,
  o tipo fica fixo em Photo-z e aparece o `ParquetFileSelect`. O resto do
  wizard (UCDs, complete_registration) é o mesmo.
- O botão "Create Catalog from Subset" fica escondido para parquet.

## Busca por área: círculo ordenado por distância

Vale para parquet e para tabelas do banco (`MyDB.query`/`area_clause`), e
portanto também para os clusters vizinhos.

- `cone_method=box` devolve um **círculo exato**. O box em ra/dec que contém
  o círculo continua como pré-filtro barato (usa índices e as estatísticas
  min/max do parquet). Por cima dele entra o filtro exato
  `cos(separação) >= cos(raio)` (lei dos cossenos esférica), sem q3c.
- Sem `ordering` explícito, o resultado vem ordenado pela distância ao
  centro (`cos(separação)` decrescente). Se o limite (5000 no photo-z) cortar
  o resultado, ficam as fontes mais próximas do cluster.
- Antes, sem ordem e só com o box, o overlay desenhava um quadrado (quando
  não havia corte) ou um pedaço do box na ordem do arquivo, em escada pelos
  pixels HEALPix (quando havia corte).

Medido no cluster 416935 (raio de 1°, z de 0 a 2), direto no DuckDB:

| Query | Tempo | Distância máx. ao centro |
| --- | --- | --- |
| box, sem ordem | 207 ms | 1,41° (canto do box) |
| ordenada por distância | 136 ms | 0,66° |

No COSMOS (515 mil fontes no box), a ordenação custou +50 ms (252 → 300 ms).
Com raio de 30′, a requisição completa pelo frontend levou 533 ms para 2777
fontes, contra 559 ms do box sem filtro de círculo.

## Overlay de photo-z: defaults e filtros

- Defaults (`components/Aladin/photoz.js`, `DEFAULT_PHOTOZ`):
  `maxRadiusDeg = 0.25` e `shape = 'square'`. Valem quando o catálogo não
  tem esses campos salvos em `Settings.photoz`.
- Filtros opcionais por **Survey** e **Source** no `PhotozCatalogDialog`
  (multi-select, vazio = todos). Só aparecem se a tabela tiver uma coluna
  chamada `survey` / `source`, sem diferenciar maiúsculas.
  - `photoz_tables/` devolve `survey_column` e `source_column` (nome real
    da coluna, ou `null`).
  - As opções vêm de `GET user_tables/{id}/column_values/?column=<nome>`:
    valores distintos e não nulos, em ordem, até 1000
    (`MyDB.distinct_values`; ~0,2 s no REF_Z, com 51 surveys e 38 sources).
  - A busca envia `<coluna>__in=v1,v2`. Trocar de tabela limpa os filtros.
  - Os filtros não são salvos nos Settings.

## Memória e performance

Nada é carregado inteiro em memória:
- o DuckDB lê do disco a cada query, só as colunas usadas;
- os row groups são descartados pelo min/max;
- `LIMIT` e top-N param cedo.

Medido com `REF_Z_CLEAN_07_jul_2026.parquet` (20,8 M linhas, 1,1 GB):

| Operação | Tempo |
| --- | --- |
| count / página 1 do grid | 0,01 s / 0,05 s |
| filtro por `survey` | 0,18 s |
| box 1° (5000 de 736 mil fontes) | 0,44 s |
| box 1° + intervalo de z | 0,42 s |
| box 1° cruzando RA = 0 | 0,40 s |
| ordenar o arquivo inteiro por `z` | 2,2 s |

O pico de memória do processo foi de 276 MB.

## Pendências

- Para catálogos muito maiores:
  - usar dataset particionado (HATS), já aceito como diretório;
  - filtrar por `_healpix_29` na busca por área, se o box ficar lento.
