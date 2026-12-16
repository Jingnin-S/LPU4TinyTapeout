# Architecture figure

The PNG (`3520 x 2732`, 4x supersampled) is the README preview; the SVG is a
scalable live-text vector export with `text-anchor="middle"` centering across platforms.
The Excalidraw file has 152 individually editable elements. Drag it into
https://excalidraw.com to edit; all text uses Excalidraw font family 5.

Solid blue paths show the one-lane base datapath, solid teal paths show the
Tiny Tapeout GPIO byte/pin interface and read-ahead `STORE / TX` return path,
amber dashed paths show the second-lane extension (`Lane 1`), and slate dotted
paths show FSM dispatch and validation control. The 64B qualified macro baseline
(v0.2.1 RTL) and parameterized 128B/192B/256B profiles are labeled separately.

The generator is `scripts/draw_architecture.py` (`requirements-diagram.txt`).
It resolves sans-serif TrueType/OpenType fonts across macOS (`Helvetica Neue` /
`Arial`) and Linux (`Noto Sans CJK` / `DejaVu Sans`), and enforces automated
text-bounds and non-overlap checks. Figure generation remains separate from
model/RTL tests and default CI.
