# Whether a machine does what it is for

*Try it*, under *Find out* in the bar below a design of several parts, plays trials that an AI has set up: motors turn the joints, everything has its weight, and loose things such as balls roll, fall and are gripped. It says what came out, how much force each motor needed, and what touched what.

- **An AI says the trial as plain data,** with the tool `try_out`: which joint goes where or how fast, how strong its motor is, which joints swing freely, what lies on the ground, whether the machine stands still, drives or stands on its own weight, and what has to come true. Nothing of it is believed unread (`open_maker/trying/said.py`).
- **Any machine with joints can be tried:** one made from the parts of a STEP file, or one that your AI drew itself.
- **The machine is the design.** Its joints, ratios and curves are those one moves by hand. The weights come from `materials`, and how hard a part is to turn comes from its true shape. What nobody has said a material of counts as solid plastic, and the answer says so.
- **[MuJoCo](https://mujoco.org) reckons it,** in the locked box (`open_maker/box_reading/motion.py`), on the processor and without the internet. Gears and belts work both ways: what brakes the last wheel brakes the motor. Only where a joint follows another one along a curve does it just go along.
- **Shapes that touch things** have to be without hollows for that, so a hollow part is split into several with [CoACD](https://github.com/SarahWeiii/CoACD). That takes up to some minutes the first time, and is kept beside the version. A part that is smaller than half of the smallest thing isn't split.
- **Everything is reckoned twice,** the second time with steps half as long. If that changes what comes out, the answer says that it could go either way.

`tests/test_trying.py` compares it with what one works out by hand, through the locked box: a motor that holds an arm out, gears, a spring, a ball that begins to roll, a block that tips.

What it doesn't do: all parts are stiff, so a wheel of rubber doesn't get flat and a frame doesn't bend. Softness is only how gently two of them push each other apart. The parts of a machine go through each other, since many overlap a little in a CAD file: *Check* looks for that. Cords and springs go along without pulling. A base that drives goes as it is told, without its wheels. The number for how well two surfaces grip is a guess unless somebody measured it, and much depends on it.

The files `trials.json` and `trial-1.bin` lie beside their version, and `hulls.npz` with the shapes that were split. A version without any shows those of the last one before it.
