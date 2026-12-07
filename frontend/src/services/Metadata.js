import { api, parseQueryOptions } from "./Api";

export const userTables = (params) => {
    const queryParams = parseQueryOptions(params)
    return api.get("metadata/user_tables/", queryParams);
}

export const availableUserTables = () => {
    return api.get("metadata/user_tables/mydb_tables/");
}

export const publicSchemas = () => {
    return api.get("metadata/user_tables/public_schemas/");
}

export const registrableSchemaTables = (schema) => {
    return api.get("metadata/user_tables/registrable_schema_tables/", { params: { schema } });
}

// Arquivos parquet de PARQUET_CATALOGS_DIR ainda não registrados (só admin).
export const registrableParquetFiles = () => {
    return api.get("metadata/user_tables/registrable_parquet_files/");
}

export const registerUserTable = (data) => {
    return api.post("metadata/user_tables/", {
        ...data,
        schema: data.schema,
        name: data.table,
    });
}

export const updateUserTable = (data) => {
    return api.patch(`metadata/user_tables/${data.id}/`, data);
}

export const completeUserTableRegistration = ({ id }) => {
    return api.post(`metadata/user_tables/${id}/complete_registration/`);
}

export const deleteUserTable = (id) => {
    return api.delete(`metadata/user_tables/${id}/`);
}

export const pendingRegistration = () => {
    return api.get("metadata/user_tables/pending_registration/");
}

export const getMetadataBySchemaTable = ({ queryKey }) => {
    const params = queryKey[1]
    return api.get(`metadata/user_tables/`, { params: { schema: params.schema, name: params.table } })
}

export const getMetadataById = ({ tableId }) => {
    return api.get(`metadata/user_tables/${tableId}/`)
}

export const getTableColumn = (id) => {
    return api.get(`metadata/tables/${id}/columns/`)
}

export const updateTableColumn = (data) => {
    return api.patch(`metadata/columns/${data.id}/`, { ...data, ucd: data.ucd === null ? '' : data.ucd });
}

export const getTableData = (params) => {
    const queryParams = parseQueryOptions(params)
    return api.get(`metadata/user_tables/${params.tableId}/data/`, queryParams)
}

export const getMembersTableData = (params) => {
    // Igual a tabledata mais adiciona o filtro por cluster id.
    // Permiter utilizar todas as opções de paginação, ordenação e filtro.
    const queryParams = parseQueryOptions(params)
    queryParams.params[params.property_cross_id] = params.clusterId
    return api.get(`metadata/user_tables/${params.tableId}/data/`, queryParams)
}

export const getTableRowById = ({ queryKey }) => {
    const params = queryKey[1]
    return api.get(`metadata/user_tables/${params.tableId}/data/`, {
        params: {
            ...params.filters,
        }
    })
}

export const getClusterMembers = ({ tableId, property_cross_id, value }) => {
    return api.get(`metadata/user_tables/${tableId}/data/`, {
        params: {
            [property_cross_id]: value,
            pageSize: 1000
        }
    })
}


// Clusters da mesma tabela ao redor de (ra, dec): busca por área no endpoint
// data/ (radiusDeg em graus; method 'q3c' | 'box').
export const getNeighborClusters = ({ tableId, ra, dec, radiusDeg, method, pageSize }) => {
    return api.get(`metadata/user_tables/${tableId}/data/`, {
        params: {
            cone_ra: ra,
            cone_dec: dec,
            cone_radius: radiusDeg,
            cone_method: method,
            pageSize,
        }
    })
}

// Tabelas de photo-z que o usuário pode ler (próprias e públicas):
// [{ id, title, schema, table, is_public, z_column }].
export const getPhotozTables = () => {
    return api.get('metadata/user_tables/photoz_tables/')
}

