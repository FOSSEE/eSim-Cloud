// Device categories, sub-types, and starter parameters matching eSim Desktop Model Editor.
// Keeps DEVICE_TYPES and DEVICE_PARAMS exported for backward compatibility.

export const DEVICE_CATEGORIES = [
  {
    id: 'Diode',
    label: 'Diode',
    subTypes: [{ id: 'Diode', label: 'Diode', spiceType: 'D' }]
  },
  {
    id: 'BJT',
    label: 'BJT',
    subTypes: [
      { id: 'NPN', label: 'NPN', spiceType: 'NPN' },
      { id: 'PNP', label: 'PNP', spiceType: 'PNP' }
    ]
  },
  {
    id: 'MOS',
    label: 'MOS',
    subTypes: [
      { id: 'NMOS_5U', label: 'NMOS (Level-1 5um)', spiceType: 'NMOS' },
      { id: 'NMOS_05U', label: 'NMOS (Level-3 0.5um)', spiceType: 'NMOS' },
      { id: 'NMOS_180N', label: 'NMOS (Level-8 180nm)', spiceType: 'NMOS' },
      { id: 'PMOS_5U', label: 'PMOS (Level-1 5um)', spiceType: 'PMOS' },
      { id: 'PMOS_05U', label: 'PMOS (Level-3 0.5um)', spiceType: 'PMOS' },
      { id: 'PMOS_180N', label: 'PMOS (Level-8 180nm)', spiceType: 'PMOS' }
    ]
  },
  {
    id: 'JFET',
    label: 'JFET',
    subTypes: [
      { id: 'NJF', label: 'N-JFET', spiceType: 'NJF' },
      { id: 'PJF', label: 'P-JFET', spiceType: 'PJF' }
    ]
  },
  {
    id: 'IGBT',
    label: 'IGBT',
    subTypes: [
      { id: 'NIGBT', label: 'N-IGBT', spiceType: 'NIGBT' },
      { id: 'PIGBT', label: 'P-IGBT', spiceType: 'PIGBT' }
    ]
  },
  {
    id: 'Magnetic Core',
    label: 'Magnetic Core',
    subTypes: [{ id: 'CORE', label: 'Magnetic Core', spiceType: 'CORE' }]
  }
]

