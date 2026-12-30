import React, { useState, useMemo, useRef } from 'react'
import {
  Grid, Paper, Typography, TextField, MenuItem, Button, RadioGroup, FormControlLabel, Radio, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Dialog,
  DialogTitle, DialogContent, DialogActions,
  Box, Snackbar
} from '@material-ui/core'
import { makeStyles } from '@material-ui/core/styles'
import { generateModelCard } from '../../utils/spiceEmitter'
import { DEVICE_CATEGORIES, SUBTYPE_DEFAULT_ROWS } from './deviceParams'
import {
  saveCustomModel, listCustomModels, getCustomModel, updateCustomModel,
  deleteCustomModel
} from './saveModel'

const useStyles = makeStyles((theme) => ({
  pageWrapper: {
    minHeight: 'calc(100vh - 64px)',
    backgroundColor: theme.palette.background.default,
    padding: theme.spacing(1.5, 3)
  },
  root: {
    maxWidth: 1150,
    width: '100%',
    margin: '0 auto'
  },
  headerBox: {
    marginBottom: theme.spacing(1)
  },
  sectionPaper: {
    padding: theme.spacing(1.5),
    height: '100%',
    backgroundColor: theme.palette.background.paper,
    border: `1px solid ${theme.palette.divider}`
  },
  sectionTitle: {
    fontWeight: 600,
    marginBottom: theme.spacing(0.75),
    color: theme.palette.text.primary
  },
  libraryRow: {
    display: 'flex',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: theme.spacing(1.5)
  },
  libraryLeft: {
    display: 'flex',
    flexWrap: 'wrap',
    alignItems: 'center',
    gap: theme.spacing(1)
  },
  nameInput: {
    minWidth: 200
  },
  subtypeSelect: {
    marginBottom: theme.spacing(1)
  },
  tableContainer: {
    maxHeight: 195,
    border: `1px solid ${theme.palette.divider}`,
    borderRadius: 4
  },
  tableHeadCell: {
    fontWeight: 700,
    fontSize: '0.75rem',
    letterSpacing: '0.05em',
    backgroundColor: theme.palette.type === 'dark' ? theme.palette.grey[900] : theme.palette.grey[100],
    color: theme.palette.text.primary
  },
  selectedRow: {
    backgroundColor: `${theme.palette.action.selected} !important`
  },
  tableActions: {
    display: 'flex',
    justifyContent: 'flex-end',
    gap: theme.spacing(1),
    marginTop: theme.spacing(1)
  },
  removeBtn: {
    backgroundColor: theme.palette.error.main,
    color: theme.palette.error.contrastText,
    '&:hover': {
      backgroundColor: theme.palette.error.dark
    },
    '&:disabled': {
      opacity: 0.45
    }
  },
  previewBox: {
    marginTop: theme.spacing(0.5),
    padding: theme.spacing(1, 1.5),
    backgroundColor: theme.palette.type === 'dark' ? '#121212' : '#1e1e1e',
    color: '#9feaf9',
    fontFamily: 'monospace',
    fontSize: '0.85rem',
    whiteSpace: 'pre-wrap',
    borderRadius: 4,
    border: `1px solid ${theme.palette.divider}`
  }
}))

function cloneRows (subTypeId) {
  const rows = SUBTYPE_DEFAULT_ROWS[subTypeId] || []
  return rows.map((r) => ({ key: r.key, value: r.value }))
}

function findCategoryForSpiceType (spiceType) {
  const upper = (spiceType || '').toUpperCase()
  for (const cat of DEVICE_CATEGORIES) {
    const match = cat.subTypes.find((s) => s.spiceType.toUpperCase() === upper)
    if (match) return { categoryId: cat.id, subTypeId: match.id }
  }
  return null
}

