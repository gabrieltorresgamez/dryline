import { cellsBelow, type Grid, paint, readGrid, shade } from "./shadows";

// On its own, so that the map stays smooth while the shadows are calculated.
let grid: Grid;
let cells: Int32Array;

onmessage = ({ data }: MessageEvent<ArrayBuffer | [time: number, isDark: boolean]>) => {
  if (data instanceof ArrayBuffer) {
    grid = readGrid(data);
    cells = cellsBelow(grid);
    return;
  }
  const shadows = shade(grid, new Date(data[0]));
  const picture = shadows && paint(shadows, cells, data[1]);
  postMessage(picture, { transfer: picture ? [picture.buffer] : [] });
};
