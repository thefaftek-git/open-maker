# A mesh as a solid, and as a STEP file

An STL, 3MF or OBJ file is a mesh: a skin of triangles. A CAD program can look at it and do little else with it. Add such a file with the plus and ask your AI for what you want, such as “cut a slot for the cable into this bracket” or “make a STEP file of it”. Your AI writes this into the design's program:

```python
old = step("Old bracket.stl")
return old.shape - Pos(10, 0, 0) * Cylinder(4, 20)
```

- **What it becomes.** One real part with the file's name, as a solid body: the triangles that lie in one flat side are joined to one face, and the skin is closed around its volume. It can be cut and joined with what your AI draws, it has an exact volume for the weight, and *STEP* in the download menu saves it as a solid that any CAD program opens. A mesh of several separate skins becomes as many bodies.
- **What it doesn't become.** Nothing round comes back. A hole in a mesh is a ring of small flat faces, and stays one, so there is no diameter to ask for and no hole to make wider the way [a part of a STEP file](reshaping.md) allows. Your AI measures from the sizes and the picture instead.
- **When it can't be done.** The skin has to be closed: no gaps, and no edge where more than two triangles meet. A scan often isn't. Then your AI is told why, in words, and can only look at the file and draw after it. A program that repairs meshes can close it first. More than 250,000 triangles are refused as well, because every cut afterwards would take minutes: thin the mesh out first.
- **How it is done.** In the locked box that reads the file (`open_maker/box_reading/solid.py`), the first time a design asks for it. Corners that lie at the same spot are put together, each triangle becomes a face of the CAD kernel, flat neighbours are joined, and each closed skin becomes a solid, turned the right way round even if the file had it inside out. The result is kept beside the file, so it is made once.