function parseModelText (rawText) {
  // 1. Split into clean lines and join '+' continuation lines
  const lines = rawText.split('\n')
  const joined = []
  for (const line of lines) {
    const trimmed = line.trim()
    if (!trimmed || trimmed.startsWith('*')) continue
    if (trimmed.startsWith('+') && joined.length > 0) {
      joined[joined.length - 1] += ' ' + trimmed.slice(1).trim()
    } else {
      joined.push(trimmed)
    }
  }

  // 2. Find the '.model' line
  const modelLine = joined.find((l) => l.toLowerCase().startsWith('.model '))
  if (!modelLine) return null

  // 3. Split header (before '(') and parameters (inside '(' and ')')
  const openIdx = modelLine.indexOf('(')
  const closeIdx = modelLine.lastIndexOf(')')
  const headerPart = openIdx !== -1 ? modelLine.slice(0, openIdx) : modelLine
  const headerWords = headerPart.trim().split(' ').filter(Boolean)
  if (headerWords.length < 3) return null

  const modelName = headerWords[1]
  const rawType = headerWords[2]

  // 4. Read each 'KEY=VALUE' pair inside parentheses
  const rows = []
  if (openIdx !== -1) {
    const body = closeIdx > openIdx
      ? modelLine.slice(openIdx + 1, closeIdx)
      : modelLine.slice(openIdx + 1)
    const tokens = body.split(' = ').join('=').split('= ').join('=').split(' =').join('=').split(' ').filter(Boolean)
    for (const token of tokens) {
      if (token.includes('=')) {
        const eqIdx = token.indexOf('=')
        const key = token.slice(0, eqIdx).trim().toUpperCase()
        const value = token.slice(eqIdx + 1).trim()
        if (key && value) rows.push({ key, value })
      }
    }
  }
  return { modelName, rawType, rows }
}

