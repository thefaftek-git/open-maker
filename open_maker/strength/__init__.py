"""Whether a part of a STEP file stands a load: how large the stress in it gets, how far it bends, and whether it bows aside.

* ``said``   reads what an AI wants to have tested
* ``work``   finds the part and its material, has it reckoned (engine/strain.py, box_reading/strain.py), and judges what comes back
* ``kept``   the file beside a version, and the surfaces with their stresses
* ``tool``   what the AI gets for it
* ``page``   what the page asks for

docs/stress.md says more.
"""
