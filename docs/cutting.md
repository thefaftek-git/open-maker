# Files for cutting

Parts that are flat plates become DXF files for a laser, a waterjet or a router, whether they come out of a STEP file or your AI drew them. Tubes and bars become lines in a cut list, with their lengths and holes. All of it comes in one zip: the drawings, `cut list.csv` and `read me.txt`.

- **The locked box finds out what a part is** (`open_maker/box_reading/flat.py`). It lays the exact shape flat and cuts through it at the heights where something begins or ends. All these sections on top of each other are what a straight cut has to leave: the outline, and each hole at its narrowest place.
- **It looks twice.** The triangles of the part were made another way. None of their corners may lie outside of the drawing, and a hole has to be open all the way. If the two don't agree, there is no drawing, and the list says so.
- **What a straight cut doesn't make is said in words:** "2 countersinks, 8.2 to 5.1 mm, 1.55 mm deep, 90°, from the A side". Its edges are in the drawing too, on the layer OTHER. What goes right through is on CUT. The list also says how much still has to come off.
- **Nothing that the box says is believed unread** (`open_maker/engine/cutting.py`). It gives back numbers and a few known words. Each loop has to be closed, and area times thickness has to hold the whole part. One part on which the CAD kernel hangs costs only itself.
- **The drawing is written outside of the box** (`open_maker/parts/cutting.py`): real lines, arcs and circles, in millimetres, 1:1, with the lower left corner at 0,0. Any other curve is a fine polyline.
- **The same drawing is written once.** Parts with the same shape, thickness and material share a file, also when one is the mirror image of the other. The list says how many to turn over.
- **A named part may hold both kinds.** Where your AI drew a cover beside the parts of a STEP file and gave them one name, the cover is cut too. For that the version is drawn once more the first time, and the exact shapes stay beside it (`drawn-2.real`).
- **Names come from a stranger's file.** In the list no cell can begin a formula, and a file name has only letters, digits and a few signs.

Who says what a part is made as (`Piece.how`) wins, as long as the shape allows it. Otherwise the shape decides: a plate is at most half as thick as it is wide. A long, plain strip counts as a bar.

What it doesn't do: it adds nothing for the width of the cut, doesn't lay parts out on a sheet, and doesn't unfold bent sheets. Tubes and bars get no drawing, and the list doesn't say on which side of them a hole is. Threads are only holes, as they are in the model.

## Files

| File | What |
| --- | --- |
| `open_maker/box_reading/flat.py` | In the box: plates, tubes and bars, and what is left to do |
| `open_maker/parts/drawing.py` | Lines and arcs as numbers. The box takes it along |
| `open_maker/engine/cutting.py` | Starts the box and checks what it says |
| `open_maker/parts/cutting.py` | `shapes_of`, `cut_list` and `packed` |
| `tests/test_cutting.py` | Shapes whose numbers are known, read back from the written files |
