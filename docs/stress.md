# Whether a part stands a load

*Stress*, under *Find out* in the bar below a design, shows tests that an AI has set up: a part, how it is held, what pushes, and what came out. The part is seen in colours by its stress, and one can exaggerate how it bends.

- **An AI says the test as plain data,** with the tool `stress_test`: one part, one load. Either `pressed_between` two round holes, for a link or a strut, or `holds` and `loads`. A place is a point in the millimetres of the file: the middle of a hole, or a point on a face. Nothing of it is believed unread (`open_maker/strength/said.py`).
- **Any part can be tested:** one out of a STEP file, or one that your AI drew itself, such as a printed hook. For a drawn part the version is drawn once more the first time, to have its exact shape, which is then kept beside it (`drawn-2.real`). A design in one piece is its only part.
- **The material comes from `materials`,** or the AI says it with the test, such as the plastic of a print, with its modulus and yield strength from a table of usual values (`open_maker/made/known.py`). For what isn't in there, the AI has to give the numbers. For foam, wood and carbon fiber there are none, since they don't behave like this.
- **The locked box reckons it** (`open_maker/box_reading/strain.py`). [Gmsh](https://gmsh.info) cuts the exact shape into tetrahedra with ten points each. One that came out flat would spoil the whole answer without anybody noticing, so then it is cut another way. The equations are solved by conjugate gradients on two levels, which needs little memory: 400,000 unknowns take about ten seconds.
- **It does so twice,** roughly and finely. When the largest stress still grows, the answer says so. Right at a sharp support it always does, and then the largest one beside it counts.
- **Bowing aside** is worked out too, since a thin strut gives way long before its material does. Between two holes the part may tilt on both pins, which is the careful way.
- **When nothing holds a part** and the loads balance each other, it floats free, as a plate that is pulled at both ends. When they don't, there is no answer but that one.
- **"Should hold" begins at twice the load.** Below that it is "close", and below once it "should fail".

`tests/test_stress.py` compares it with a textbook, through the locked box: a beam, a plate with a hole (Peterson) and a strut (Euler), also one that lies at an angle, and a beam that a program drew.

What it doesn't do: it knows only small movements of one solid body out of one material that is the same in all directions. Nothing in it slides, lifts off or is screwed together. It knows no shocks, no wear, no heat, no creep of plastics and no layers of a print: for a printed part the answer says to count on half, or less. It says what a slow, steady load does, and nobody has tested the part.

The files `tests.json` and `test-1.bin` lie beside their version. A version without any shows those of the last one before it.

On Linux Gmsh needs `libGLU.so.1` and `libOpenGL.so.0`, although it opens no window. Where the system doesn't have them, put them beside `libgmsh.so` in the environment's `lib` folder.
