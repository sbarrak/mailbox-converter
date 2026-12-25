/**
 * pst-writer: create Outlook PST files (Unicode PST) in JavaScript.
 *
 *   const sink = new MemorySink();
 *   const store = new PstStore(sink, 'My mail');
 *   store.addMessage(store.folder('Inbox'), message);
 *   store.finish();
 *   const blob = sink.blob();
 */
export { PstStore } from './store.js';
export { MemorySink, FileSink, setRandom } from './bytes.js';
export { MAX_FILE, PstTooBig, PstEntryTooBig } from './ndb.js';
//# sourceMappingURL=index.js.map