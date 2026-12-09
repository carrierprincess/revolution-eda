# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Design rule engine: the box and rectangle shortcuts agree with polygon clipping."""

import random

import gdstk
import numpy as np

import revoedaEditor.common.drcEngine as drc


def shapes(rng, count, span, big, slanted):
    """Rectangles, L shapes and, with ``slanted``, triangles on whole coordinates."""
    out = []
    for _ in range(count):
        x, y = rng.randrange(span), rng.randrange(span)
        w, h = rng.randrange(1, big), rng.randrange(1, big)
        kind = rng.random()
        if kind < 0.6:
            out.append(gdstk.rectangle((x, y), (x + w, y + h)))
        elif kind < 0.85 or not slanted:
            a, b = rng.randrange(1, w + 1), rng.randrange(1, h + 1)
            out.append(gdstk.Polygon([(x, y), (x + w + a, y), (x + w + a, y + b), (x + a, y + b),
                                      (x + a, y + h + b), (x, y + h + b)]))
        else:
            out.append(gdstk.Polygon([(x, y), (x + w, y), (x, y + h)]))
    return out


def regions(seed):
    rng = random.Random(seed)
    span, big = rng.choice([(40, 8), (150, 14), (600, 40)])
    slanted = seed % 2 == 0
    return (drc.Region(shapes(rng, rng.choice([6, 60, 250]), span, big, slanted)),
            drc.Region(shapes(rng, rng.choice([6, 60, 250]), span, big, slanted)))


def near(poly, other):
    """The polygons of ``other`` whose box comes within a nanometer of the polygon's."""
    x0, y0 = poly.points.min(axis=0)
    x1, y1 = poly.points.max(axis=0)
    return [p for p, b in zip(other.polys, other.boxes())
            if b[0] <= x1 + 1 and b[2] >= x0 - 1 and b[1] <= y1 + 1 and b[3] >= y0 - 1]


def points(region):
    return [p.points.tolist() for p in region.polys]


def test_box_pairs_match_comparing_every_box():
    rng = np.random.default_rng(7)
    for count, span, big in ((30, 50, 10), (700, 4000, 60), (700, 300, 250), (900, 20000, 30)):
        low = rng.integers(0, span, size=(count, 2)).astype(float)
        a = np.hstack([low, low + rng.integers(0, big, size=(count, 2))])
        low = rng.integers(0, span, size=(count + 5, 2)).astype(float)
        b = np.hstack([low, low + rng.integers(0, big, size=(count + 5, 2))])
        b[0] = [0, 0, span + big, span + big]  # one box over everything
        for pad, strict in ((0.0, False), (3.0, False), (0.0, True)):
            want = []
            for i, (x0, y0, x1, y1) in enumerate(a):
                for j, (u0, v0, u1, v1) in enumerate(b):
                    if strict:
                        hit = u0 < x1 and u1 > x0 and v0 < y1 and v1 > y0
                    else:
                        hit = u0 <= x1 + pad and u1 >= x0 - pad and v0 <= y1 + pad and v1 >= y0 - pad
                    if hit:
                        want.append((i, j))
            ii, jj = drc._boxPairs(a, b, pad=pad, strict=strict)
            assert list(zip(ii.tolist(), jj.tolist())) == want


def test_selection_matches_clipping_each_polygon():
    for seed in range(24):
        a, b = regions(seed)
        for mine, other in ((a, b), (b, a), (a.rectangles(), b), (a, b.rectangles())):
            for name, test in (("overlapping", drc._overlaps), ("interacting", drc._touches),
                               ("inside", drc._inside)):
                want = [p.points.tolist() for p in mine.polys if test(p, near(p, other))]
                assert points(getattr(mine, name)(other)) == want, (seed, name)
                rest = [p.points.tolist() for p in mine.polys if not test(p, near(p, other))]
                assert points(getattr(mine, name)(other, keep=False)) == rest, (seed, name)


def test_pairs_match_clipping_each_pair():
    for seed in range(24):
        a, b = regions(seed)
        for first, second in ((a, b), (a.rectangles(), b), (a, b.rectangles())):
            want = [(i, j) for i, p in enumerate(first.polys) for j, q in enumerate(second.polys)
                    if gdstk.boolean([p], [q], "and", precision=1e-3)]
            assert drc._pairs(first, second) == want, seed
            assert drc._pairs(first, second) == want, seed  # the kept answer


def test_edges_drop_the_seam_of_a_hole_and_join_split_walls():
    ring = drc.Region([gdstk.rectangle((0, 0), (100, 100))]) \
        - drc.Region([gdstk.rectangle((40, 40), (60, 60))])
    edges = ring.edges()
    assert len(edges) == 8
    lengths = sorted(np.hypot(edges[:, 2] - edges[:, 0], edges[:, 3] - edges[:, 1]).tolist())
    assert lengths == [20.0] * 4 + [100.0] * 4


def test_one_edge_with_several_violations_reports_them_in_scan_order():
    # a long bar facing many short ones: every pair shares the bar's edge
    bars = [gdstk.rectangle((0, 0), (9000, 100))]
    bars += [gdstk.rectangle((x, 150), (x + 100, 400)) for x in range(0, 9000, 300)]
    region = drc.Region(bars)
    pairs = drc.edgePairs(region, region, 100, "space")
    assert len(pairs) == 30
    loose = drc.edgePairs(region, region, 100, "space", ordered=False)
    assert sorted(pairs) == sorted(loose)
