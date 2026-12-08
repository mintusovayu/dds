# DWG ↔ PDF alignment method (development)

## Input condition

For a paired DWG/PDF:

- the PDF is an AutoCAD print of the same DWG sheet;
- the correspondence is direct and one-to-one;
- with the correct scale, the overlay is near-absolute; only line
  weights and font rendering nuances remain.

This is recorded in [`dwg-pdf-overlay.md`](dwg-pdf-overlay.md).

## Methods, in order

### A. Page/frame prior

Estimate scale from the DWG layout frame and PDF page size, then add
Y-flip and a 0/90/180/270 rotation. This is only a sanity check: the
first experiment showed that the DWG `VIEWPORT` bbox is not necessarily
the page frame.

### B. Text-anchor similarity (primary)

1. Extract DWG `TEXT`/`MTEXT` anchors and normalize text;
2. extract PDF `get_text("words")` and normalize the same way;
3. keep tokens unique on both sides;
4. fit a 4-DOF similarity (uniform scale, rotation, translation,
   Y-reflection) by RANSAC;
5. refine on inliers and report residual.

### C. Vector/geometry cross-check

Use PDF `get_drawings()` and DWG line/arc endpoints for an independent
fit or residual check. This is still numeric, not visual.

### D. Independent-anchor consensus

Compare the transform from title-block anchors, sheet-stamp anchors,
and drawing-area anchors. Reject a transform when the independent
groups disagree.

## First numeric experiment

Pair:

```text
DWG: 1800-0000-265-SDD-087-2_NATIVE.DWG
PDF: 1800-0000-265-SDD-087-2.pdf
```

Results without visual comparison:

```text
DWG TEXT anchors:              64
PDF words:                     1488
unique token correspondences:  30
similarity scale:              72.06 pt/unit
rotation:                      -0.01 deg
inliers:                       26 / 30
RMS:                           1.76 pt (~0.62 mm)
mapped TEXT extent:             46.8..2342.7 x 1423.0..1663.8 pt
PDF page:                       2384 x 1684 pt
TEXT anchors inside page:      64 / 64
```

The text-anchor fit maps all 64 DWG TEXT anchors inside the PDF page.
The outer DWG VIEWPORT mapped to `-845..3228 x -120..1656 pt`, outside
the page. Therefore for this pair **the viewport/frame bbox must not be
used as the primary registration prior**; the text anchors are the
reliable source.

The four rejected correspondences are text-token ambiguities, not a
global transform failure. They must remain outliers, not be forced into
the fit.

## Development use of visual comparison

Visual checks are allowed **only during development** and only for a
small sample. DDS is used to open the paired PDF and DWG sheets and
inspect the transform result. Production alignment must remain numeric:
frame + text anchors + vector/geometry consensus, with confidence and
residual gating.

## Next steps

1. Add MTEXT and vector-path anchors to increase coverage of the drawing
   area, not just the title block.
2. Run the same fit on 3–5 pairs with known simple sheets.
3. Add independent-anchor consensus and a confidence threshold.
4. Then generate an overlay image for development visual review in DDS.
5. Only after acceptance, use the transform for text diff/crop QA.

## Batch numeric run

Pairs were selected only where the PDF is a single-page AutoCAD print and
the DWG has a single dominant paper layout:

| Pair | Confidence | Inliers | RMS, pt | Anchors inside | Scale, pt/unit | Rotation |
|---|---|---:|---:|---:|---:|---:|
| `1800-0000-265-SDD-087-1` | high | 25/26 | 0.89 | 230/230 | 72.122 | -0.005° |
| `1800-0000-265-SDD-087-2` | high | 25/26 | 0.89 | 239/239 | 72.122 | -0.005° |
| `1800-0000-250-SDD-001-0` | medium | 11/15 | 3.64 | 21/21 | 2.802 | -0.010° |
| `1800-0000-220-SDD-001-0` | reject | 12/16 | 1.19 | 69/155 | 2.837 | +0.005° |

Interpretation:

- 087-1/2: full-page anchor coverage (96% × 97%), excellent residual,
  high confidence.
