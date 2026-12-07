'use client';
import { useEffect, useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useAladinContext } from './AladinContext';
import {
  PHOTOZ_CENTER_CLUSTER,
  PHOTOZ_FILTERS,
  PHOTOZ_PAGE_SIZE,
  photozParamsFromSettings,
  photozSearchRadiusDeg,
  resolvePhotozTable,
} from './photoz';
import { getColumnValues, getPhotozSources, getPhotozTables } from '@/services/Metadata';

/** Tabelas de photo-z que o usuário pode ler (dialog e Settings). */
export function usePhotozTables() {
  return useQuery({
    queryKey: ['photozTables'],
    queryFn: async () => (await getPhotozTables()).data ?? [],
    staleTime: 5 * 60000,
  });
}

/** Valores distintos de uma coluna da tabela de photo-z (opções de filtro). */
export function usePhotozColumnValues(tableId, column, enabled = true) {
  return useQuery({
    queryKey: ['photozColumnValues', tableId, column],
    queryFn: async () => (await getColumnValues({ tableId, column })).data?.values ?? [],
    enabled: enabled && !!tableId && !!column,
    staleTime: 30 * 60000,
  });
}

const EMPTY_FILTERS = Object.fromEntries(PHOTOZ_FILTERS.map(f => [f.key, []]));

/**
 * Fontes de photo-z ao redor do registro exibido: busca por área numa tabela
 * de photo-z, filtrada pelo intervalo de z, e desenho no Aladin com a cor de
 * cada z. O raio depende de `centerKind` (ver photozSearchRadiusDeg): no
 * cluster é o raio do cluster × fator, limitado a maxRadiusDeg; no target é
 * o próprio maxRadiusDeg.
 *
 * - `enabled` liga a busca e o overlay (Show no dialog, ou showOnOpen do
 *   Settings.photoz); Remove desliga.
 * - Trocar de cluster, tabela, fator, raio máximo, intervalo de z ou os
 *   filtros de survey/source refaz a
 *   busca (está na queryKey); shape, tamanho e colormap só redesenham.
 */
export function usePhotoz(catalog, record, centerKind = PHOTOZ_CENTER_CLUSTER) {
  const {
    isReady,
    photozOverlay,
    setPhotozSources,
    setPhotozVisibility,
    removePhotozSources,
  } = useAladinContext();

  const saved = catalog?.settings?.photoz;
  const [params, setParamsState] = useState(() => photozParamsFromSettings(saved));
  const [tableId, setTableId] = useState(saved?.tableId ?? null);
  const [enabled, setEnabled] = useState(!!saved?.showOnOpen);

  // Catálogo carregado depois (ou trocado): volta aos defaults dele.
  useEffect(() => {
    setParamsState(photozParamsFromSettings(saved));
    setTableId(saved?.tableId ?? null);
    setEnabled(!!saved?.showOnOpen);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [catalog?.id]);

  const setParams = (changes) => setParamsState(prev => ({ ...prev, ...changes }));

  // Filtros por survey/source: valores escolhidos no dialog (vazio = todos).
  const [filters, setFiltersState] = useState(EMPTY_FILTERS);
  const setFilter = (key, values) => setFiltersState(prev => ({ ...prev, [key]: values }));

  const tablesQuery = usePhotozTables();
  const tables = useMemo(() => tablesQuery.data ?? [], [tablesQuery.data]);
  // Tabela salva que o usuário não pode ler é ignorada (usa a primeira).
  const table = resolvePhotozTable(tables, tableId);

  // Trocar de tabela limpa os filtros (os valores são de outra tabela).
  useEffect(() => {
    setFiltersState(EMPTY_FILTERS);
  }, [table?.id]);

  // {<coluna real>: [valores]}, só para as colunas que a tabela tem.
  const columnFilters = useMemo(() => {
    const result = {};
    PHOTOZ_FILTERS.forEach(({ key, column }) => {
      if (table?.[column] && filters[key]?.length) result[table[column]] = filters[key];
    });
    return result;
  }, [table, filters]);

  // O record pode ser de outro catálogo (fica na sessão ao trocar de catálogo).
  const hasRecord = !!record
    && record.meta_catalog_id === catalog?.id
    && Number.isFinite(parseFloat(record.meta_ra))
    && Number.isFinite(parseFloat(record.meta_dec));

  const searchRadiusDeg = hasRecord ? photozSearchRadiusDeg(record, catalog?.settings, params, centerKind) : null;

  const query = useQuery({
    queryKey: ['photoz', table?.id, record?.meta_id, searchRadiusDeg, params.zMin, params.zMax, columnFilters],
    queryFn: async () => {
      const start = performance.now();
      const response = await getPhotozSources({
        tableId: table.id,
        ra: parseFloat(record.meta_ra),
        dec: parseFloat(record.meta_dec),
        radiusDeg: searchRadiusDeg,
        zColumn: table.z_column,
        zMin: params.zMin,
        zMax: params.zMax,
        pageSize: PHOTOZ_PAGE_SIZE,
        filters: columnFilters,
      });
      return {
        rows: response.data.results ?? [],
        hasMore: !!response.data.has_more,
        elapsedMs: performance.now() - start,
      };
    },
    enabled: enabled && isReady && hasRecord && !!table?.z_column,
    staleTime: 5 * 60000,
    retry: false,
  });

  const tableTitle = table?.title;

  useEffect(() => {
    if (!isReady) return;
    if (!enabled || !table) {
      removePhotozSources();
      return;
    }
    // Erro na busca: não deixa no Aladin as fontes de outro registro.
    if (query.isError) {
      removePhotozSources();
      return;
    }
    if (!query.data) return;

    setPhotozSources(query.data.rows, {
      name: tableTitle ? `Photo-z: ${tableTitle}` : 'Photo-z',
      shape: params.shape,
      sourceSize: params.sourceSize,
      colormap: params.colormap,
      zMin: params.zMin,
      zMax: params.zMax,
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isReady, enabled, !!table, tableTitle, query.data, query.isError, params.shape, params.sourceSize, params.colormap]);

  const error = query.error
    ? (query.error.response?.data?.error ?? query.error.message ?? 'Request failed')
    : null;

  return {
    centerKind,
    tables,
    tablesLoading: tablesQuery.isLoading,
    table,
    setTableId,
    params,
    setParams,
    filters,
    setFilter,
    enabled,
    // Show liga o overlay já visível.
    show: () => {
      setPhotozVisibility(true);
      setEnabled(true);
    },
    remove: () => setEnabled(false),
    visible: enabled && (photozOverlay?.visible ?? true),
    setVisible: setPhotozVisibility,
    hasRecord,
    searchRadiusDeg,
    isFetching: query.isFetching,
    count: query.data ? query.data.rows.length : null,
    hasMore: query.data?.hasMore ?? false,
    elapsedMs: query.data?.elapsedMs ?? null,
    error,
  };
}
