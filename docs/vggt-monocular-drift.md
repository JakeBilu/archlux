# VGGT-1B walkthrough benchmark · Where scale drifts

These are clean-room field observations from portrait smartphone video at **1×**, summarized by the maintainer. The camera was monocular. The figures describe unanchored reconstruction, before laser calibration.

| Capture | What survived | What failed |
| --- | --- | --- |
| Short, single-room clips | A 4×3 window mullion grid, stair turns and which wall held each fixture were recovered correctly. | Correct topology alone gives no metric guarantee. |
| Continuous sweeps across doorways into multiple rooms | Local features remained recognizable. | Median metric drift was about **20%**. Reported deviations were in either direction, with magnitudes of **8%–68%**. |
| Featureless white tile, blank walls and reflective finishes | Edges with texture were more useful than smooth surfaces. | Confidence dropped out on blank and specular patches. Missing points can look like openings. |

The range describes observed errors, not a confidence interval. Raw clips, sample counts and per-span residuals are unavailable here. This is a field note, not a new model run or an independent accuracy study. No post-calibration accuracy is claimed.

## How to use the result

1. Prefer room-length clips with overlap at doorways. Inspect missing surfaces before fitting walls.
2. Give `archlux video-to-layout` **at least one laser-measured anchor span** via `--laser-anchors`. Match its endpoints to the same features in the reconstruction. A global scale fit cannot undo local distortion in a second room.
3. Check independent spans in every room and inspect the camera reprojection. A millimeter DXF records units, not measurement precision. Remeasure fabrication-critical dimensions on site.
4. Apply the relevant checks from G1–G20 to each deliverable. G17 checks plan geometry and calibration, while G19 and G20 check export integrity. None can recover missing measurements.
