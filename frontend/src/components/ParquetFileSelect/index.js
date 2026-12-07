import React from 'react'
import MenuItem from '@mui/material/MenuItem';
import TextField from '@mui/material/TextField';
import PropTypes from 'prop-types'
import CircularProgress from '@mui/material/CircularProgress';
import { useQuery } from '@tanstack/react-query'
import filesize from 'filesize.js';
import { registrableParquetFiles } from '@/services/Metadata';

// Arquivos parquet do diretório de catálogos do servidor que ainda não foram
// registrados (só admin).
export default function ParquetFileSelect({ onChange, value = '', label = 'Select Parquet File' }) {

  const id = React.useId()

  const { isLoading, data } = useQuery({
    queryKey: ['registrableParquetFiles'],
    queryFn: registrableParquetFiles,
  })

  const files = data?.data || []

  return (
    <TextField
      id={`parquet-file-select-${id}`}
      select
      label={label}
      fullWidth
      disabled={isLoading}
      helperText={!isLoading && files.length === 0 ? 'No unregistered parquet files in the catalogs directory' : undefined}
      slotProps={{
        input: {
          endAdornment: (
            <React.Fragment>
              {isLoading ? <CircularProgress color="inherit" size={20} sx={{ marginRight: 2 }} /> : null}
            </React.Fragment>
          ),
        },
      }}
      value={value && data ? value : ''}
      onChange={e => onChange(e.target.value)}
    >
      {files.length === 0 && <MenuItem value="" />}
      {files.map((option) => (
        <MenuItem key={option.file} value={option.file}>
          {option.file} ({filesize(option.size)})
        </MenuItem>
      ))}
    </TextField>
  )
}
ParquetFileSelect.propTypes = {
  onChange: PropTypes.func.isRequired,
  value: PropTypes.string,
  label: PropTypes.string,
}
