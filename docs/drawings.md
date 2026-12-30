# Start from a flat drawing: SVG and DXF

Add an SVG or a DXF file with the plus: a logo, the outline of a plate from a laser drawing, a profile to extrude. Then say what it shall become, such as “make this plate 4 mm thick” or “press this logo 1 mm deep into the lid”. Your AI takes the shapes of the file as they are and doesn't draw them anew by hand:

```python
plate = extrude(outline("Plate.dxf", layer="CUT"), p["thick"])
lid = lid - extrude(Pos(20, 10, 0) * outline("Logo.svg"), 2, both=True)
```

- **What is read.** Every line that closes becomes a flat face, and a closed line inside it is its hole, so a plate with its bores comes out as one shape with holes. A closed line inside a hole is a face again. Lines that don't close stay lines: nothing solid can be made from them alone, but something can be swept along one. The card of the file shows the drawing from above and says how many of each there are.
- **Sizes.** Everything is in millimetres, on the ground of the design, with y upwards as on paper. A DXF file says its unit, and inches, centimetres and the like are worked out in millimetres. One without a unit is taken as millimetres. An SVG with a size in millimetres or inches is taken at that size. One without, as most icons are, has one of its units taken as one millimetre: say how large it shall be.
- **What your AI sees.** `read_file` lists the closed shapes as F1, F2 and so on, the largest first, with their places, sizes, holes and layers, and the open lines as L1 and so on. `outline("Plate.dxf")` takes all closed shapes, `outline("Plate.dxf", 1, 3)` only F1 and F3, `layer="CUT"` only one layer of a DXF file, and `lines=True` the lines that don't close.
- **A DXF file:** lines, arcs, circles and polylines are taken exactly, so a round hole is a real cylinder afterwards. Splines and ellipses are taken as the curves that the reader makes of them. Blocks are taken apart. What belongs to one outline has to lie in one layer.
- **An SVG file:** filled shapes are faces as they are, with the holes that their fill has. Lines without a fill are joined to faces when they close, as in a drawing for a laser.
- **Left out:** writing, dimensions, hatches and pictures in a DXF file, which your AI is told, and line widths, clipping and patterns of an SVG. A shape whose line crosses itself may not become a face.
- **How it is done.** The file is read in a locked box (`open_maker/box_reading/outline.py`), since somebody else made it. Its shapes are kept beside it as the CAD kernel has them, and a design's program gets them from there (`open_maker/box/flat.py`).