- 250: anchors cover only the title-block area (43% × 6%); transform is
  locally plausible, but does not prove the drawing area. Keep as medium.
- 220: 44.5% of anchors fall outside the page and the mapped extent is
  2.4× page width; reject despite a small local RMS.

The confidence rule currently requires:

```text
high:   >=8 inliers, >=85% inliers, RMS <=2 pt,
        >=98% anchors inside, anchor coverage >=60% x 50%
medium: >=5 inliers, >=60% inliers, RMS <=5 pt,
        >=90% anchors inside
reject: otherwise
```

## Development visual check

Visual comparison is allowed only during development. An overlay was
rendered from the numeric transform for 087-2:

- [title block](../reports/dwg-pdf-alignment/overlay-087-2-title.png)
- [drawing area](../reports/dwg-pdf-alignment/overlay-087-2-drawing.png)
- [full overlay](../reports/dwg-pdf-alignment/overlay-087-2-full.png)

The PDF is shown faded, the DWG in blue. The title block, table rows and
drawing geometry coincide at the calculated transform. This confirms the
numeric fit; it is not part of the production method.

## Current conclusion

The method is viable for the simple single-layout case. The next missing
pieces are:

1. vector/geometry consensus independent of text;
2. layout↔page association for multi-layout DWGs;
3. paper-format metadata from the DWG layout (not the VIEWPORT bbox);
4. production confidence and review queue.

## Independent vector-geometry check

The text transform was applied to DWG line/polyline/arc geometry and
compared with PDF vector paths (`get_drawings()`), without rendering or
visual inspection. Coverage is the share of sampled points within 2 pt
of the other document.

| Pair | DWG→PDF coverage | PDF→DWG coverage | Median DWG→PDF | Final confidence |
|---|---:|---:|---:|---|
| 087-1 | 66.7% | 85.6% | 1.23 pt | medium |
| 087-2 | 90.6% | 87.2% | 0.83 pt | high |
| 250-SDD-001-0 | 23.1% | 18.0% | 4.96 pt | reject |
| 220-SDD-001-0 | — | — | — | reject |

The geometry check changes one important decision:

- 250-SDD-001-0 had a locally good title-block text fit, but the drawing
  geometry does not agree globally. It must be rejected, not accepted as
  medium.
- 087-2 passes both text and geometry and remains high.
- 087-1 has a good text fit but lower geometry coverage, so its final
  confidence is medium until the cause is understood.

Final confidence should be the **minimum** of text confidence and
geometry confidence. Geometry coverage is not expected to be 100% because
DWG may contain construction/annotation lines not plotted in the PDF and
PDF may contain font outlines and line-weight effects.

Results are stored in
[`geometry-check.json`](../reports/dwg-pdf-alignment/geometry-check.json).

## Layout ↔ PDF page: paper metadata

The production scene contract now includes the real layout paper settings (extractor 44); `acadrust` provides them:

```text
paper_width_mm, paper_height_mm, paper_size,
plot_rotation, plot_paper_units,
plot_scale_numerator, plot_scale_denominator
```

The fields are now exposed in `DwgSceneLayout`; a read-only probe remains in `tools/dwg_probe` for diagnostics. Checked on
`1800-0000-220-LST-001-0`:

| Layouts | Paper | PDF pages |
|---|---|---|
| `Лист0`, `Лист1` | A4 210 × 297 mm | pages 0, 1: 595 × 842 pt |
| `Лист2`…`Лист7` | A1 841 × 594 mm | pages 2…7: 2384 × 1684 pt |

This is a reliable **page-size gate**. The A1 group then produced a stable
scale of about `2.83 pt/unit` and rotation below `0.15°` on matched pages:

| Layout | Page | Inliers | RMS |
|---|---:|---:|---:|
| `Лист2` | 2 | 62/68 | 1.87 pt |
| `Лист3` | 3 | 54/60 | 1.96 pt |
| `Лист5` | 5 | 50/56 | 2.07 pt |
| `Лист6` | 6 | 45/50 | 2.49 pt |
| `Лист7` | 7 | 21/29 | 2.86 pt |

