# DWG ↔ PDF overlay: input assumption

For the paired DWG and PDF of one drawing:

- the PDF is an AutoCAD print/plot of the **same** DWG sheet;
- the correspondence is **direct and one-to-one**;
- at the correct scale, the overlay is near-absolute; remaining
  differences are only line weights and font rendering nuances.

Therefore the geometric registration model is a **similarity transform**
(uniform scale, rotation, translation, plus the standard Y-axis flip),
not an arbitrary homography. Scanned, photographed, or randomly cropped
pages are out of scope for this assumption.

This assumption enables the metadata/frame prior to be strong and makes
text anchors the primary refinement, without heavy visual fallbacks.
