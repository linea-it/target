import React from "react";
import Box from '@mui/material/Box';
import TextField from '@mui/material/TextField';
import MenuItem from '@mui/material/MenuItem';
import LinearProgress from '@mui/material/LinearProgress';
import Alert from '@mui/material/Alert';
import AlertTitle from '@mui/material/AlertTitle';

import RegisterCatalogToolbar from "./Toolbar";
import AdminSchemaSelect, { PARQUET_SOURCE } from "./AdminSchemaSelect";
import ParquetFileSelect from "@/components/ParquetFileSelect";
import { useRegisterCatalog } from "@/contexts/RegisterCatalogContext";
import UserTableSelect from "@/components/UserTableSelect";
import RelatedTableSelect from "@/components/RelatedTableSelect";
import RegistrableSchemaTableSelect from "@/components/RegistrableSchemaTableSelect";
import { useMutation } from '@tanstack/react-query'
import { registerUserTable, updateUserTable } from "@/services/Metadata";
import { useAuth } from "@/contexts/AuthContext";



export default function RegisterCatalogBasicInformation() {

  const { catalog, setCatalog, setActiveStep } = useRegisterCatalog();
  const { settings } = useAuth();
  const [adminSchema, setAdminSchema] = React.useState('');

  const mutation = useMutation({
    mutationFn: (data) => {
      if (data.id) {
        return updateUserTable(data)
      } else {
        return registerUserTable(data)
      }
    },
    onSuccess: (data, variables, context) => {
      setCatalog(data.data)
      setActiveStep(prevActiveStep => prevActiveStep + 1);
    },
    onError: (error, variables, context) => {
      console.log('onError', error)
      // An error happened!
      console.log(`rolling back optimistic update with id ${context.id}`)
    }
  })


  // Catálogos em parquet: só admin e só photo-z.
  const isParquet = adminSchema === PARQUET_SOURCE

  const handleAdminSchemaChange = (value) => {
    setAdminSchema(value)
    if (value === PARQUET_SOURCE) {
      setCatalog({
        ...catalog,
        catalog_type: 'photoz',
        related_table_name: '',
        source_kind: 'parquet',
        file_path: '',
        schema: '',
        table: '',
      })
    } else if (catalog.source_kind === 'parquet') {
      setCatalog({ ...catalog, source_kind: 'database', file_path: '', schema: '', table: '' })
    }
  }

  const onSelectParquetFile = (value) => {
    setCatalog({ ...catalog, file_path: value })
  }

  const handleNext = () => {
    mutation.mutate(catalog)
  }

  const onSelectTable = (value) => {
    let [schema, table] = value.split('.')
    setCatalog({
      ...catalog,
      schema: schema,
      table: table
    })
  }

  const onSelectRelatedTable = (value) => {
    setCatalog({
      ...catalog,
      related_table_name: value
    })
  }

  // Trocar o tipo limpa a tabela de membros (só existe para cluster).
  const handleTypeChange = (e) => {
    setCatalog({
      ...catalog,
      catalog_type: e.target.value,
      related_table_name: '',
    })
  }

  const handleChange = (e) => {
    setCatalog({
      ...catalog,
      [e.target.name]: e.target.value
    })
  }

  const hasSource = isParquet && !catalog.id ? catalog.file_path : catalog.schema && catalog.table
  const isValid = catalog.title && hasSource ? true : false
  const mainTableValue = catalog.schema && catalog.table ? `${catalog.schema}.${catalog.table}` : ''

  return (
    <Box
      component="form"
      sx={{ '& > :not(style)': { mb: 2 } }}
      noValidate
      autoComplete="off"
    >
      {!catalog.id && (<AdminSchemaSelect value={adminSchema} onChange={handleAdminSchemaChange} />)}

      {/* Com clusters habilitados também é possível registrar tabelas de
          photo-z, usadas no Aladin do Cluster Detail. */}
      {settings?.enable_cluster && (
        <TextField
          label="Type"
          variant="outlined"
          fullWidth
          name="catalog_type"
          value={catalog.catalog_type}
          select
          disabled={!!catalog.id || isParquet}
          helperText={isParquet ? 'Parquet files can only be registered as Photo-z catalogs' : undefined}
          onChange={handleTypeChange}
        >
          <MenuItem key="cluster-option" value="cluster">Cluster</MenuItem>
          <MenuItem key="photoz-option" value="photoz">Photo-z</MenuItem>
        </TextField>
      )}

      {catalog.id ? (
        <TextField
          label={catalog.source_kind === 'parquet' ? 'Parquet file' : 'Table'}
          variant="outlined"
          fullWidth
          value={catalog.source_kind === 'parquet' ? catalog.file_path : `${catalog.schema}.${catalog.table}`}
          disabled />
      ) : isParquet ? (
        <ParquetFileSelect onChange={onSelectParquetFile} value={catalog.file_path || ''} />
      ) : adminSchema ? (
        <RegistrableSchemaTableSelect
          schema={adminSchema}
          onChange={onSelectTable}
          value={mainTableValue}
          exclude={catalog.related_table_name}
          label={catalog.catalog_type === 'cluster' ? 'Select Cluster Table' : 'Select Table'}
        />
      ) : (
        <UserTableSelect onChange={onSelectTable} value={mainTableValue} exclude={catalog.related_table_name} label={catalog.catalog_type === 'cluster' ? 'Select Cluster Table' : 'Select Table'} />
      )}

      {catalog.catalog_type === 'cluster' && (
        <>
          {catalog.related_table && (<TextField label="Table" variant="outlined" fullWidth value={`${catalog.related_table_name}`} disabled />)}
          {!catalog.related_table && adminSchema && (
            <RegistrableSchemaTableSelect
              schema={adminSchema}
              onChange={onSelectRelatedTable}
              value={catalog.related_table_name ? `${catalog.related_table_name}` : ''}
              exclude={mainTableValue}
              label="Select Related Cluster Members Table"
            />
          )}
          {!catalog.related_table && !adminSchema && (<RelatedTableSelect onChange={onSelectRelatedTable} value={catalog.related_table_name ? `${catalog.related_table_name}` : ''} exclude={mainTableValue} />)}
        </>
      )}

      <TextField
        label="Name"
        variant="outlined"
        fullWidth
        name="title"
        value={catalog.title}
        onChange={handleChange} />

      {/* <TextField
        label="Type"
        variant="outlined"
        fullWidth
        name="catalog_type"
        value={catalog.catalog_type}
        select
        onChange={handleChange}
      >
        <MenuItem key="target-option" value="target">Target</MenuItem>
        <MenuItem key="cluster-option" value="cluster">Cluster</MenuItem>
      </TextField> */}

      <TextField
        label="Description"
        variant="outlined"
        multiline
        rows={5}
        fullWidth
        name="description"
        value={catalog.description}
        onChange={handleChange} />

      {mutation.isLoading ? <LinearProgress /> : null}
      {mutation.isError ? <Alert severity="error">
        <AlertTitle>{mutation.error.message}</AlertTitle>{mutation.error.response.data.error}</Alert> : null}

      {!isValid && (<RegisterCatalogToolbar />)}
      {isValid && (<RegisterCatalogToolbar onNext={handleNext} />)}

    </Box>
  );
}
