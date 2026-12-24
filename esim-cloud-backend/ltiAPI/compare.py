"""
Decide whether a student's simulation matches the teacher's.

ngspice picks its own time steps, so two runs of the same circuit rarely
share a single sample. Waveforms are compared as functions: both are
interpolated onto their combined sample points, and the RMS difference,
weighted by the distance between points, must stay within TOLERANCE of the
expected signal's size. RMS is used rather than the largest difference
because a tiny shift of a steep edge gives a large difference at one point.
"""

import numpy as np

# Fraction of the expected signal's size. Different time steps on the same
# circuit stay well below this; see test_compare.py for the margins.
TOLERANCE = 0.01
# The two runs must cover the same x range, within this fraction of it
RANGE_TOLERANCE = 0.01
# Differences below what ngspice itself resolves are never held against anyone
VOLTAGE_FLOOR = 1e-6
CURRENT_FLOOR = 1e-12


def _numbers(values):
    # Older results hold only the real part of an AC value, as "1.5e+00,"
    return np.array([float(str(value).rstrip(',')) for value in values])


def _samples(values, phase):
    """AC values as complex numbers, so that phase errors count too."""
    numbers = _numbers(values)
    if phase is None or len(phase) != len(values):
        return numbers
    return numbers * np.exp(1j * np.radians(_numbers(phase)))


def _only_real_part(values):
    return bool(values) and str(values[0]).endswith(',')


def _size(y):
    """How large a signal is: its swing, or its level if that is larger."""
    swing = max(np.ptp(y.real), np.ptp(y.imag))
    # A ripple on a large constant is judged against the ripple, but not
    # below the precision the constant itself is held to.
    return max(swing, np.max(np.abs(y)) * TOLERANCE)


def _floor(label):
    return CURRENT_FLOOR if '#branch' in label else VOLTAGE_FLOOR


def _curves(result):
    """Map each label to (x name, x, y, phase). The first table wins."""
    curves = {}
    for table in result['data']:
        labels = table['labels']
        phases = table.get('phase') or [None] * len(table['y'])
        for label, values, phase in zip(labels[1:], table['y'], phases):
            curves.setdefault(label, (labels[0], table['x'], values, phase))
    return curves


def _is_sweep(x):
    steps = np.diff(x)
    return bool(np.all(steps >= 0) or np.all(steps <= 0))


def _same_points(x, y, given_x, given_y, floor):
    """Compare sample by sample, for curves that are not functions of x."""
    if len(x) != len(given_x) or not np.allclose(x, given_x, rtol=1e-6):
        return False
    error = np.sqrt(np.mean(np.abs(y - given_y) ** 2))
    return bool(error <= max(TOLERANCE * _size(y), floor))


def same_curve(expected, given, label):
    x_name, x, values, phase = expected
    given_name, given_x, given_values, given_phase = given
    if x_name != given_name:
        return False
    x, given_x = _numbers(x), _numbers(given_x)
    y = _samples(values, phase)
    given_y = _samples(given_values, given_phase)
    if _only_real_part(values) or _only_real_part(given_values):
        y, given_y = y.real, given_y.real
    if not len(x) or not len(given_x) or \
            len(x) != len(y) or len(given_x) != len(given_y) or \
            not all(np.all(np.isfinite(a)) for a in (x, y, given_x, given_y)):
        return False
    floor = _floor(label)
    # A nested DC sweep returns to its start and has several y for one x
    if not _is_sweep(x) or not _is_sweep(given_x):
        return _same_points(x, y, given_x, given_y, floor)

    if x_name == 'frequency' and x.min() > 0 and given_x.min() > 0:
        x, given_x = np.log10(x), np.log10(given_x)
    # Stable, so the two sides of a vertical edge keep their order
    order = np.argsort(x, kind='stable')
    given_order = np.argsort(given_x, kind='stable')
    x, y = x[order], y[order]
    given_x, given_y = given_x[given_order], given_y[given_order]

    span = x[-1] - x[0]
    slack = RANGE_TOLERANCE * span
    if abs(x[0] - given_x[0]) > slack or abs(x[-1] - given_x[-1]) > slack:
        return False

    grid = np.union1d(x, given_x)
    grid = grid[(grid >= max(x[0], given_x[0])) &
                (grid <= min(x[-1], given_x[-1]))]
    difference = np.interp(grid, x, y) - np.interp(grid, given_x, given_y)
    if len(grid) > 1 and grid[-1] > grid[0]:
        error = np.sqrt(np.trapz(np.abs(difference) ** 2, grid) /
                        (grid[-1] - grid[0]))
    else:
        error = np.max(np.abs(difference))
    return bool(error <= max(TOLERANCE * _size(y), floor))


def _same_value(expected, given, label):
    if expected == given:
        return True
    try:
        expected, given = _numbers([expected, given])
    except ValueError:
        return False
    return bool(abs(expected - given) <=
                max(TOLERANCE * abs(expected), _floor(label)))


def _values(result):
    return {row[0]: row[2] for row in result['data'] if len(row) > 2}


def _usable(result):
    return isinstance(result, dict) and isinstance(result.get('data'), list)


def compare_results(expected, given, sim_params):
    """
    Sort sim_params into same, different and missing.

    Returns "Same Values" when the two results are identical.
    """
    if _usable(given) and expected['data'] == given['data']:
        return "Same Values"

    graph = expected['graph'] == 'true'
    read = _curves if graph else _values
    same = same_curve if graph else _same_value
    wanted = read(expected)
    got = {}
    if _usable(given) and given.get('graph') == expected['graph']:
        got = read(given)

    results = {'same': [], 'different': [], 'missing': [],
               'added': sorted(set(got) - set(wanted))}
    for param in sim_params:
        if param not in wanted:
            continue
        if param not in got:
            results['missing'].append(param)
        elif same(wanted[param], got[param], param):
            results['same'].append(param)
        else:
            results['different'].append(param)
    return results