// Fontes de uma tabela de photo-z ao redor de (ra, dec): busca por área
// (box) no endpoint data/, filtrada pelo intervalo de z na coluna zColumn.
// `filters`: {<coluna>: [valores]}; vira <coluna>__in=v1,v2 (listas vazias
// são ignoradas).
export const getPhotozSources = ({ tableId, ra, dec, radiusDeg, zColumn, zMin, zMax, pageSize, filters = {} }) => {
    const inFilters = {}
    Object.entries(filters).forEach(([column, values]) => {
        if (column && values?.length) inFilters[`${column}__in`] = values.join(',')
    })
    return api.get(`metadata/user_tables/${tableId}/data/`, {
        params: {
            cone_ra: ra,
            cone_dec: dec,
            cone_radius: radiusDeg,
            cone_method: 'box',
            [`${zColumn}__gte`]: zMin,
            [`${zColumn}__lte`]: zMax,
            ...inFilters,
            pageSize,
        }
    })
}

// Valores distintos de uma coluna (opções de filtro).
export const getColumnValues = ({ tableId, column }) => {
    return api.get(`metadata/user_tables/${tableId}/column_values/`, { params: { column } })
}

export const getNotebookHtml = ({ tableId, propertyId, recordId }) => {
    return api.get(`metadata/user_tables/${tableId}/notebook/`, {
        params: { [propertyId]: recordId },
        timeout: 120000,
    })
}

export const downloadClusterNotebook = async ({ tableId, propertyId, recordId }) => {
    const response = await api.get(`metadata/user_tables/${tableId}/notebook/download/`, {
        params: { [propertyId]: recordId },
        responseType: 'blob',
        timeout: 120000,
    })

    const clusterId = recordId || 'cluster'
    const blob = new Blob([response.data], { type: 'application/x-ipynb' })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `cluster_${clusterId}_analysis.ipynb`
    document.body.appendChild(link)
    link.click()
    link.remove()
    window.URL.revokeObjectURL(url)
}

export const createTableSettings = (data) => {
    return api.post("metadata/settings/", data);
}

export const updateTableSettings = (data) => {
    return api.patch(`metadata/settings/${data.id}/`, data);
}

export const getCatalogDiagnostic = ({ tableId }) => {
    return api.get(`metadata/user_tables/${tableId}/catalog_diagnostic/`)
}

export const downloadCatalogDiagnostic = async ({ tableId }) => {
    const response = await api.get(`metadata/user_tables/${tableId}/catalog_diagnostic/download/`, {
        responseType: 'blob',
    })

    const blob = new Blob([response.data], { type: 'application/x-ipynb' })
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `cluster_catalog_diagnostic_${tableId}.ipynb`
    document.body.appendChild(link)
    link.click()
    link.remove()
    window.URL.revokeObjectURL(url)
}

export const regenerateCatalogDiagnostic = ({ tableId }) => {
    return api.post(`metadata/user_tables/${tableId}/catalog_diagnostic/regenerate/`)
}

export const previewFilterSql = ({ tableId, filterModel }) => {
    // Envia o filterModel bruto do MUI DataGrid (items/logicOperator), não
    // achatado via parseQueryOptions - o backend (filter_to_sql.py) espera
    // esse formato para montar o SQL, diferente do endpoint /data/.
    return api.post(`metadata/user_tables/${tableId}/filter_preview/`, {
        filter_model: filterModel,
    })
}

export const materializeTable = ({ tableId, filterModel, tableName }) => {
    return api.post(`metadata/user_tables/${tableId}/materialize/`, {
        filter_model: filterModel,
        table_name: tableName,
    })
}

export const getMaterializationJob = ({ jobId }) => {
    return api.get(`metadata/materialization_jobs/${jobId}/`)
}

export const annotateTableRow = ({ tableId, rowId, ...data }) => {
    // data pode ter quality_flag e/ou comment. Só envia os campos presentes.
    return api.patch(`metadata/user_tables/${tableId}/rows/${rowId}/annotation/`, data);
}