export default function ModelBuilder () {
  const classes = useStyles()
  const fileInputRef = useRef(null)

  const [categoryId, setCategoryId] = useState('Diode')
  const [subTypeId, setSubTypeId] = useState('Diode')
  const [name, setName] = useState('')
  const [rows, setRows] = useState(() => cloneRows('Diode'))
  const [selectedIdx, setSelectedIdx] = useState(null)
  const [rawOverride, setRawOverride] = useState('')

  const [addOpen, setAddOpen] = useState(false)
  const [editingId, setEditingId] = useState(null)
  const [editOpen, setEditOpen] = useState(false)
  const [savedModels, setSavedModels] = useState([])
  const [loadingList, setLoadingList] = useState(false)
  const [newParamKey, setNewParamKey] = useState('')
  const [newParamVal, setNewParamVal] = useState('')

  const [saving, setSaving] = useState(false)
  const [status, setStatus] = useState(null) // { ok: bool, msg: string }

  const activeCategory = useMemo(
    () => DEVICE_CATEGORIES.find((c) => c.id === categoryId) || DEVICE_CATEGORIES[0],
    [categoryId]
  )
  const activeSubType = useMemo(
    () => activeCategory.subTypes.find((s) => s.id === subTypeId) || activeCategory.subTypes[0],
    [activeCategory, subTypeId]
  )

  const handleCategoryChange = (e) => {
    const nextCatId = e.target.value
    const nextCat = DEVICE_CATEGORIES.find((c) => c.id === nextCatId)
    const firstSub = nextCat.subTypes[0]
    setCategoryId(nextCatId)
    setSubTypeId(firstSub.id)
    setRows(cloneRows(firstSub.id))
    setSelectedIdx(null)
    setRawOverride('')
    setStatus(null)
  }

  const handleSubTypeChange = (e) => {
    const nextSubId = e.target.value
    setSubTypeId(nextSubId)
    setRows(cloneRows(nextSubId))
    setSelectedIdx(null)
    setRawOverride('')
    setStatus(null)
  }

  const handleValueChange = (idx, nextValue) => {
    setRawOverride('')
    setRows((prev) => prev.map((r, i) => (i === idx ? { ...r, value: nextValue } : r)))
  }

  const handleNew = () => {
    setName('')
    setCategoryId('Diode')
    setSubTypeId('Diode')
    setRows(cloneRows('Diode'))
    setSelectedIdx(null)
    setRawOverride('')
    setEditingId(null)
    setStatus({ ok: true, msg: 'Started a new model. Enter a Model name and edit parameters.' })
  }

  const handleOpenEdit = async () => {
    setEditOpen(true)
    setLoadingList(true)
    try {
      const list = await listCustomModels()
      setSavedModels(list)
    } catch (err) {
      setStatus({ ok: false, msg: 'Please log in to view your saved models.' })
      setEditOpen(false)
    } finally {
      setLoadingList(false)
    }
  }

  const handleSelectModel = async (id) => {
    try {
      const model = await getCustomModel(id)
      const parsed = parseModelText(model.sanitized_content || '')
      setName(model.name)
      if (parsed) {
        const mapped = findCategoryForSpiceType(parsed.rawType)
        if (mapped) {
          setCategoryId(mapped.categoryId)
          setSubTypeId(mapped.subTypeId)
        }
        if (parsed.rows.length > 0) setRows(parsed.rows)
        setRawOverride('')
      } else {
        setRawOverride(model.sanitized_content || '')
      }
      setEditingId(model.id)
      setSelectedIdx(null)
      setEditOpen(false)
      setStatus({ ok: true, msg: `Loaded "${model.name}" for editing.` })
    } catch (err) {
      setStatus({ ok: false, msg: `Could not load model: ${err.message}` })
    }
  }

  const handleDeleteModel = async (id, modelName) => {
    try {
      await deleteCustomModel(id)
      setSavedModels((prev) => prev.filter((m) => m.id !== id))
      if (editingId === id) setEditingId(null)
      setStatus({ ok: true, msg: `Deleted "${modelName}".` })
    } catch (err) {
      setStatus({ ok: false, msg: `Could not delete "${modelName}".` })
    }
  }

  const handleUploadClick = () => {
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
      fileInputRef.current.click()
    }
  }

  const handleFileChange = async (e) => {
    const file = e.target.files && e.target.files[0]
    if (!file) return
    const lowerName = file.name.toLowerCase()
    if (!lowerName.endsWith('.lib') && !lowerName.endsWith('.model')) {
      setStatus({
        ok: false,
        msg: `Unsupported file type "${file.name}". Please upload a .lib or .model file.`
      })
      return
    }
    try {
      const text = await file.text()
      const parsed = parseModelText(text)
      if (parsed) {
        setName(parsed.modelName)
        const mapped = findCategoryForSpiceType(parsed.rawType)
        if (mapped) {
          setCategoryId(mapped.categoryId)
          setSubTypeId(mapped.subTypeId)
        }
        if (parsed.rows.length > 0) {
          setRows(parsed.rows)
        }
        setRawOverride('')
        setSelectedIdx(null)
        setStatus({ ok: true, msg: `Loaded "${file.name}" into the editor.` })
      } else {
        setStatus({
          ok: false,
          msg: `Invalid SPICE model file "${file.name}": no .model definition found.`
        })
      }
    } catch (err) {
      setStatus({ ok: false, msg: `Could not read file: ${err.message}` })
    }
  }

  const handleAddParam = () => {
    const k = newParamKey.trim().toUpperCase()
    const v = newParamVal.trim()
    if (!k || !v) return
    const exists = rows.some((r) => r.key.toUpperCase() === k)
    if (exists) {
      setStatus({ ok: false, msg: `Parameter "${k}" is already in the table.` })
      return
    }
    setRawOverride('')
    setRows((prev) => [...prev, { key: k, value: v }])
    setNewParamKey('')
    setNewParamVal('')
    setAddOpen(false)
    setStatus(null)
  }

  const handleRemoveParam = () => {
    if (selectedIdx === null) return
    setRawOverride('')
    setRows((prev) => prev.filter((_, i) => i !== selectedIdx))
    setSelectedIdx(null)
  }

  const preview = useMemo(() => {
    if (rawOverride) return rawOverride
    const paramObj = {}
    rows.forEach((r) => {
      if (r.key.trim() && r.value.trim()) {
        paramObj[r.key.trim()] = r.value.trim()
      }
    })
    return generateModelCard({
      name,
      deviceType: activeSubType.spiceType,
      params: paramObj
    })
  }, [rawOverride, rows, name, activeSubType])

  const handleSave = async () => {
    setSaving(true)
    setStatus(null)
    try {
      const saved = editingId
        ? await updateCustomModel(editingId, { name, modelType: 'model', spiceText: preview })
        : await saveCustomModel({ name, modelType: 'model', spiceText: preview })
      setEditingId(saved.id)
      setStatus({ ok: true, msg: editingId ? `Updated "${saved.name}".` : `Saved "${saved.name}".` })
    } catch (err) {
      const data = err.response && err.response.data
      const msg = (data && (data.name || data.detail || JSON.stringify(data))) || err.message
      setStatus({ ok: false, msg: String(msg) })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className={classes.pageWrapper}>
      <div className={classes.root}>
        {/* Header */}
        <div className={classes.headerBox}>
          <Typography variant="h5" gutterBottom style={{ fontWeight: 600 }}>
            Model Editor
          </Typography>
          <Typography variant="body2" color="textSecondary">
            Create, edit and import SPICE device-model libraries — diodes, transistors, MOSFETs, JFETs, IGBTs and magnetic cores.
          </Typography>
        </div>

        <Grid container spacing={2}>
          {/* Top Library Bar */}
          <Grid item xs={12}>
            <Paper elevation={0} className={classes.sectionPaper}>
              <Typography variant="subtitle2" className={classes.sectionTitle}>
                Library
              </Typography>
              <div className={classes.libraryRow}>
                <div className={classes.libraryLeft}>
                  <Button variant="outlined" size="small" onClick={handleNew}>
                    New
                  </Button>
                  <Button variant="outlined" size="small" onClick={handleOpenEdit}>
                    Edit
                  </Button>
                  <Button variant="outlined" size="small" onClick={handleUploadClick}>
                    Upload .lib
                  </Button>
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".lib,.model"
                    style={{ display: 'none' }}
                    onChange={handleFileChange}
                  />
                  <TextField
                    className={classes.nameInput}
                    label="Model name"
                    size="small"
                    variant="outlined"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="e.g. MyDiode"
                  />
                </div>
                <Button
                  variant="contained"
                  color="primary"
                  onClick={handleSave}
                  disabled={saving || !name.trim()}
                >
                  {saving ? 'Saving…' : (editingId ? 'Update' : 'Save')}
                </Button>
              </div>
            </Paper>
          </Grid>

          {/* Left Device Type Rail */}
          <Grid item xs={12} md={3}>
            <Paper elevation={0} className={classes.sectionPaper}>
              <Typography variant="subtitle2" className={classes.sectionTitle}>
                Device type
              </Typography>
              <RadioGroup value={categoryId} onChange={handleCategoryChange}>
                {DEVICE_CATEGORIES.map((cat) => (
                  <FormControlLabel
                    key={cat.id}
                    value={cat.id}
                    control={<Radio color="primary" size="small" />}
                    label={cat.label}
                  />
                ))}
              </RadioGroup>
            </Paper>
          </Grid>

          {/* Right Parameters Table Panel */}
          <Grid item xs={12} md={9}>
            <Paper elevation={0} className={classes.sectionPaper}>
              <Typography variant="subtitle2" className={classes.sectionTitle}>
                Parameters
              </Typography>

              {activeCategory.subTypes.length > 1 && (
                <TextField
                  select
                  label="Sub-type"
                  size="small"
                  variant="outlined"
                  fullWidth
                  className={classes.subtypeSelect}
                  value={subTypeId}
                  onChange={handleSubTypeChange}
                >
                  {activeCategory.subTypes.map((st) => (
                    <MenuItem key={st.id} value={st.id}>
                      {st.label}
                    </MenuItem>
                  ))}
                </TextField>
              )}

              <TableContainer className={classes.tableContainer}>
                <Table size="small" stickyHeader>
                  <TableHead>
                    <TableRow>
                      <TableCell className={classes.tableHeadCell} style={{ width: '40%' }}>
                        PARAMETERS
                      </TableCell>
                      <TableCell className={classes.tableHeadCell}>
                        VALUES
                      </TableCell>
                    </TableRow>
                  </TableHead>
                  <TableBody>
                    {rows.map((row, idx) => (
                      <TableRow
                        key={`${row.key}-${idx}`}
                        hover
                        onClick={() => setSelectedIdx(idx)}
                        className={selectedIdx === idx ? classes.selectedRow : ''}
                        style={{ cursor: 'pointer' }}
                      >
                        <TableCell>
                          <Typography variant="body2" style={{ fontWeight: 500 }}>
                            {row.key}
                          </Typography>
                        </TableCell>
                        <TableCell>
                          <TextField
                            fullWidth
                            size="small"
                            value={row.value}
                            onChange={(e) => handleValueChange(idx, e.target.value)}
                            inputProps={{ 'aria-label': row.key }}
                          />
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableContainer>

              <div className={classes.tableActions}>
                <Button variant="outlined" size="small" onClick={() => setAddOpen(true)}>
                  Add parameter
                </Button>
                <Button
                  variant="contained"
                  size="small"
                  className={classes.removeBtn}
                  disabled={selectedIdx === null}
                  onClick={handleRemoveParam}
                >
                  Remove
                </Button>
              </div>
            </Paper>
          </Grid>

          {/* Live Preview Strip */}
          <Grid item xs={12}>
            <Paper elevation={0} className={classes.sectionPaper}>
              <Typography variant="subtitle2" className={classes.sectionTitle}>
                Live preview
              </Typography>
              <div className={classes.previewBox}>{preview}</div>
              {status && (
                <Box mt={1}>
                  <Typography
                    variant="body2"
                    style={{ color: status.ok ? '#2e7d32' : '#d32f2f' }}
                  >
                    {status.msg}
                  </Typography>
                </Box>
              )}
            </Paper>
          </Grid>
        </Grid>

        {/* Add Parameter Dialog */}
        <Dialog open={addOpen} onClose={() => setAddOpen(false)} maxWidth="xs" fullWidth>
          <DialogTitle>Add Parameter</DialogTitle>
          <DialogContent>
            <TextField
              autoFocus
              margin="dense"
              label="Parameter name (e.g. RS)"
              fullWidth
              value={newParamKey}
              onChange={(e) => setNewParamKey(e.target.value)}
            />
            <TextField
              margin="dense"
              label="Value (e.g. 10)"
              fullWidth
              value={newParamVal}
              onChange={(e) => setNewParamVal(e.target.value)}
            />
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setAddOpen(false)}>Cancel</Button>
            <Button
              color="primary"
              variant="contained"
              onClick={handleAddParam}
              disabled={!newParamKey.trim() || !newParamVal.trim()}
            >
              Add
            </Button>
          </DialogActions>
        </Dialog>

        {/* Saved Models (Edit / Delete) Dialog */}
        <Dialog open={editOpen} onClose={() => setEditOpen(false)} maxWidth="sm" fullWidth>
          <DialogTitle>Saved Models</DialogTitle>
          <DialogContent dividers>
            {loadingList ? (
              <Typography variant="body2" color="textSecondary">
                Loading your saved models…
              </Typography>
            ) : savedModels.length === 0 ? (
              <Typography variant="body2" color="textSecondary">
                No saved models yet. Create one and click Save first.
              </Typography>
            ) : (
              savedModels.map((m) => (
                <Box
                  key={m.id}
                  display="flex"
                  alignItems="center"
                  justifyContent="space-between"
                  py={1}
                  borderBottom="1px solid rgba(128,128,128,0.2)"
                >
                  <div>
                    <Typography variant="subtitle2">{m.name}</Typography>
                    <Typography variant="caption" color="textSecondary">
                      {m.model_type}
                    </Typography>
                  </div>
                  <Box display="flex" style={{ gap: 8 }}>
                    <Button
                      size="small"
                      variant="outlined"
                      color="primary"
                      onClick={() => handleSelectModel(m.id)}
                    >
                      Load
                    </Button>
                    <Button
                      size="small"
                      variant="contained"
                      className={classes.removeBtn}
                      onClick={() => handleDeleteModel(m.id, m.name)}
                    >
                      Delete
                    </Button>
                  </Box>
                </Box>
              ))
            )}
          </DialogContent>
          <DialogActions>
            <Button onClick={() => setEditOpen(false)}>Close</Button>
          </DialogActions>
        </Dialog>
        {/* 👇 Paste <Snackbar ... /> right here! */}
        <Snackbar
          open={Boolean(status)}
          autoHideDuration={4000}
          onClose={() => setStatus(null)}
          anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
          message={status ? status.msg : ''}
          ContentProps={{
            style: {
              backgroundColor: status && status.ok ? '#2e7d32' : '#d32f2f',
              color: '#fff',
              fontWeight: 500
            }
          }}
        />
      </div>
    </div>
  )
}