The single-token pass left `Лист0`/`Лист1` (A4) and `Лист4` unresolved.

### Line-model pass

Using the insertion-point line anchors (DWG insertion point vs PDF line
left/bottom) resolved most of them:

| Layout | Page | Inliers | RMS |
|---|---:|---:|---:|
| `Лист0` | 0 | 21/21 | 1.51 pt |
| `Лист1` | 1 | 15/15 | 0.62 pt |
| `Лист2` | 2 | 97/99 | 1.09 pt |
| `Лист3` | 3 | 103/106 | 0.93 pt |
| `Лист5` | 5 | 78/79 | 1.25 pt |
| `Лист6` | 6 | 103/105 | 1.07 pt |
| `Лист7` | 7 | 32/34 | 1.39 pt |

Scale remains stable at about `2.836 pt/unit`, rotation below `0.05°`.

`Лист4` still has no accepted assignment. It stays unresolved rather than
being forced.

The assignment is in
[`layout-assignment.json`](../reports/dwg-pdf-alignment/layout-assignment.json).

The probe metadata is in
[`probe-220-LST-001-0.json`](../reports/dwg-pdf-alignment/probe-220-LST-001-0.json).
The current layout assignment is in
[`layout-assignment.json`](../reports/dwg-pdf-alignment/layout-assignment.json).

## Failed experiment: naive full-line anchors

The next attempt joined PDF words by `(block, line)` and used the full
normalized line as an anchor, matching it to DWG `TEXT`/`MTEXT` strings.

Result on 087-2:

```text
before: 25/26 inliers, RMS 0.89 pt, high
after:  15/31 inliers, RMS 3.32 pt, reject
```

The reason is that the DWG `bbox` of a multi-line/multi-word `MTEXT` is not
a reliable line box: it can be a block-local box or a box of the whole
paragraph, not the visual PDF line. The line-level experiment is therefore
rejected, not promoted. Single-token anchors remain the stable primary
method.

Next attempt should use real per-line boxes from the DWG text layout (or
individual glyph paths), not a synthetic line center.

## Line anchors with insertion point (refined experiment)

The naive line-center experiment used DWG `bbox` center. A better variant
uses the DWG `MTEXT`/`TEXT` insertion point and the PDF line's left/bottom
origin for horizontal single-line text.

On `250-SDD-001-0` this produced:

```text
DWG line anchors:       155
PDF line anchors:       273
unique pairs:           131
inliers:                124 / 131
RMS:                    0.733 pt
source:                 lines
```

That is much better than the previous single-token fit (11/15, 3.64 pt),
but the anchors cover only the table/title region. The current confidence
therefore remains **medium**, not high.

On `087-2` the line model was worse than the single-token model
(15/26 vs 25/26), so the method selects the better model by inlier count
and keeps the single-token result.

Model selection now uses a composite quality score, not the former
`1.5 × inliers` heuristic:

```text
quality = 0.40 * inlier_ratio
        + 0.25 * (1 - min(RMS / 4, 1))
        + 0.20 * anchors_inside
        + 0.10 * min(coverage_x, 1)
        + 0.05 * min(coverage_y, 1)
```

The text and line candidates are both scored; the higher-quality model is
selected. `high` additionally requires inliers >= 8, inlier ratio >= 0.85,
RMS <= 2 pt, anchors_inside >= 0.98 and coverage >= 60% x 50%.

This is the current confidence model. True per-line boxes remain a future
improvement.

## Validation set

The current 12-pair single-page manifest and 4 multi-layout documents are
summarized in
[`reports/dwg-pdf-alignment/README.md`](../reports/dwg-pdf-alignment/README.md).

Result: 2 high-confidence single-page pairs, 8 medium, 2 reject; 21 of
26 paper layouts assigned in the multi-layout set. Unresolved/rejected
pairs are not forced. DTL-006-0 is medium after applying PDF page rotation;
`Лист4` remains unresolved because page 4 has no matching line text.
