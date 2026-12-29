# A design as one page to send

*Download*, *Page* saves the shown version as one HTML file. Whoever gets it opens it in any browser, on a computer or a phone, without Open Maker and without the internet.

- **What they see.** The shape in 3D, to turn and to come closer to, with its colours. Each joint that one moves by hand has a slider, and joints that others drive go along. Every part can be hidden, and lights up when one points at its name.
- **What is in the file.** The name of the design, the names, colours and joints of its parts, the triangles of this one version, and a small script that draws them (`web/src/share`, with [three.js](https://threejs.org)). Not the program of the design, not the talk with your AI, not your files, and nothing about you or your computer.
- **It asks nobody for anything.** The page loads nothing from the internet and sends nothing. So it also works from a USB stick, or as an attachment.
- **How large.** About 0.6 MB for the script, and the shape on top: a small print is under 1 MB, a machine of a thousand parts about 10 MB.

## What it doesn't do

- **No link.** Open Maker runs on your own computer, so there is no address that somebody else could open. The file is what you send.
- **Nothing can be changed in it.** No sizes, no versions, no tests: those need the program, which stays with you.
- **Cords and bands** stand as they are drawn, and don't follow the joints.
- **An old browser** that can't unpack the shape says so. Any browser of the last three years can.
