// jsdom has no canvas. It also gives nothing, but writes a long message each time (#245).
HTMLCanvasElement.prototype.getContext = () => null;
