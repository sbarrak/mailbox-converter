import { open, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
import { createInterface } from 'node:readline';
import { FileSink, PstStore } from './writer/index.js';

const [output, name] = process.argv.slice(2);
let sink;

try {
  const handle = await open(join(output, 'Mail.pst'), 'wx', 0o600);
  sink = new FileSink({
    async write({ position, data }) {
      let offset = 0;
      while (offset < data.length) {
        const { bytesWritten } = await handle.write(data, offset, data.length - offset, position + offset);
        if (!bytesWritten) throw new Error('A write to the PST did not complete.');
        offset += bytesWritten;
      }
    },
    async close() {
      await handle.sync();
      await handle.close();
    },
    abort: () => handle.close(),
  });
  const store = new PstStore(sink, name);
  let undated = 0;
  for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
    const record = JSON.parse(line);
    const folder = store.folder(record.folder, 'IPF.Note');
    if (record.kind === 'folder') continue;
    const { sent, attachments, ...message } = record.message;
    const date = new Date(sent ?? 0);
    if (!sent) undated++;
    store.addMessage(folder, {
      ...message,
      sent: date,
      received: date,
      attachments: attachments.map(item => ({ ...item, data: Buffer.from(item.data, 'base64') })),
    });
    await sink.drain();
    if (store.messages % 1000 === 0) console.error(`Packaged ${store.messages} messages.`);
  }
  if (!store.messages) throw new Error('The ZIP archive contains no EML messages.');
  store.finish();
  await sink.close();
  sink = undefined;
  await writeFile(join(output, 'summary.json'), JSON.stringify({ messages: store.messages, undated }), { flag: 'wx', mode: 0o600 });
} catch (error) {
  if (sink) await sink.abort().catch(() => {});
  console.error(error instanceof Error ? error.message : String(error));
  process.exitCode = 1;
}