// Default parameter rows per sub-type (from eSim 2.6 Desktop Templates).
export const SUBTYPE_DEFAULT_ROWS = {
  Diode: [
    { key: 'IS', value: '2.495E-09' },
    { key: 'RS', value: '4.755E-01' },
    { key: 'N', value: '1.679E+00' },
    { key: 'TT', value: '3.030E-09' },
    { key: 'CJO', value: '1.700E-12' },
    { key: 'M', value: '1.959E-01' },
    { key: 'VJ', value: '1' },
    { key: 'BV', value: '1.000E+02' },
    { key: 'IBV', value: '1.000E-04' }
  ],
  NPN: [
    { key: 'IS', value: '14.34f' },
    { key: 'BF', value: '400' },
    { key: 'BR', value: '6.092' },
    { key: 'VAF', value: '74.03' },
    { key: 'NE', value: '1.307' },
    { key: 'ISE', value: '14.34f' },
    { key: 'IKF', value: '0.2847' },
    { key: 'XTI', value: '3' },
    { key: 'EG', value: '1.11' },
    { key: 'XTB', value: '1.5' }
  ],
  PNP: [
    { key: 'IS', value: '650.6E-18' },
    { key: 'BF', value: '231.7' },
    { key: 'BR', value: '3.563' },
    { key: 'VAF', value: '115.7' },
    { key: 'NE', value: '1.829' },
    { key: 'ISE', value: '54.81f' },
    { key: 'IKF', value: '1.079' },
    { key: 'XTI', value: '3' },
    { key: 'EG', value: '1.11' },
    { key: 'XTB', value: '1.5' }
  ],
  NMOS_5U: [
    { key: 'LEVEL', value: '1' },
    { key: 'VTO', value: '1' },
    { key: 'TOX', value: '85n' },
    { key: 'PHI', value: '0.7' },
    { key: 'UO', value: '750' },
    { key: 'GAMMA', value: '1.4' },
    { key: 'LAMBDA', value: '0.01' },
    { key: 'CGSO', value: '0.4n' },
    { key: 'CGDO', value: '0.4n' },
    { key: 'MJ', value: '0.5' }
  ],
  NMOS_05U: [
    { key: 'LEVEL', value: '3' },
    { key: 'TPG', value: '1' },
    { key: 'TOX', value: '9.5n' },
    { key: 'GAMMA', value: '0.62' },
    { key: 'ETA', value: '0.02125' },
    { key: 'VMAX', value: '1.8E05' },
    { key: 'CJ', value: '550u' },
    { key: 'CGSO', value: '0.3n' },
    { key: 'LD', value: '50n' },
    { key: 'PB', value: '1.1' }
  ],
  NMOS_180N: [
    { key: 'LEVEL', value: '8' },
    { key: 'VERSION', value: '3.2' },
    { key: 'TNOM', value: '27' },
    { key: 'TOX', value: '4.1E-9' },
    { key: 'XJ', value: '1E-7' },
    { key: 'NCH', value: '2.3549E17' },
    { key: 'VTH0', value: '0.3823463' },
    { key: 'K1', value: '0.5810697' },
    { key: 'K2', value: '4.774618E-3' }
  ],
  PMOS_5U: [
    { key: 'LEVEL', value: '1' },
    { key: 'VTO', value: '-1' },
    { key: 'TOX', value: '85n' },
    { key: 'PHI', value: '0.65' },
    { key: 'UO', value: '250' },
    { key: 'GAMMA', value: '0.65' },
    { key: 'LAMBDA', value: '0.03' },
    { key: 'CGSO', value: '0.4n' },
    { key: 'CGDO', value: '0.4n' },
    { key: 'MJ', value: '0.5' }
  ],
  PMOS_05U: [
    { key: 'LEVEL', value: '3' },
    { key: 'TPG', value: '-1' },
    { key: 'TOX', value: '9.5n' },
    { key: 'GAMMA', value: '0.52' },
    { key: 'ETA', value: '0.025' },
    { key: 'VMAX', value: '0.3u' },
    { key: 'CJ', value: '950u' },
    { key: 'CGSO', value: '0.35n' },
    { key: 'LD', value: '70n' },
    { key: 'PB', value: '1' }
  ],
  PMOS_180N: [
    { key: 'LEVEL', value: '8' },
    { key: 'VERSION', value: '3.2' },
    { key: 'TNOM', value: '27' },
    { key: 'TOX', value: '4.1E-9' },
    { key: 'XJ', value: '1E-7' },
    { key: 'NCH', value: '4.1589E17' },
    { key: 'VTH0', value: '-0.3938813' },
    { key: 'K1', value: '0.5479015' },
    { key: 'K2', value: '0.0360586' }
  ],
  NJF: [
    { key: 'BETA', value: '1.304m' },
    { key: 'BETATCE', value: '-0.5' },
    { key: 'RD', value: '1' },
    { key: 'RS', value: '1' },
    { key: 'LAMBDA', value: '2.25m' },
    { key: 'VTO', value: '-3' },
    { key: 'VTOTC', value: '-2.5m' },
    { key: 'IS', value: '33.57f' },
    { key: 'N', value: '1' }
  ],
  PJF: [
    { key: 'BETA', value: '1.304m' },
    { key: 'BETATCE', value: '-0.5' },
    { key: 'RD', value: '1' },
    { key: 'RS', value: '1' },
    { key: 'LAMBDA', value: '2.25m' },
    { key: 'VTO', value: '-3' },
    { key: 'VTOTC', value: '-2.5m' },
    { key: 'IS', value: '33.57f' },
    { key: 'N', value: '1' }
  ],
  NIGBT: [
    { key: 'TAU', value: '287.56E-9' },
    { key: 'KP', value: '50.034' },
    { key: 'AREA', value: '37.500E-6' },
    { key: 'AGD', value: '18.750E-6' },
    { key: 'VT', value: '4.1822' },
    { key: 'KF', value: '0.36047' },
    { key: 'CGS', value: '31.942E-9' },
    { key: 'COXD', value: '53.188E-9' },
    { key: 'VTD', value: '2.6570' }
  ],
  PIGBT: [
    { key: 'TAU', value: '287.56E-9' },
    { key: 'KP', value: '50.034' },
    { key: 'AREA', value: '37.500E-6' },
    { key: 'AGD', value: '18.750E-6' },
    { key: 'VT', value: '4.1822' },
    { key: 'KF', value: '0.36047' },
    { key: 'CGS', value: '31.942E-9' },
    { key: 'COXD', value: '53.188E-9' },
    { key: 'VTD', value: '2.6570' }
  ],
  CORE: [
    { key: 'A', value: '44.82' },
    { key: 'C', value: '0.4112' },
    { key: 'AREA', value: '1.38' },
    { key: 'K', value: '25.74' },
    { key: 'MS', value: '415.2K' },
    { key: 'PATH', value: '4.52' }
  ]
}

export const DEVICE_TYPES = [
  { value: 'D', label: 'Diode' },
  { value: 'NPN', label: 'BJT (NPN)' },
  { value: 'PNP', label: 'BJT (PNP)' },
  { value: 'NMOS', label: 'MOSFET (NMOS)' },
  { value: 'PMOS', label: 'MOSFET (PMOS)' },
  { value: 'NJF', label: 'JFET (N-JFET)' },
  { value: 'PJF', label: 'JFET (P-JFET)' },
  { value: 'NIGBT', label: 'IGBT (N-IGBT)' },
  { value: 'PIGBT', label: 'IGBT (P-IGBT)' },
  { value: 'CORE', label: 'Magnetic Core' }
]

export const DEVICE_PARAMS = {
  D: SUBTYPE_DEFAULT_ROWS.Diode.map((r) => ({ key: r.key, label: r.key, placeholder: r.value })),
  NPN: SUBTYPE_DEFAULT_ROWS.NPN.map((r) => ({ key: r.key, label: r.key, placeholder: r.value })),
  PNP: SUBTYPE_DEFAULT_ROWS.PNP.map((r) => ({ key: r.key, label: r.key, placeholder: r.value })),
  NMOS: SUBTYPE_DEFAULT_ROWS.NMOS_5U.map((r) => ({ key: r.key, label: r.key, placeholder: r.value })),
  PMOS: SUBTYPE_DEFAULT_ROWS.PMOS_5U.map((r) => ({ key: r.key, label: r.key, placeholder: r.value }))
}
