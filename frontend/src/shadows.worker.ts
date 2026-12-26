import { cellsBelow, type Grid, paint, readGrid, shade } from "./shadows";

// On its own, so that the map stays smooth while the shadows are calculated.
let grid: Grid;
let cells: Int32Array;

onmessage = ({ data }: MessageEvent<ArrayBuffer | number>) => {
  if (typeof data !== "number") {
    grid = readGrid(data);
    cells = cellsBelow(grid);
    return;
  }
  const shadows = shade(grid, new Date(data));
  const picture = shadows && paint(shadows, cells);
  postMessage(picture, { transfer: picture ? [picture.buffer] : [] });
};
