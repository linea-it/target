import React from "react";
import Paper from '@mui/material/Paper';
import Grid from '@mui/material/Grid2';
import { useEffect } from 'react'
import TargetProperties from "@/components/TargetProperties";

import { useAladinContext } from '@/components/Aladin/AladinContext';
import AladinViewer from '@/components/Aladin/AladinViewer';
import Box from '@mui/material/Box';
import Toolbar from '@mui/material/Toolbar';
import Tooltip from '@mui/material/Tooltip';
import IconButton from '@mui/material/IconButton';
import CircularProgress from '@mui/material/CircularProgress';
import GradientIcon from '@mui/icons-material/Gradient';
import PhotozCatalogDialog from '@/components/Aladin/PhotozCatalogDialog';
import { usePhotoz } from '@/components/Aladin/usePhotoz';
import { PHOTOZ_CENTER_TARGET } from '@/components/Aladin/photoz';



export default function TargetDetailContainer({ catalog, record }) {

  const { isReady, setTarget, aladinRef, setImageSurvey } = useAladinContext();

  // Fontes de photo-z ao redor do target (só para catálogos de targets).
  const showPhotoz = catalog?.catalog_type === 'target';
  const [photozCatalogOpen, setPhotozCatalogOpen] = React.useState(false);
  const photoz = usePhotoz(showPhotoz ? catalog : null, record, PHOTOZ_CENTER_TARGET);

  useEffect(() => {
    // Quando o catalogo tem uma imagem/survey default
    // Ele é definido apos a instancia do Aladin.

    // console.log("Aladin carregado e pronto para uso");
    // console.log(catalog, isReady)
    // Sem default_image o hook usa a DEFAULT_SURVEY_ID.
    if (catalog && isReady) {
      setImageSurvey(catalog.settings?.default_image)
    }
  }, [catalog, isReady])


  useEffect(() => {
    centerOnTarget()
  }, [record, isReady, aladinRef.current]);


  const centerOnTarget = () => {
    if (!record || !isReady || !aladinRef.current) return;
    // console.log('Setting target in Aladin:', record);
    let fov = catalog?.settings?.default_fov || 5; // Default FOV if not set
    let radius = catalog?.settings?.default_marker_size || 5

    setTarget(record, fov, radius);
  }

  return (
    <Grid container spacing={2} sx={{ height: { xs: 'auto', md: '100%' } }} >
      <Grid size={{ xs: 12, md: 6 }}>
        <Paper sx={{
          height: { xs: 'auto', md: '100%' },
          display: 'flex',
          minHeight: { xs: 0, md: 'auto' },
        }}>
          <TargetProperties record={record} />
        </Paper>
      </Grid>
      <Grid size={{ xs: 12, md: 6 }} sx={{ height: { xs: 420, md: 'auto' } }}>
        <Paper sx={{
          height: '100%',
          display: 'flex',
          flexDirection: 'column',
          minHeight: 420,
        }}
        >
          {showPhotoz && (
            <Toolbar variant="dense">
              <Tooltip title={photoz.tables.length > 0 ? 'Photo-z catalogs' : 'No photo-z table available'}>
                <span>
                  <IconButton
                    aria-label="photoz-catalog"
                    disabled={!record || photoz.tables.length === 0}
                    onClick={() => setPhotozCatalogOpen(true)}
                  >
                    {photoz.isFetching ? <CircularProgress size={24} /> : <GradientIcon />}
                  </IconButton>
                </span>
              </Tooltip>
            </Toolbar>
          )}
          <Box sx={{ position: 'relative', flexGrow: 1, display: 'flex' }}>
            <AladinViewer />
          </Box>
        </Paper>
        {showPhotoz && (
          <PhotozCatalogDialog open={photozCatalogOpen} onClose={() => setPhotozCatalogOpen(false)} photoz={photoz} />
        )}
      </Grid>
    </Grid>
  );
}
