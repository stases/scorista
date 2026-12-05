// Compressed MusicXML (.mxl): a ZIP archive with the `mimetype` entry first and stored, META-INF/container.xml naming
// the score, and the score itself, deflated (MusicXML 4.0, "Compressed MusicXML files").

import { crc32, deflateRawSync } from 'node:zlib';

const MIMETYPE = 'application/vnd.recordare.musicxml';
const SCORE = 'score.musicxml';
const CONTAINER = `<?xml version="1.0" encoding="UTF-8"?>
<container>
  <rootfiles>
    <rootfile full-path="${SCORE}" media-type="application/vnd.recordare.musicxml+xml"/>
  </rootfiles>
</container>
`;

interface Entry {
  name: Buffer;
  data: Buffer;
  stored: Buffer;
  method: number;
  crc: number;
  offset: number;
}

export function mxl(musicxml: string | Buffer, date = new Date()): Buffer {
  const time = ((date.getHours() << 11) | (date.getMinutes() << 5) | (date.getSeconds() >> 1)) & 0xffff;
  const day = (((date.getFullYear() - 1980) << 9) | ((date.getMonth() + 1) << 5) | date.getDate()) & 0xffff;
  const files: [string, Buffer, boolean][] = [
    ['mimetype', Buffer.from(MIMETYPE, 'ascii'), false],
    ['META-INF/container.xml', Buffer.from(CONTAINER, 'utf8'), true],
    [SCORE, typeof musicxml === 'string' ? Buffer.from(musicxml, 'utf8') : musicxml, true],
  ];
  const parts: Buffer[] = [];
  const entries: Entry[] = [];
  let offset = 0;
  for (const [name, data, deflate] of files) {
    const stored = deflate ? deflateRawSync(data, { level: 9 }) : data;
    const entry: Entry = { name: Buffer.from(name, 'utf8'), data, stored, method: deflate ? 8 : 0, crc: crc32(data), offset };
    const head = Buffer.alloc(30);
    head.writeUInt32LE(0x04034b50, 0);
    head.writeUInt16LE(20, 4);
    head.writeUInt16LE(0x0800, 6); // names in UTF-8
    head.writeUInt16LE(entry.method, 8);
    head.writeUInt16LE(time, 10);
    head.writeUInt16LE(day, 12);
    head.writeUInt32LE(entry.crc, 14);
    head.writeUInt32LE(stored.length, 18);
    head.writeUInt32LE(data.length, 22);
    head.writeUInt16LE(entry.name.length, 26);
    head.writeUInt16LE(0, 28);
    parts.push(head, entry.name, stored);
    offset += head.length + entry.name.length + stored.length;
    entries.push(entry);
  }
  const start = offset;
  for (const e of entries) {
    const head = Buffer.alloc(46);
    head.writeUInt32LE(0x02014b50, 0);
    head.writeUInt16LE(20, 4);
    head.writeUInt16LE(20, 6);
    head.writeUInt16LE(0x0800, 8);
    head.writeUInt16LE(e.method, 10);
    head.writeUInt16LE(time, 12);
    head.writeUInt16LE(day, 14);
    head.writeUInt32LE(e.crc, 16);
    head.writeUInt32LE(e.stored.length, 20);
    head.writeUInt32LE(e.data.length, 24);
    head.writeUInt16LE(e.name.length, 28);
    head.writeUInt32LE(e.offset, 42);
    parts.push(head, e.name);
    offset += head.length + e.name.length;
  }
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(entries.length, 8);
  end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(offset - start, 12);
  end.writeUInt32LE(start, 16);
  parts.push(end);
  return Buffer.concat(parts);
}
