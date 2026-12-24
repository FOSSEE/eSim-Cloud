/* eslint-disable camelcase */
import React, { useEffect } from 'react'
import { useSelector, useDispatch } from 'react-redux'
import PropTypes from 'prop-types'
import Canvg from 'canvg'
import {
  IconButton,
  Tooltip,
  Snackbar,
  Select,
  FormControl,
  InputLabel,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  TextField
} from '@material-ui/core'
import AddBoxOutlinedIcon from '@material-ui/icons/AddBoxOutlined'
import PlayCircleOutlineIcon from '@material-ui/icons/PlayCircleOutline'
import HelpOutlineIcon from '@material-ui/icons/HelpOutline'
import UndoIcon from '@material-ui/icons/Undo'
import RedoIcon from '@material-ui/icons/Redo'
import ZoomInIcon from '@material-ui/icons/ZoomIn'
import ZoomOutIcon from '@material-ui/icons/ZoomOut'
import DeleteIcon from '@material-ui/icons/Delete'
import SettingsOverscanIcon from '@material-ui/icons/SettingsOverscan'
import PrintOutlinedIcon from '@material-ui/icons/PrintOutlined'
import BugReportOutlinedIcon from '@material-ui/icons/BugReportOutlined'
import RotateRightIcon from '@material-ui/icons/RotateRight'
import BorderClearIcon from '@material-ui/icons/BorderClear'
import { makeStyles } from '@material-ui/core/styles'
import CloseIcon from '@material-ui/icons/Close'
import SaveOutlinedIcon from '@material-ui/icons/SaveOutlined'
import OpenInBrowserIcon from '@material-ui/icons/OpenInBrowser'
import ClearAllIcon from '@material-ui/icons/ClearAll'
import CreateNewFolderOutlinedIcon from '@material-ui/icons/CreateNewFolderOutlined'
import LayersIcon from '@material-ui/icons/Layers'
import ImageOutlinedIcon from '@material-ui/icons/ImageOutlined'
import SystemUpdateAltOutlinedIcon from '@material-ui/icons/SystemUpdateAltOutlined'
import PublishIcon from '@material-ui/icons/Publish'
import LibraryAddRoundedIcon from '@material-ui/icons/LibraryAddRounded'
import Button from '@material-ui/core/Button'
import Menu from '@material-ui/core/Menu'
import MenuItem from '@material-ui/core/MenuItem'
import Icon from '@material-ui/core/Icon'
import { Link as RouterLink } from 'react-router-dom'
import queryString from 'query-string'
import { RotateLeft } from '@material-ui/icons'
import AddPhotoAlternateIcon from '@material-ui/icons/AddPhotoAlternate'
import ShareIcon from '@material-ui/icons/Share'
import Alert from '@material-ui/lab/Alert'
import { fetchRole } from '../../redux/actions/authActions'

import {
  NetlistModal,
  HelpScreen,
  ImageExportDialog,
  OpenSchDialog,
  SelectLibrariesModal
} from './ToolbarExtension'
import {
  ZoomIn,
  ZoomOut,
  ZoomAct,
  DeleteComp,
  PrintPreview,
  ErcCheck,
  Rotate,
  GenerateNetList,
  Undo,
  Redo,
  Save,
  ClearGrid,
  RotateACW,
  CopyComponents,
  PasteComponents,
  SelectAll
} from './Helper/ToolbarTools'
import {
  toggleSimulate,
  closeCompProperties,
  setSchXmlData,
  saveSchematic,
  openLocalSch,
  saveToGallery
} from '../../redux/actions/index'
import CreateProject from '../Project/CreateProject'
import api from '../../utils/Api'
import { requestError } from '../../utils/pollTask'
import { importSCHFile } from './Helper/KiCadFileUtils'
import { schematicStore } from './Canvas/schematicStore'
import { generateLTspiceAsc } from './Helper/LtspiceExport'
import { importKicadSchFile } from './TranslationLayer/importKicadSch'
import SubmitResults from '../LTI/SubmitResults'

const useStyles = makeStyles((theme) => ({
  menuButton: {
    marginLeft: 'auto',
    marginRight: theme.spacing(0),
    padding: theme.spacing(1),
    [theme.breakpoints.up('lg')]: {
      display: 'none'
    }
  },
  tools: {
    padding: theme.spacing(1),
    margin: theme.spacing(0, 0.5),
    color: '#262626'
  },
  pipe: {
    fontSize: '1.45rem',
    color: '#d6c4c2',
    margin: theme.spacing(0, 1.5)
  }
}))

function SimpleSnackbar ({ open, close, message }) {
  return (
    <div>
      <Snackbar
        anchorOrigin={{
          vertical: 'bottom',
          horizontal: 'left'
        }}
        open={open}
        autoHideDuration={5000}
        onClose={close}
        message={message}
        action={
          <React.Fragment>
            <IconButton
              size="small"
              aria-label="close"
              color="inherit"
              onClick={close}
            >
              <CloseIcon fontSize="small" />
            </IconButton>
          </React.Fragment>
        }
      />
    </div>
  )
}

SimpleSnackbar.propTypes = {
  open: PropTypes.bool,
  close: PropTypes.func,
  message: PropTypes.string
}

