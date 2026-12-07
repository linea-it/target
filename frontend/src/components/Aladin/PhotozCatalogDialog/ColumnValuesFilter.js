'use client';

import React from 'react';
import Autocomplete from '@mui/material/Autocomplete';
import CircularProgress from '@mui/material/CircularProgress';
import TextField from '@mui/material/TextField';
import PropTypes from 'prop-types';

import { usePhotozColumnValues } from '@/components/Aladin/usePhotoz';

/**
 * Filtro de múltipla escolha pelos valores distintos de uma coluna da tabela
 * de photo-z (ex.: survey, source). Nenhum valor escolhido = sem filtro.
 * Sem `column` (a tabela não tem a coluna), fica desabilitado e não busca
 * opções.
 */
export default function ColumnValuesFilter({ tableId, column, label, value, onChange, disabled = false, helperText }) {
  const { data: options = [], isLoading } = usePhotozColumnValues(tableId, column);

  return (
    <Autocomplete
      multiple
      size="small"
      limitTags={3}
      options={options}
      value={value}
      onChange={(event, selected) => onChange(selected)}
      disabled={disabled}
      loading={isLoading}
      filterSelectedOptions
      renderInput={(params) => (
        <TextField
          {...params}
          label={label}
          placeholder={value.length || disabled ? '' : 'All'}
          helperText={helperText}
          slotProps={{
            input: {
              ...params.InputProps,
              endAdornment: (
                <>
                  {isLoading ? <CircularProgress color="inherit" size={16} /> : null}
                  {params.InputProps.endAdornment}
                </>
              ),
            },
          }}
        />
      )}
    />
  );
}

ColumnValuesFilter.propTypes = {
  tableId: PropTypes.number,
  column: PropTypes.string,
  label: PropTypes.string.isRequired,
  value: PropTypes.arrayOf(PropTypes.string).isRequired,
  onChange: PropTypes.func.isRequired,
  disabled: PropTypes.bool,
  helperText: PropTypes.string,
};
