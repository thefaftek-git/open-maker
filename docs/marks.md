# Draw on the view

Press *Mark*, the pen in the bar under the design, and draw on the view with the mouse, a finger or a pen: a ring around a corner, an arrow at an edge. Then say what you mean, such as “make this bit thicker”. With your next message your AI gets a picture of the view as you see it, with your lines on it.

- **While the pen is in your hand,** a drag draws a line and doesn't turn the design. *Undo* takes the last line away, as do the keys for it, and *Clear* all of them. *Done* or Escape puts the pen down, and the lines stay.
- **In the message box** a card “Marked view.png” says that the picture goes along. Its cross takes it away, and the lines with it.
- **When the message is sent,** the lines are gone.
- **The lines lie on the screen and not on the design.** So they are only true for the view that you drew them on. When the view moves, because you turn it, press *Reset view*, or open the chat beside it, the lines leave it, and the picture of how it was is put into the message box. Nothing is lost that way, also on a phone, where the chat moves the view when it opens. Take the card away if you don't want it. To show a second place, turn the design and draw again: both pictures go along.
- **The pen is red,** with a rim in the colour of the page, in the light look and in the dark one, so that it shows on any plastic.
- **What your AI gets** is a PNG with at most 1600 dots on its longer side (`web/src/viewer/marks.ts`), like any picture that you add with the plus. It is told that such a picture is your view with lines by your hand, and that the lines are no part of the design (`open_maker/ai/instructions.md`).

## What it doesn't do

- **The lines are a picture and nothing more.** Open Maker doesn't work out which edge or face they touch: your AI looks at the picture, as you would. When the exact place matters, use *Point at a spot*, which gives it the numbers.
- **Only the 3D view is in the picture.** The numbers of *Measure* and of a cut, and the cards that lie over the view, are not.
- **One pen.** There is no other colour, no eraser and no writing.
