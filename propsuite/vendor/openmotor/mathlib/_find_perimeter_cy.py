"""Pure NumPy replacement for openMotor 0.6.2's Cython module mathlib/_find_perimeter_cy.pyx.

Same marching-squares case formulas and the same edge exclusion (3-pixel border and squares
outside radius shape/2 - 3), vectorised so no C compiler is needed. Contour segments (only used
for drawing regression contours in openMotor's GUI) are produced by a slower Python loop.
"""
import numpy as np


def _frac(a, b, level):
    d = b - a
    with np.errstate(invalid="ignore", divide="ignore"):
        f = (level - a) / d
    return np.where(d == 0, 0.0, f)


def _get_perimeter(array, level, vertex_connect_high, returning_contours):
    a = np.asarray(array, dtype=np.float64)
    n0, n1 = a.shape
    r = np.arange(3, n0 - 4)
    c = np.arange(3, n1 - 4)
    if len(r) == 0 or len(c) == 0:
        return 0.0, []
    ul = a[3:n0 - 4, 3:n1 - 4]
    ur = a[3:n0 - 4, 4:n1 - 3]
    ll = a[4:n0 - 3, 3:n1 - 4]
    lr = a[4:n0 - 3, 4:n1 - 3]
    case = ((ul > level).astype(np.uint8) + (ur > level) * 2 + (ll > level) * 4 + (lr > level) * 8).astype(np.uint8)
    rr, cc = np.meshgrid(r, c, indexing="ij")
    if not returning_contours:
        outside = (n0 / 2) - 3 < np.hypot(rr + 0.5 - n0 / 2, cc + 0.5 - n1 / 2)
    else:
        outside = np.zeros_like(case, dtype=bool)
    active = (case != 0) & (case != 15) & ~outside
    top = _frac(ul, ur, level)
    bottom = _frac(ll, lr, level)
    left = _frac(ll, ul, level)
    right = _frac(lr, ur, level)
    h = np.hypot
    lengths = np.zeros_like(top)
    table = {
        1: h(top, 1 - left), 2: h(1 - top, 1 - right), 3: h(right - left, 1), 4: h(left, bottom),
        5: h(top - bottom, 1), 6: h(1 - top, 1 - right) + h(left, bottom), 7: h(1 - bottom, right),
        8: h(1 - bottom, right), 9: h(top, 1 - left) + h(1 - bottom, right), 10: h(top - bottom, 1),
        11: h(left, bottom), 12: h(right - left, 1), 13: h(1 - top, 1 - right), 14: h(top, 1 - left),
    }
    for k, v in table.items():
        m = active & (case == k)
        lengths[m] = v[m]
    perimeter = float(np.sum(lengths[active]))
    segments = []
    if returning_contours:
        for i, j in zip(*np.nonzero(active)):
            r0, c0 = int(rr[i, j]), int(cc[i, j])
            r1, c1 = r0 + 1, c0 + 1
            u_l, u_r, l_l, l_r = ul[i, j], ur[i, j], ll[i, j], lr[i, j]
            f = lambda x, y: 0.0 if y == x else (level - x) / (y - x)  # noqa: E731
            T = (r0, c0 + f(u_l, u_r))
            B = (r1, c0 + f(l_l, l_r))
            L = (r0 + f(u_l, l_l), c0)
            R = (r0 + f(u_r, l_r), c1)
            sc = case[i, j]
            seg = {1: [(T, L)], 2: [(R, T)], 3: [(R, L)], 4: [(L, B)], 5: [(T, B)], 7: [(R, B)], 8: [(B, R)],
                   10: [(B, T)], 11: [(B, L)], 12: [(L, R)], 13: [(T, R)], 14: [(L, T)],
                   6: [(L, T), (R, B)] if vertex_connect_high else [(R, T), (L, B)],
                   9: [(T, R), (B, L)] if vertex_connect_high else [(T, L), (B, R)]}[int(sc)]
            segments.extend(seg)
    return perimeter, segments
