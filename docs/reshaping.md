# Another shape for a part of a STEP file

A part out of a STEP file can get wider holes, another length, a moved side or another thickness, and stays the part it is: with its name, its colour and its place, for its weight, the check, the stress test and the files to cut. Ask your AI for it in words, such as “make the holes of the gusset 8 mm” or “the cross tube 30 mm longer, with a slider”. It writes this into the design's program:

```python
def build(p):
    robot = step("Robot.step")
    tube = robot.only("Cross tube").longer(p["longer"], at=(0, 120, 300), along="y")
    gusset = robot.only("Gusset *").thick(4, towards="z").with_holes(p["bore"], of=6.35)
    return {"Frame": robot.without(tube, gusset), "Tube": tube, "Gussets": gusset}
```

- **`with_holes(to, of=…, at=…)`.** All round holes of one diameter, or the one nearest to a point, or to each of several points. 0 closes a hole, and its countersink or wider step goes with it. A blind hole stays as deep as it is. Where a new hole is wider than the countersink was, it goes through that.
- **`longer(by, at, along)`.** The part is cut across at a point. The side that `along` points to moves away, and what lies in the cut is drawn on in between. Holes and everything else on that side go along. With less than 0 a slice of that length goes instead, from the point on, so cut where the part is the same all along: a tube, a bar, a shaft, a plain stretch of a plate.
- **`pushed(at, by)`.** Only the flat side nearest to a point moves, outwards or inwards. What stands on its rim is drawn on straight.
- **`thick(to, towards=…)`.** A plate, a sheet or a flat bar: the way in which most of its flat surface looks is across it, and its two outermost flat sides there are its thickness. The side that looks `towards` moves, or both by half. `thickness` says what it is now, `holes()` lists the holes.
- **Sliders.** A number that comes from `PARAMS` is a slider of the design. While it moves, the part is drawn anew, a little slower than a joint moves.
- **How it is done.** A STEP file has no history, so there is no sketch of a hole to open. Open Maker finds what a part is made of in its surfaces again (`open_maker/box/reshape.py`): a round hole is a full turn of a cylinder with air inside. It changes the exact shape with the CAD kernel, in the locked box, and looks afterwards whether it is one sound solid still. If not, the AI is told why and nothing is drawn. The answer to each drawing says what was changed and the volume before and after.
- **Where it is kept.** A changed part lies beside the version that has it, as exactly as the parts of the file itself (`changed-….real`), and goes along when a design is duplicated. The STEP file that you download has the new shape.

## What it doesn't do

- **Only these four.** Slots, pockets, roundings, chamfers, threads and bent sheet metal can't be changed this way. The AI can still cut something out of the exact shape or add to it; then the part counts as drawn by it, without a name for the weight and the stress test.
- **Nothing follows by itself.** A wider hole doesn't bring a thicker screw, and what is fastened to a tube that got longer stays where it was. The AI has to move those as well, and the check finds what collides now.
- **Earlier results stay as they were.** A stress test or a trial of an earlier version was of the old shape. Ask for it again.
- **A slice that is taken out** leaves a step where the part isn't the same on both sides of it.
