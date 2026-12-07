import type { Box } from '../../shared/stage';

/** Read the bar once so chip placement also sees printed words and unrecognised marks. */
export async function scanInk(url: string, [left, top, right, bottom]: Box) {
  const src = new URL(url, window.location.href);
  let blob: Blob;
  if (src.protocol === 'scorista:' && window.scorista?.flow) {
    const [, , documentId, page] = src.pathname.split('/');
    const response = await window.scorista.flow.get(documentId, '/pages/' + page + '/image');
    if (response.status !== 200) throw Error('Page unavailable');
    blob = new Blob([response.body], { type: 'image/png' });
  } else {
    blob = await (await fetch(src)).blob();
  }
  const x = Math.floor(left), y = Math.floor(top);
  const width = Math.ceil(right) - x, height = Math.ceil(bottom) - y;
  const bitmap = await createImageBitmap(blob, x, y, width, height);
  const ctx = new OffscreenCanvas(width, height).getContext('2d')!;
  ctx.drawImage(bitmap, 0, 0);
  bitmap.close();
  const { data } = ctx.getImageData(0, 0, width, height);
  return ([l, t, r, b]: Box) => {
    const endX = Math.min(width, Math.ceil(r) - x);
    const endY = Math.min(height, Math.ceil(b) - y);
    for (let row = Math.max(0, Math.floor(t) - y); row < endY; row++) {
      for (let col = Math.max(0, Math.floor(l) - x); col < endX; col++) {
        const i = 4 * (row * width + col);
        if (data[i + 3] > 128 && data[i] < 128) return true;
      }
    }
    return false;
  };
}