export default function SchematicToolbar ({
  mobileClose,
  gridRef,
  ltiSimResult,
  setLtiSimResult,
  onNewFromTemplate
}) {
  const classes = useStyles()
  const netfile = useSelector((state) => state.netlistReducer)
  const auth = useSelector((state) => state.authReducer)
  const schSave = useSelector((state) => state.saveSchematicReducer)

  const dispatch = useDispatch()
  useEffect(() => {
    dispatch(fetchRole())
  }, [dispatch])
  const [open, setOpen] = React.useState(false)
  const [netlist, genNetlist] = React.useState('')
  const [ltiId, setLtiId] = React.useState('')
  const [ltiUserId, setLtiUserId] = React.useState('')
  const [ltiNonce, setLtiNonce] = React.useState('')
  const [submissionDetails, setSubmissionDetails] = React.useState('')
  const [submit, setSubmit] = React.useState(false)
  const [results, setResults] = React.useState(false)
  const [submitMessage, setSubmitMessage] = React.useState('')
  const [saveId, setSaveId] = React.useState(null)
  const [consumerKey, setConsumerKey] = React.useState('')
  const [anchorEl, setAnchorEl] = React.useState(null)
  const [initalSch, setIntialSch] = React.useState('')
  const [modelSch, setModelSch] = React.useState('')
  const [ltiSimHistory, setLtiSimHistory] = React.useState([])
  const [activeSimResult, setActiveSimResult] = React.useState(null)

  useEffect(() => {
    if (ltiSimResult && ltiId) {
      api
        .get(`simulation/history/lti/${ltiId}`)
        .then((res) => {
          res.data.map((ele, index) => {
            ele.simulation_time = new Date(ele.simulation_time)
            return 0
          })
          setLtiSimHistory(res.data)
          setActiveSimResult(res.data[res.data.length - 1].id)
        })
        .catch((err) => {
          console.error(err)
        })
      setLtiSimResult(false)
    }
    // eslint-disable-next-line
  }, [ltiSimResult]);

  const handleMenuClick = (event) => {
    setAnchorEl(event.currentTarget)
  }

  const handleMenuClose = () => {
    setAnchorEl(null)
  }
  const [shortCircuit, setshortCircuit] = React.useState(false)

  const handleShortClose = (event, reason) => {
    if (reason === 'clickaway') {
      return
    }
    setshortCircuit(false)
  }

  const [shareDialogOpen, setShareDialogOpen] = React.useState(false)

  const hashSplit = window.location.hash.split('?')
  let urlParams = new URLSearchParams('')
  if (hashSplit.length > 1) {
    urlParams = new URLSearchParams(hashSplit[1])
  }
  const currentSaveId = urlParams.get('id')
  const currentVersion = urlParams.get('version') || '1'
  const currentBranch = urlParams.get('branch') || 'main'

  const shareUrl = `${window.location.origin}/eda/#/view/${currentSaveId}/${currentVersion}/${currentBranch}`

  const handleShareClick = () => {
    setShareDialogOpen(true)
  }

  const handleShareClose = () => {
    setShareDialogOpen(false)
  }

  const handleCopyLink = () => {
    try {
      navigator.clipboard.writeText(shareUrl)
      setMessage('Link copied!')
      setSnacOpen(true)
    } catch (err) {
      setMessage('Failed to copy link.')
      setSnacOpen(true)
    }
  }

  const handleMakePublic = () => {
    const token = auth.token || localStorage.getItem('esim_token')
    const headers = token ? { Authorization: `Token ${token}` } : {}
    api.patch(`save/share/${currentSaveId}/${currentVersion}/${currentBranch}/`, { shared: true }, { headers })
      .then(() => {
        setMessage('Circuit is now public!')
        setSnacOpen(true)
      })
      .catch((err) => {
        setMessage('Login required to share circuits.')
        setSnacOpen(true)
      })
  }

  const handleSave = (version, newSave, save_id) => {
    if (!newSave) {
      const hashIndex = window.location.href.indexOf('#')
      const searchString = hashIndex !== -1 
        ? window.location.href.slice(hashIndex).split('?')[1] 
        : window.location.href.split('?')[1]
      const query = searchString ? queryString.parse(searchString) : {}
      const id = query.id || ''
      const branch = query.branch ? decodeURI(query.branch) : 'master'
      window.location = `#/editor?id=${id}&version=${version}&branch=${branch}`
      window.location.reload()
    } else {
      window.location =
        '#/editor?id=' + save_id + '&version=' + version + '&branch=master'
      window.location.reload()
    }
  }

  const handleSaveForLTI = (version, newSave, save_id) => {
    setSaveId(save_id)
  }

  const handleChangeSim = (e) => {
    if (e.target.value === null) {
      setActiveSimResult(null)
    } else {
      setActiveSimResult(e.target.value)
    }
    setAnchorEl(null)
  }

  const handleClickOpen = () => {
    const compNetlist = GenerateNetList()
    if (!compNetlist) return
    let printToPlotControlBlock = ''
    const ctrlblk = netfile.controlBlock.split('\n')
    for (let line = 0; line < ctrlblk.length; line++) {
      if (ctrlblk[line].includes('print')) {
        printToPlotControlBlock += 'plot '
        let cleanCode = ctrlblk[line].split('print ')[1]
        cleanCode = cleanCode.split('>')[0]
        printToPlotControlBlock += cleanCode + '\n'
      } else {
        printToPlotControlBlock += ctrlblk[line] + '\n'
      }
    }
    const netlist =
      netfile.title +
      '\n\n' +
      compNetlist.models +
      '\n' +
      compNetlist.main +
      '\n' +
      netfile.controlLine +
      '\n' +
      printToPlotControlBlock +
      '\n'

    const checkNetlist = (netlist) => {
      netlist = netlist.split('\n')
      for (let line = 0; line < netlist.length; line++) {
        const splitLine = netlist[line].split(' ')
        if (splitLine[1] === splitLine[2] && splitLine.length >= 2) {
          setshortCircuit(true)
          return
        }
      }
      setshortCircuit(false)
    }

    checkNetlist(compNetlist.main)
    genNetlist(netlist)
    setOpen(true)
  }

  useEffect(() => {
    var url = queryString.parse(window.location.href.split('editor')[1])
    setLtiId(url.lti_id)
    setLtiNonce(url.lti_nonce)
    setLtiUserId(url.lti_user_id || null)
    setConsumerKey(url.consumer_key)
  }, [])

  useEffect(() => {
    // Only the owner's schematic menu needs the assignment configuration.
    if (consumerKey && !ltiNonce && currentSaveId && auth.token) {
      api
        .get(`lti/exist/${currentSaveId}/`, { headers: { Authorization: `Token ${auth.token}` } })
        .then((res) => {
          setIntialSch(res.data.initial_schematic)
          setModelSch(res.data.model_schematic)
        })
        .catch((err) => console.error(err))
    }
  }, [consumerKey, ltiNonce, currentSaveId, auth.token])

  useEffect(() => {
    if (saveId !== null) {
      const body = {
        schematic: saveId,
        ltisession: {
          id: ltiId,
          user_id: ltiUserId,
          oauth_nonce: ltiNonce
        },
        student_simulation: activeSimResult
      }
      const headers = auth.token ? { Authorization: `Token ${auth.token}` } : {}
      api
        .post('lti/submit/', body, { headers })
        .then((res) => {
          setSubmissionDetails(res.data)
          setResults(true)
          setSubmit(true)
          setSubmitMessage(res.data.message)
        })
        .catch((err) => {
          console.error(err)
          setSubmit(true)
          // 409: the server explains why the work cannot be graded yet
          setSubmitMessage(err.response && err.response.status === 409
            ? requestError(err)
            : 'There was an error while submitting. Please try again later!'
          )
        })
    }
    // eslint-disable-next-line
  }, [saveId]);

  const onSubmission = () => {
    var xml = Save()
    dispatch(setSchXmlData(xml))
    var title = schSave.title
    var description = schSave.description
    exportImage('PNG').then((res) => {
      dispatch(
        saveSchematic(
          title,
          description,
          xml,
          res,
          false,
          null,
          handleSaveForLTI,
          true
        )
      )
    })
  }

  const handleSubmitClose = () => {
    setSubmit(false)
  }

  const handleClose = () => {
    setOpen(false)
  }

  const [helpOpen, setHelpOpen] = React.useState(false)

  const handleHelpOpen = () => {
    setHelpOpen(true)
  }

  const handleHelpClose = () => {
    setHelpOpen(false)
  }

  const handleDeleteComp = () => {
    DeleteComp()
    dispatch(closeCompProperties())
  }

  const [snacOpen, setSnacOpen] = React.useState(false)
  const [message, setMessage] = React.useState('')

  const handleSnacClick = () => {
    setSnacOpen(true)
  }

  const handleSnacClose = (event, reason) => {
    if (reason === 'clickaway') {
      return
    }
    setSnacOpen(false)
  }

  const handleMenuOnClick = (schematic) => {
    const query = queryString.stringify({ id: schematic.save_id, version: schematic.version, branch: schematic.branch, consumer_key: consumerKey })
    window.location.href = `/eda/#/editor?${query}`
    window.location.reload()
  }

  async function exportImage (type) {
    // Fix A: null guard — if the mxGraph container SVG or gridRef is not ready, bail out gracefully
    const rawSvg = document.querySelector('#divGrid > svg')
    if (!rawSvg || !gridRef || !gridRef.current) {
      console.warn('[exportImage] Grid container or SVG not available — skipping thumbnail export.')
      return null
    }
    try {
      const svg = rawSvg.cloneNode(true)
      svg.removeAttribute('style')
      svg.setAttribute('width', gridRef.current.scrollWidth)
      svg.setAttribute('height', gridRef.current.scrollHeight)
      const canvas = document.createElement('canvas')
      canvas.width = gridRef.current.scrollWidth
      canvas.height = gridRef.current.scrollHeight
      canvas.style.width = canvas.width + 'px'
      canvas.style.height = canvas.height + 'px'
      const images = svg.getElementsByTagName('image')
      for (const image of images) {
        const href = image.getAttribute('xlink:href') || image.getAttribute('href')
        if (!href) continue
        if (href.startsWith('data:')) {
          image.removeAttribute('xlink:href')
          image.setAttribute('href', href)
          continue
        }
        try {
          const data = await fetch(href).then((v) => v.text())
          image.removeAttribute('xlink:href')
          image.setAttribute(
            'href',
            'data:image/svg+xml;base64,' + window.btoa(unescape(encodeURIComponent(data)))
          )
        } catch (e) {
          console.warn('Failed to fetch/encode image element:', href, e)
        }
      }
      const ctx = canvas.getContext('2d')
      ctx.mozImageSmoothingEnabled = true
      ctx.webkitImageSmoothingEnabled = true
      ctx.msImageSmoothingEnabled = true
      ctx.imageSmoothingEnabled = true
      const pixelRatio = window.devicePixelRatio || 1
      ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0)

      return new Promise((resolve) => {
        if (type === 'SVG') {
          try {
            const svgdata = new XMLSerializer().serializeToString(svg)
            resolve('<?xml version="1.0" encoding="UTF-8"?>' + svgdata)
          } catch (err) {
            resolve('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=')
          }
          return
        }
        try {
          const v = Canvg.fromString(ctx, svg.outerHTML)
          v.render().then(() => {
            try {
              let image = ''
              if (type === 'JPG') {
                const imgdata = ctx.getImageData(0, 0, canvas.width, canvas.height)
                for (let i = 0; i < imgdata.data.length; i += 4) {
                  if (imgdata.data[i + 3] === 0) {
                    imgdata.data[i] = 255
                    imgdata.data[i + 1] = 255
                    imgdata.data[i + 2] = 255
                    imgdata.data[i + 3] = 255
                  }
                }
                ctx.putImageData(imgdata, 0, 0)
                image = canvas.toDataURL('image/jpeg', 1.0)
              } else {
                if (type === 'PNG') {
                  image = canvas.toDataURL('image/png')
                }
              }
              resolve(image)
            } catch (innerErr) {
              console.error('Inner Canvg render error:', innerErr)
              resolve('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=')
            }
          }).catch((renderErr) => {
            console.error('Canvg render promise rejected:', renderErr)
            resolve('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=')
          })
        } catch (err) {
          console.error('Canvg initialization error:', err)
          resolve('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=')
        }
      })
    } catch (err) {
      console.error('Global exportImage error:', err)
      return Promise.resolve('data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=')
    }
  }

  function downloadImage (data, type) {
    const evt = new MouseEvent('click', {
      view: window,
      bubbles: false,
      cancelable: true
    })
    const a = document.createElement('a')
    const ext = type === 'PNG' ? '.png' : '.jpg'
    a.setAttribute('download', schSave.title + '_eSim_on_cloud' + ext)
    a.setAttribute('href', data)
    a.setAttribute('target', '_blank')
    a.dispatchEvent(evt)
  }

  // Download text-based file (SVG, SPICE netlist, etc.)
  function downloadText (data, options, ext = '.svg') {
    const blob = new Blob(data, options)
    const evt = new MouseEvent('click', {
      view: window,
      bubbles: false,
      cancelable: true
    })
    const a = document.createElement('a')
    a.setAttribute('download', schSave.title + '_eSim_on_cloud' + ext)
    a.href = URL.createObjectURL(blob)
    a.target = '_blank'
    a.setAttribute('target', '_blank')
    a.dispatchEvent(evt)
  }

  const [imgopen, setImgOpen] = React.useState(false)

  const handleImgClickOpen = () => {
    setImgOpen(true)
  }

  const handleImgClose = (value) => {
    setImgOpen(false)
    if (value === 'SVG') {
      exportImage('SVG').then((v) => {
        downloadText([v], {
          type: 'data:image/svg+xml;charset=utf-8;'
        })
      })
    } else if (value === 'PNG') {
      exportImage('PNG').then((v) => {
        downloadImage(v, 'PNG')
      })
    } else if (value === 'JPG') {
      exportImage('JPG').then((v) => {
        downloadImage(v, 'JPG')
      })
    } else if (value === 'SPICE') {
      let compNetlist
      try {
        compNetlist = GenerateNetList()
      } catch (e) {
        alert('Failed to generate netlist: ' + e.message)
        return
      }
      if (!compNetlist) return

      let printToPlotControlBlock = ''
      const ctrlblk = (netfile && netfile.controlBlock ? netfile.controlBlock : '').split('\n')
      for (let line = 0; line < ctrlblk.length; line++) {
        if (ctrlblk[line].includes('print')) {
          printToPlotControlBlock += 'plot '
          let cleanCode = ctrlblk[line].split('print ')[1]
          cleanCode = cleanCode.split('>')[0]
          printToPlotControlBlock += cleanCode + '\n'
        } else {
          printToPlotControlBlock += ctrlblk[line] + '\n'
        }
      }
      const netlist =
        ((netfile && netfile.title) || 'Untitled') + '\n\n' +
        (compNetlist.models || '') + '\n' +
        (compNetlist.main || '') + '\n' +
        ((netfile && netfile.controlLine) || '') + '\n' +
        printToPlotControlBlock + '\n'

      downloadText([netlist], { type: 'text/plain;charset=utf-8;' }, '.cir')
    } else if (value === 'PDF') {
      // Generate PDF report (schematic + SPICE netlist)
      exportImage('SVG').then((svgData) => {
        if (!svgData) throw new Error('schematic canvas not ready')
        const { jsPDF: JsPDF } = window.jspdf
        const doc = new JsPDF({ orientation: 'landscape', unit: 'pt', format: 'a4' })
        const pageWidth = doc.internal.pageSize.getWidth()
        const pageHeight = doc.internal.pageSize.getHeight()

        // Header
        doc.setFontSize(18)
        doc.setFont('helvetica', 'bold')
        const title = (netfile && netfile.title) || 'Untitled Circuit'
        doc.text(title, 40, 40)

        doc.setFontSize(10)
        doc.setFont('helvetica', 'normal')
        doc.setTextColor(100)
        const now = new Date().toLocaleString()
        doc.text('Generated by eSim-Cloud   |   ' + now, 40, 58)
        doc.setTextColor(0)

        // Divider line
        doc.setDrawColor(200)
        doc.line(40, 68, pageWidth - 40, 68)

        // Schematic image (SVG converted to image via canvas)
        doc.setFontSize(12)
        doc.setFont('helvetica', 'bold')
        doc.text('Schematic', 40, 90)

        // Convert SVG string to data URL
        const svgBlob = new Blob([svgData], { type: 'image/svg+xml' })
        const svgUrl = URL.createObjectURL(svgBlob)
        const img = new Image()
        img.onload = () => {
          const canvas = document.createElement('canvas')
          canvas.width = 1200
          canvas.height = 700
          const ctx = canvas.getContext('2d')
          ctx.fillStyle = '#ffffff'
          ctx.fillRect(0, 0, canvas.width, canvas.height)
          ctx.drawImage(img, 0, 0, canvas.width, canvas.height)
          const pngData = canvas.toDataURL('image/png')

          const imgWidth = pageWidth - 80
          const imgHeight = 350
          doc.addImage(pngData, 'PNG', 40, 100, imgWidth, imgHeight)

          // Netlist section on next page
          doc.addPage()
          doc.setFontSize(14)
          doc.setFont('helvetica', 'bold')
          doc.text('SPICE Netlist', 40, 40)

          doc.setDrawColor(200)
          doc.line(40, 50, pageWidth - 40, 50)

          // Build netlist text (same logic as SPICE export)
          let compNetlist
          try {
            compNetlist = GenerateNetList()
          } catch (e) {
            compNetlist = { models: '', main: '' }
          }
          if (!compNetlist) compNetlist = { models: '', main: '' }

          let printToPlotControlBlock = ''
          const ctrlblk = (netfile && netfile.controlBlock ? netfile.controlBlock : '').split('\n')
          for (let line = 0; line < ctrlblk.length; line++) {
            if (ctrlblk[line].includes('print')) {
              printToPlotControlBlock += 'plot '
              let cleanCode = ctrlblk[line].split('print ')[1]
              cleanCode = cleanCode.split('>')[0]
              printToPlotControlBlock += cleanCode + '\n'
            } else {
              printToPlotControlBlock += ctrlblk[line] + '\n'
            }
          }
          const netlist =
            title + '\n\n' +
            (compNetlist.models || '') + '\n' +
            (compNetlist.main || '') + '\n' +
            ((netfile && netfile.controlLine) || '') + '\n' +
            printToPlotControlBlock + '\n'

          doc.setFontSize(9)
          doc.setFont('courier', 'normal')
          const netlistLines = doc.splitTextToSize(netlist, pageWidth - 80)
          doc.text(netlistLines, 40, 70)

          // Footer on each page
          const totalPages = doc.internal.getNumberOfPages()
          for (let p = 1; p <= totalPages; p++) {
            doc.setPage(p)
            doc.setFontSize(8)
            doc.setFont('helvetica', 'normal')
            doc.setTextColor(150)
            doc.text('eSim-Cloud   |   Page ' + p + ' of ' + totalPages, pageWidth - 40, pageHeight - 20, { align: 'right' })
            doc.setTextColor(0)
          }

          doc.save(title + '_eSim_on_cloud.pdf')
          URL.revokeObjectURL(svgUrl)
        }
        img.src = svgUrl
      }).catch((e) => {
        console.error('PDF export error:', e)
        alert('Failed to generate PDF: ' + e.message)
      })
    } else if (value === 'LTSPICE') {
      // Generate LTspice .asc file
      try {
        const ascText = generateLTspiceAsc(schematicStore.getState())
        downloadText([ascText], { type: 'text/plain;charset=utf-8;' }, '.asc')
      } catch (e) {
        console.error('LTspice export error:', e)
        alert('Failed to generate LTspice file: ' + e.message)
      }
    }
  }

  const handleSchSave = () => {
    if (auth.isAuthenticated !== true) {
      setMessage('You are not Logged In')
      handleSnacClick()
    } else {
      const xml = Save()
      dispatch(setSchXmlData(xml))
      const title = schSave.title
      const description = schSave.description
      // Fix B: wrap exportImage in try-catch so a thumbnail failure never blocks the save
      // Fix C: no backdrop/dialog was opened before, so no overlay to clean up here
      exportImage('PNG')
        .then((res) => {
          // res may be null if the grid wasn't ready — that is fine, save proceeds
          dispatch(
            saveSchematic(title, description, xml, res, false, null, handleSave)
          )
          setMessage('Saved Successfully')
          handleSnacClick()
        })
        .catch((err) => {
          console.warn('[handleSchSave] Thumbnail export failed, saving without image:', err)
          // Fix B: save the circuit data even when thumbnail export throws
          dispatch(
            saveSchematic(title, description, xml, null, false, null, handleSave)
          )
          setMessage('Saved (thumbnail skipped)')
          handleSnacClick()
        })
    }
  }

  const handleGalSave = () => {
    if (auth.isAuthenticated !== true) {
      setMessage('You are not Logged In')
      handleSnacClick()
    } else {
      const xml = Save()
      dispatch(setSchXmlData(xml))
      const title = schSave.title
      const description = schSave.description
      exportImage('PNG').then((res) => {
        dispatch(saveToGallery(title, description, xml, res))
      })
      setMessage('Saved To Gallery Successfully')
      handleSnacClick()
    }
  }

  const handleLocalSchSave = () => {
    const saveLocalData = {}
    saveLocalData.data_dump = Save()
    saveLocalData.title = schSave.title
    saveLocalData.description = schSave.description
    const json = JSON.stringify(saveLocalData)
    const blob = new Blob([json], { type: 'octet/stream' })
    const evt = new MouseEvent('click', {
      view: window,
      bubbles: false,
      cancelable: true
    })
    const a = document.createElement('a')
    a.setAttribute('download', schSave.title + '_eSim_on_cloud.json')
    a.href = URL.createObjectURL(blob)
    a.target = '_blank'
    a.setAttribute('target', '_blank')
    a.dispatchEvent(evt)
  }

  const handleLocalSchOpen = () => {
    let obj = {}
    const fileSelector = document.createElement('input')
    fileSelector.setAttribute('type', 'file')
    fileSelector.setAttribute('accept', 'application/JSON')
    fileSelector.click()
    fileSelector.addEventListener('change', function (event) {
      const reader = new FileReader()
      const filename = event.target.files[0].name
      if (filename.slice(filename.length - 4) === 'json') {
        reader.onload = onReaderLoad
        reader.readAsText(event.target.files[0])
      } else {
        setMessage('Unsupported file type error ! Select valid file.')
        handleSnacClick()
      }
    })
    const onReaderLoad = function (event) {
      obj = JSON.parse(event.target.result)
      if (
        obj.data_dump === undefined ||
        obj.title === undefined ||
        obj.description === undefined
      ) {
        setMessage('Unsupported file error !')
        handleSnacClick()
      } else {
        dispatch(openLocalSch(obj))
      }
    }
  }

  const handleKicadFileUpload = () => {
    const fileSelector = document.createElement('input')
    fileSelector.setAttribute('type', 'file')
    // Legacy .sch may bring its -cache.lib along for exact pins/placeholders
    fileSelector.setAttribute('accept', '.sch,.kicad_sch,.lib')
    fileSelector.setAttribute('multiple', 'multiple')
    fileSelector.click()
    fileSelector.addEventListener('change', async function (event) {
      const files = [...event.target.files]
      const readText = (f) => new Promise((resolve, reject) => {
        const r = new FileReader()
        r.onload = (e) => resolve(e.target.result)
        r.onerror = reject
        r.readAsText(f)
      })
      const schV6 = files.find((f) => f.name.endsWith('.kicad_sch'))
      const schLegacy = files.find((f) => f.name.endsWith('.sch'))
      const cacheLib = files.find((f) => f.name.endsWith('.lib'))
      try {
        let summary = null
        if (schV6) {
          summary = await importKicadSchFile(await readText(schV6))
        } else if (schLegacy) {
          summary = await importSCHFile(
            await readText(schLegacy),
            cacheLib ? await readText(cacheLib) : undefined
          )
        } else {
          return
        }
        let msg = `Imported ${summary.placed} components, ${summary.wired} wires (${summary.nets} nets).`
        if (summary.placeholders && summary.placeholders.length) {
          msg += ` Placeholders (not in library): ${summary.placeholders.join(', ')}.`
        }
        if (summary.skipped.length) {
          msg += ` Skipped: ${summary.skipped.join(', ')}.`
          if (schLegacy && !cacheLib) {
            msg += ' Tip: select the project\'s -cache.lib together with the .sch to import these as placeholders.'
          }
        }
        setMessage(msg)
      } catch (err) {
        console.error('KiCad import failed', err)
        setMessage('Could not import KiCad schematic: ' + err.message)
      }
      handleSnacClick()
    })
  }

  const [schOpen, setSchOpen] = React.useState(false)

  const handleSchDialOpen = () => {
    setSchOpen(true)
  }

  const handleSchDialClose = () => {
    setSchOpen(false)
  }

  const [libsOpen, setlibsOpen] = React.useState(false)

  const handleLibOpen = () => {
    setlibsOpen(true)
  }

  const handleLibClose = () => {
    setlibsOpen(false)
  }

  useEffect(() => {
    function shrtcts (event) {
      if (event.ctrlKey && event.keyCode === 83) {
        event.preventDefault()
        handleSchSave()
      }
      if (event.ctrlKey && event.keyCode === 80) {
        event.preventDefault()
        PrintPreview()
      }
      if (event.ctrlKey && event.keyCode === 79) {
        event.preventDefault()
        handleSchDialOpen()
      }
      if (event.ctrlKey && event.keyCode === 69) {
        event.preventDefault()
        if (event.shiftKey) {
          handleImgClickOpen()
        } else {
          handleLocalSchSave()
        }
      }
      // Copy - Ctrl + C
      if (event.ctrlKey && event.keyCode === 67) {
        console.log('[shortcut] Ctrl+C detected')
        event.preventDefault()
        CopyComponents()
      }
      // Paste - Ctrl + V
      if (event.ctrlKey && event.keyCode === 86) {
        console.log('[shortcut] Ctrl+V detected')
        event.preventDefault()
        PasteComponents()
      }
      // Select All - Ctrl + A
      if (event.ctrlKey && event.keyCode === 65) {
        event.preventDefault()
        SelectAll()
      }
    }

    window.addEventListener('keydown', shrtcts)

    return () => {
      window.removeEventListener('keydown', shrtcts)
    }
    // eslint-disable-next-line
  }, []);

  return (
    <>
      <SimpleSnackbar
        message={'Possible short-circuit detected. Please recheck'}
        open={shortCircuit}
        close={handleShortClose}
      />

      {(!ltiId || !ltiNonce) && <Tooltip title="New">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          target="_blank"
          component={RouterLink}
          to="/editor"
        >
          <CreateNewFolderOutlinedIcon fontSize="small" />
        </IconButton>
      </Tooltip>}
      {(!ltiId || !ltiNonce) && <Tooltip title="New from Template">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={() => {
            try {
              const graph = gridRef && gridRef.current && gridRef.current.graph
              const count = graph
                ? graph.getModel().getChildCount(graph.getDefaultParent())
                : 0
              console.log('[NewFromTemplate] canvas child count:', graph ? count : 'NO GRAPH')
              if (count > 2) {
                if (window.confirm('You have unsaved changes. Starting a new template will clear the canvas. Continue?')) {
                  if (onNewFromTemplate) onNewFromTemplate()
                }
              } else {
                if (onNewFromTemplate) onNewFromTemplate()
              }
            } catch (err) {
              console.warn('[NewFromTemplate] graph access error, proceeding without confirm:', err)
              if (onNewFromTemplate) onNewFromTemplate()
            }
          }}
        >
          <LayersIcon fontSize="small" />
        </IconButton>
      </Tooltip>}
      {(!ltiId || !ltiNonce) && <Tooltip title="Open (Ctrl + O)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={handleSchDialOpen}
        >
          <OpenInBrowserIcon fontSize="small" />
        </IconButton>
      </Tooltip>}
      {(!ltiId || !ltiNonce) && <Tooltip title="Import LTspice / PSpice & Simulate">
        <IconButton component="label">
          <PublishIcon />
          <input
            type="file"
            accept=".cir,.net,.asc"
            hidden
            onChange={async (e) => {
              const file = e.target.files[0]
              if (!file) return
              e.target.value = ''
              try {
                const importForm = new FormData()
                importForm.append('file', file)
                const importRes = await fetch('/api/save/import-spice', { method: 'POST', body: importForm })
                const importData = await importRes.json()
                if (importData.status !== 'ok' || !importData.netlist) {
                  window.alert('Import failed: ' + ((importData.errors || []).join(', ') || 'unknown error'))
                  return
                }
                console.log('Converted ngspice netlist:\n' + importData.netlist)

                const blob = new Blob([importData.netlist], { type: 'text/plain' })
                const netlistFile = new File([blob], 'imported.cir', { type: 'text/plain' })
                const simForm = new FormData()
                simForm.append('file', netlistFile)
                const token = localStorage.getItem('esim_token')
                const headers = {}
                if (token) headers.Authorization = 'Token ' + token
                const simRes = await fetch('/api/simulation/upload', { method: 'POST', body: simForm, headers })
                const simData = await simRes.json()
                const taskId = simData.details && simData.details.task_id
                if (!taskId) {
                  window.alert('Simulation could not start. Check console.')
                  console.log('sim upload response:', simData)
                  return
                }

                let tries = 0
                while (tries < 30) {
                  const statusRes = await fetch('/api/simulation/status/' + taskId, { headers })
                  const statusData = await statusRes.json()
                  if (statusData.state === 'PROGRESS' || statusData.state === 'PENDING') {
                    await new Promise(function (r) { setTimeout(r, 1000) })
                    tries++
                    continue
                  }
                  const details = statusData.details || {}
                  const rawText = typeof details === 'string'
                    ? details
                    : (details.fail || details.data || JSON.stringify(details))
                  const rowsMatch = String(rawText).match(/No\.\s*of\s*Data\s*Rows\s*:\s*(\d+)/i)
                  const dataRows = rowsMatch ? parseInt(rowsMatch[1], 10) : 0
                  const hasData = (details.data && details.data.length) || dataRows > 0
                  console.log('Simulation result:', details)
                  if (hasData) {
                    const n = dataRows || (details.data ? details.data.length : 0)
                    window.alert('Imported "' + importData.filename + '", converted, and simulated successfully! Got ' + n + ' data points. See console for the waveform data.')
                  } else {
                    window.alert('Imported and converted OK, but ngspice did not return data. Check console.')
                  }
                  return
                }
                window.alert('Simulation timed out. Check console.')
              } catch (err) {
                console.error('Import + simulate failed:', err)
                window.alert('Something went wrong. Check console.')
              }
            }}
          />
        </IconButton>
      </Tooltip>}
      {(!ltiId || !ltiNonce) && <OpenSchDialog
        open={schOpen}
        close={handleSchDialClose}
        openLocal={handleLocalSchOpen}
        openKicad={handleKicadFileUpload}
      />}
      {(!ltiId || !ltiNonce) && <Tooltip title="Save (Ctrl + S)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={handleSchSave}
        >
          <SaveOutlinedIcon fontSize="small" />
        </IconButton>
      </Tooltip>}
      {(!ltiId || !ltiNonce) && <Tooltip title="Share Circuit">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={handleShareClick}
        >
          <ShareIcon fontSize="small" />
        </IconButton>
      </Tooltip>}
      {shareDialogOpen && (
        <Dialog open={shareDialogOpen} onClose={handleShareClose} aria-labelledby="share-dialog-title">
          <DialogTitle id="share-dialog-title">Share Circuit</DialogTitle>
          <DialogContent>
            {!currentSaveId ? (
              <Alert severity="info">Save your circuit first before sharing.</Alert>
            ) : (
              <>
                <Alert severity="warning" style={{ marginBottom: '16px' }}>
                  This link will only work if you have saved and shared this circuit.
                </Alert>
                <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                  <TextField 
                    readOnly 
                    fullWidth 
                    value={shareUrl} 
                    variant="outlined" 
                    size="small" 
                  />
                  <Button variant="contained" color="primary" onClick={handleCopyLink} style={{ whiteSpace: 'nowrap' }}>
                    Copy Link
                  </Button>
                </div>
              </>
            )}
          </DialogContent>
          <DialogActions>
            <Button onClick={handleMakePublic} disabled={!currentSaveId} color="primary">Make Public</Button>
            <Button onClick={handleShareClose} color="default">Close</Button>
          </DialogActions>
        </Dialog>
      )}
      {message && (
        <SimpleSnackbar
          open={snacOpen}
          close={handleSnacClose}
          message={message}
        />
      )}
      {ltiId && ltiNonce && ltiSimHistory && (
        <div>
          <FormControl
            size="small"
            style={{ marginLeft: '1%', paddingBottom: '1%' }}
            className={classes.formControl}
          >
            <InputLabel htmlFor="outlined-age-native-simple">
              See simulations
            </InputLabel>
            <Select
              labelId="demo-simple-select-placeholder-label-label"
              id="demo-simple-select-placeholder-label"
              value={activeSimResult}
              style={{ minWidth: '300px' }}
              onChange={handleChangeSim}
              label="Simulations"
              className={classes.selectEmpty}
            >
              {ltiSimHistory.map((sim) => {
                return (
                  <MenuItem key={sim.id} value={sim.id}>
                    {sim.simulation_type} at{' '}
                    {sim.simulation_time.toLocaleString()}
                  </MenuItem>
                )
              })}
            </Select>
          </FormControl>
        </div>
      )}
      {ltiId && ltiNonce &&
        activeSimResult && (
        <Tooltip title="Submit">
          <Button
            size="small"
            variant="outlined"
            color="primary"
            className={classes.button}
            endIcon={<Icon>send</Icon>}
            onClick={onSubmission}
          >
          Submit
          </Button>
        </Tooltip>
      )}
      <span className={classes.pipe}>|</span>
      {(!ltiId || !ltiNonce) && <Tooltip title="Export (Ctrl + E)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={handleLocalSchSave}
        >
          <SystemUpdateAltOutlinedIcon fontSize="small" />
        </IconButton>
      </Tooltip>}
      {(!ltiId || !ltiNonce) && <Tooltip title="Image Export (Ctrl + Shift + E)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={handleImgClickOpen}
        >
          <ImageOutlinedIcon fontSize="small" />
        </IconButton>
      </Tooltip>}
      {(!ltiId || !ltiNonce) && <ImageExportDialog open={imgopen} onClose={handleImgClose} />}
      {(!ltiId || !ltiNonce) && <Tooltip title="Print Preview (Ctrl + P)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={PrintPreview}
        >
          <PrintOutlinedIcon fontSize="small" />
        </IconButton>
      </Tooltip>}
      {(!ltiId || !ltiNonce) && <span className={classes.pipe}>|</span>}

      <Tooltip title="Simulate">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={() => {
            dispatch(toggleSimulate())
          }}
        >
          <PlayCircleOutlineIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <Tooltip title="Generate Netlist">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={handleClickOpen}
        >
          <BorderClearIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <NetlistModal open={open} close={handleClose} netlist={netlist} />
      <Tooltip title="ERC Check">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={ErcCheck}
        >
          <BugReportOutlinedIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <Tooltip title="Select Libraries">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={handleLibOpen}
        >
          <LibraryAddRoundedIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <SelectLibrariesModal open={libsOpen} close={handleLibClose} />
      <span className={classes.pipe}>|</span>

      <Tooltip title="Undo (Ctrl + Z)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={Undo}
        >
          <UndoIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <Tooltip title="Redo (Ctrl + Shift + Z)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={Redo}
        >
          <RedoIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <Tooltip title="Rotate AntiClockWise (Alt + Left Arrow)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={RotateACW}
        >
          <RotateLeft fontSize="small" />
        </IconButton>
      </Tooltip>
      <Tooltip title="Rotate ClockWise (Ctrl + R / Alt + Right Arrow)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={Rotate}
        >
          <RotateRightIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <span className={classes.pipe}>|</span>

      <Tooltip title="Zoom In (Ctrl + +)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={ZoomIn}
        >
          <ZoomInIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <Tooltip title="Zoom Out (Ctrl + -)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={ZoomOut}
        >
          <ZoomOutIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <Tooltip title="Default Size (Ctrl + Y)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={ZoomAct}
        >
          <SettingsOverscanIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <span className={classes.pipe}>|</span>

      <Tooltip title="Delete (Del)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={handleDeleteComp}
        >
          <DeleteIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <Tooltip title="Clear All (Shift + Del)">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={ClearGrid}
        >
          <ClearAllIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <Tooltip title="Help">
        <IconButton
          color="inherit"
          className={classes.tools}
          size="small"
          onClick={handleHelpOpen}
        >
          <HelpOutlineIcon fontSize="small" />
        </IconButton>
      </Tooltip>
      <HelpScreen open={helpOpen} close={handleHelpClose} />
      <span className={classes.pipe}>|</span>

      {consumerKey && auth.token && modelSch && initalSch && (
        <>
          <Button
            size="small"
            color="primary"
            aria-controls="simple-menu"
            aria-haspopup="true"
            onClick={handleMenuClick}
          >
            See schematics
          </Button>
          <Menu
            id="simple-menu"
            anchorEl={anchorEl}
            keepMounted
            open={Boolean(anchorEl)}
            onClose={handleMenuClose}
          >
            <MenuItem onClick={() => handleMenuOnClick(modelSch)}>
              Model Schematic
            </MenuItem>
            <MenuItem onClick={() => handleMenuOnClick(initalSch)}>
              Student Schematic{' '}
            </MenuItem>
          </Menu>
        </>
      )}

      <SubmitResults show={results} setResults={setResults} results={submissionDetails} />
      <IconButton
        color="inherit"
        aria-label="open drawer"
        edge="end"
        size="small"
        onClick={mobileClose}
        className={classes.menuButton}
      >
        <AddBoxOutlinedIcon fontSize="small" />
      </IconButton>
      {!ltiId && <CreateProject />}

      <Snackbar
        anchorOrigin={{
          vertical: 'bottom',
          horizontal: 'left'
        }}
        open={submit}
        autoHideDuration={2000}
        onClose={handleSubmitClose}
        message={submitMessage}
        action={
          <>
            <IconButton
              size="small"
              aria-label="close"
              color="inherit"
              onClick={handleSubmitClose}
            >
              <CloseIcon fontSize="small" />
            </IconButton>
          </>
        }
      />
      {auth.roles && auth.roles.is_esim_staff && (
        <Tooltip title="Add to Gallery">
          <IconButton
            color="inherit"
            className={classes.tools}
            size="small"
            onClick={handleGalSave}
          >
            <AddPhotoAlternateIcon fontSize="medium" />
          </IconButton>
        </Tooltip>
      )}
    </>
  )
}

SchematicToolbar.propTypes = {
  mobileClose: PropTypes.func,
  gridRef: PropTypes.object.isRequired,
  ltiSimResult: PropTypes.string,
  setLtiSimResult: PropTypes.string
}