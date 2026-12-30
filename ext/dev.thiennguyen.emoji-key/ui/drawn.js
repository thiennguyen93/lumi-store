// What this macOS can draw. An emoji newer than it comes out as a box, or as
// its parts side by side, two or three times as wide; and so does a skin tone
// newer than it on an emoji that is old (👯 and 🤼 had none until Emoji 17).

import { ALL } from "./search.js";

const canvas = document.createElement("canvas");
canvas.width = canvas.height = 24;
const pen = canvas.getContext("2d", { willReadFrequently: true });
pen.font = '18px "Apple Color Emoji"';
pen.textBaseline = "top";
const most = pen.measureText("😀").width * 1.4;

/** Whether `emoji` comes out as one picture and not as its parts. */
const isOne = (emoji) => pen.measureText(emoji).width <= most;

/** `emoji` drawn in `ink`, which only what is not an emoji takes. */
function pixels(emoji, ink) {
  pen.clearRect(0, 0, 24, 24);
  pen.fillStyle = ink;
  pen.fillText(emoji, 0, 2);
  return pen.getImageData(0, 0, 24, 24).data;
}

/** Whether `emoji` is drawn at all: one picture, and not a box. A box comes out
 *  in the ink it is drawn with, an emoji in colors of its own, which may be all
 *  gray (🩶). */
export function drawable(emoji) {
  if (!isOne(emoji)) return false;
  const [red, blue] = [pixels(emoji, "#f00"), pixels(emoji, "#00f")];
  return red.some((value) => value) && red.every((value, at) => value === blue[at]);
}

/** The first tone of each emoji whose tones cannot be drawn. From here on
 *  those have none, in every page that reads this: they are shown and put in
 *  as they are, and no tone is offered for them. */
export const untoned = ALL.filter((one) => one.tones.length && !one.tones.every(isOne)).map((one) => {
  const [first] = one.tones;
  one.tones = [];
  return first;
});
