# Picture Layout Notes (Part 7)

Three rough layouts were sketched before building [picture.html](picture.html). All three show the same 830 posted-results heart failure trials as individual marks, keep one characteristic on screen at a time, and keep the turned-away gap fixed below the chart.

## Option A: Two-by-two quadrant grid with overflow row

- Place `Took part`, `Rule kept them out`, `Few took part`, and `Not reported` in four rectangular boxes arranged in a 2x2 grid, with `Can't tell` as a small bar below.
- Problem on a 390px phone: four boxes side by side compress into 175px columns, forcing labels to wrap awkwardly and turning 600+ gray dots inside `Not reported` into an illegible square block.
- Problem for movement: dragging the kidney slider moves dots diagonally between boxes, which makes it harder to judge how many trials switched states at a single cutpoint.

## Option B: Force-directed radial swarm

- Pack all 830 trials into one centered cloud and animate marks radially toward outer category anchors as the user drags a slider.
- Problem on a phone and desktop: radial packing changes mark positions unpredictably whenever neighboring counts shift, requires a running physics loop or heavy computation without external scripts, and forces the eye to search around a circle for counts.
- Problem without color: overlapping packed shapes make hollow rings (`Rule`) hard to distinguish from filled circles (`Took part`) in dense clusters.

## Option C: Five stacked horizontal dot lanes (chosen)

- One column of five horizontal lanes spanning the full reading width:
  1. `Took part` (teal filled circle, `#0b6e69`)
  2. `A rule kept them out` (dark `#111111` outline square, white fill)
  3. `Few took part` (gray `#6b7280` hollow diamond)
  4. `Not reported` (gray `#94a3b8` filled small dot)
  5. `Can't tell` (gray `#6b7280` thin horizontal dash)
- Every lane has a direct label and live trial count right above its rows. No legend is needed.
- On both 390px phones and 1280px desktops, the lanes stack naturally top to bottom with zero horizontal overflow. Dragging the kidney number from 60 down to 20 visibly pulls outline squares horizontally and vertically into the `A rule kept them out` lane as each common threshold (60, 45, 30, 25, 20, 15) is crossed.
- Each trial stays in a stable deterministic slot sorted by NCT ID inside its lane, so CSS `transform` transitions stay short (180ms), deterministic, dependency-free, and disabled under `prefers-reduced-motion: reduce`.
