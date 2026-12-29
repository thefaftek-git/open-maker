# What could hurt somebody

*Safety*, under *Find out*, shows what your AI found when it went through a design looking for ways in which it could hurt somebody. Ask for it with “go through what could hurt somebody”, or press *Let my AI go through it*. For a machine, something that carries a person, something for a child, or something that gets hot, your AI does it by itself once the design is finished.

**It is a first look by an AI, and no approval.** Nothing in Open Maker has been built or tested. Have somebody qualified check a design before it is used.

- **A list made from the design.** Your AI first gets a list to go through (`open_maker/safety/guide.py`), with what this design is: each joint is a place where fingers get caught, a cord that stretches holds energy, what is heavy has to be lifted, what is small can be swallowed. The list goes on with what no shape tells: who comes near it, sharp edges, tipping, breaking, a motor that doesn't stop, heat, electricity, children, things that fly off.
- **What it writes down,** with the tool `safety_check`: for each hazard what happens to whom, how bad it is, and what the design does about it. That is one of four: the shape itself is meant to prevent it, a guard or a stop is, only care does, or nothing yet. The worst come first, and those that only care answers are marked.
- **It changes what it can.** A hazard in its own design that the shape can take away, such as a sharp corner or open gears, it takes away in the same turn. One that comes from your own file or your own wish it leaves, and tells you first.
- **Words that promise nothing.** Open Maker refuses a hazard that says “safe”, “can't” or “never”. A design that was never built is *meant to* do something. A stress test or a trial behind it is an estimate, and is called one.
- **A later version** shows the last check with its version number, and offers to go through the design again.
- Press the name of a part to see where a hazard is, and *Ask my AI what to change* for one that is still open.

## What it doesn't do

- **It finds only what an AI thinks of.** There is no standard behind it, and no test of a real thing. It knows no law of your country and no rule of your competition.
- **It measures nothing by itself.** Gaps, edges and temperatures are not checked: your AI reads the design and reasons. Where a number matters, ask for a stress test, a trial or the check.
- **It never says that a design is safe,** and neither should anybody who has only seen it here.
