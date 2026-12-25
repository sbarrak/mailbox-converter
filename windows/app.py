"""Windows conversion frontend; all mail processing stays local."""
import os
from pathlib import Path
import queue
import shutil
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from decimal import Decimal, InvalidOperation

ROOT = Path(__file__).resolve().parent
BACKEND = ROOT / 'Mailbox Converter Backend'
if not BACKEND.is_dir():
    BACKEND = ROOT.parent / 'Mailbox Converter Backend'
sys.path[:0] = [str(BACKEND), str(BACKEND.parent / 'native/vendor-source')]
from batch import convert_batch
from detect import detect_all


class App:
    def __init__(self, root):
        self.root = root
        root.title('Mailbox Converter')
        root.geometry('760x620')
        root.minsize(520, 530)
        self.sources = []
        self.busy = False
        self.events = queue.Queue()
        self.pending = None
        self.mode = tk.StringVar(value='pst')
        self.target = tk.StringVar(value='eml')
        self.package = tk.StringVar(value='single')
        self.size = tk.StringVar(value='1')
        self.unit = tk.StringVar(value='GB')
        self.status = tk.StringVar(value='Choose one or more archives of the same format.')
        self.output = None
        style = ttk.Style(root)
        style.configure('Heading.TLabel', font=('Segoe UI', 22, 'bold'))
        style.configure('Section.TLabel', font=('Segoe UI', 11, 'bold'))
        panel = ttk.Frame(root, padding=24)
        panel.pack(fill='both', expand=True)
        ttk.Label(panel, text='Convert mail archives', style='Heading.TLabel').pack(anchor='w')
        ttk.Label(panel, text='Files are processed locally. Original archives are not changed.').pack(anchor='w', pady=(4, 18))
        formats = ttk.Frame(panel)
        formats.pack(fill='x')
        for col, (title, var, values) in enumerate((
            ('Convert from', self.mode, ('pst', 'zip', 'mbox', 'msg', 'olm', 'ost', 'maildir')),
            ('Convert to', self.target, ('eml', 'pst', 'mbox', 'msg', 'maildir')))):
            formats.columnconfigure(col, weight=1)
            ttk.Label(formats, text=title).grid(row=0, column=col, sticky='w')
            box = ttk.Combobox(formats, textvariable=var, values=values, state='readonly')
            box.grid(row=1, column=col, sticky='ew', padx=(0, 12), pady=(4, 14))
            box.bind('<<ComboboxSelected>>', self.change_format)
            if col == 0:
                self.source_box = box
            else:
                self.target_box = box
        self.hint = ttk.Label(panel, text='Choose files to detect the mailbox format.')
        self.hint.pack(anchor='w')
        output = ttk.LabelFrame(panel, text='Output', padding=12)
        output.pack(fill='x', pady=(12, 12))
        self.radio = []
        for label, value in [('Single archive', 'single'), ('Limit file size', 'split'), ('Uncompressed folder', 'folder')]:
            control = ttk.Radiobutton(output, text=label, value=value, variable=self.package, command=self.refresh)
            control.pack(anchor='w')
            self.radio.append(control)
        limits = ttk.Frame(output)
        limits.pack(fill='x', pady=(8, 0))
        self.entry = ttk.Entry(limits, textvariable=self.size, width=12)
        self.entry.pack(side='left')
        self.units = []
        for unit in ('MB', 'GB'):
            control = ttk.Radiobutton(limits, text=unit, value=unit, variable=self.unit, command=self.refresh)
            control.pack(side='left', padx=6)
            self.units.append(control)
        ttk.Label(limits, text='Maximum per output file').pack(side='left')
        self.size.trace_add('write', lambda *_: self.refresh())
        ttk.Label(panel, text='Selected archives', style='Section.TLabel').pack(anchor='w')
        self.list = tk.Listbox(panel, height=5, selectmode='extended')
        self.list.pack(fill='both', expand=True, pady=6)
        actions = ttk.Frame(panel)
        actions.pack(fill='x')
        self.choose = ttk.Button(actions, text='Add files…', command=self.add)
        self.choose.pack(side='left')
        self.remove = ttk.Button(actions, text='Remove selected', command=self.remove_selected)
        self.remove.pack(side='left', padx=6)
        self.start = ttk.Button(actions, text='Convert…', command=self.run)
        self.start.pack(side='right')
        self.progress = ttk.Progressbar(panel, mode='indeterminate')
        self.progress.pack(fill='x', pady=(12, 4))
        self.label = ttk.Label(panel, textvariable=self.status, wraplength=480)
        self.label.pack(anchor='w')
        self.show = ttk.Button(panel, text='Open output folder', command=self.open_output)
        self.show.pack(anchor='w', pady=4)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.bind('<Return>', lambda _: self.run() if not self.busy and self.valid() else None)
        self.refresh()

        if sys.platform == 'win32':
            from drop import enable
            if enable(root, self.select):
                self.hint.configure(text='Drop mail files, folders or ZIPs here to detect their format.')

    def limit(self):
        try:
            n = Decimal(self.size.get()) * (1_000_000_000 if self.unit.get() == 'GB' else 1_000_000)
            if not n.is_finite() or not 1 <= n <= 2**63 - 1:
                return None
            return int(n)
        except (InvalidOperation, ValueError):
            return None

    def valid(self):
        return bool(self.pending or (self.sources and
            {'zip': 'eml'}.get(self.mode.get(), self.mode.get()) != self.target.get() and
            (self.package.get() != 'split' or self.limit() is not None)))

    def refresh(self):
        locked = self.busy or self.pending is not None
        if self.target.get() == 'pst' and self.package.get() == 'folder':
            self.package.set('single')
        for box in (self.source_box, self.target_box):
            box.configure(state='disabled' if locked else 'readonly')
        for control in self.radio:
            control.configure(state='disabled' if locked else 'normal')
        if self.target.get() == 'pst':
            self.radio[2].configure(state='disabled')
        for control in [self.entry, *self.units]:
            control.configure(state='normal' if not locked and self.package.get() == 'split' else 'disabled')
        self.choose.configure(text='Add folder…' if self.mode.get() == 'maildir' else 'Add files…',
                              state='disabled' if locked else 'normal')
        self.remove.configure(state='disabled' if locked or not self.sources else 'normal')
        self.start.configure(text='Retry save…' if self.pending else 'Convert…',
                             state='normal' if not self.busy and self.valid() else 'disabled')
        self.show.configure(state='normal' if self.output and not self.busy else 'disabled')

    def change_format(self, event):
        if event.widget == self.source_box:
            self.sources.clear()
            self.list.delete(0, 'end')
        self.refresh()

    def add(self):
        if self.mode.get() == 'maildir':
            folder = filedialog.askdirectory()
            names = [folder] if folder else []
        else:
            names = filedialog.askopenfilenames(filetypes=[('Mail archives', '*.zip *.eml *.pst *.ost *.mbox *.msg *.olm'), ('All files', '*.*')])
        self.select(names)

    def select(self, names):
        if self.busy or self.pending or not names:
            return
        try:
            kind = detect_all([*self.sources, *names])
        except Exception as error:
            self.status.set(str(error))
            return
        self.mode.set(kind)
        if self.target.get() == {'zip': 'eml'}.get(kind, kind):
            self.target.set('eml' if kind == 'pst' else 'pst')
        self.status.set('Detected ' + ('EML' if kind == 'zip' else kind.upper()))
        self.output = None
        for name in names:
            if name not in self.sources:
                self.sources.append(name)
                self.list.insert('end', name)
        self.refresh()

    def remove_selected(self):
        for index in reversed(self.list.curselection()):
            self.list.delete(index)
            self.sources.pop(index)
        self.refresh()

    def run(self):
        if self.busy or not self.valid():
            return
        dest = filedialog.askdirectory(title='Choose output folder')
        if not dest:
            return
        dest = Path(dest).resolve()
        if any(dest == Path(p).resolve() or Path(p).resolve() in dest.parents for p in self.sources):
            self.status.set('Choose a destination outside the original archives.')
            return
        self.busy = True
        self.output = None
        self.refresh()
        self.progress.start(12)
        args = (list(self.sources), self.mode.get(), self.target.get(), self.package.get(), self.limit() or 0)
        threading.Thread(target=self.worker, args=(args, dest, self.pending), daemon=True).start()
        self.root.after(70, self.poll)

    def worker(self, args, dest, pending):
        try:
            if pending:
                temp, result, summary = pending
            else:
                temp = tempfile.TemporaryDirectory(prefix='mailbox-converter-')
                result = Path(temp.name) / 'result'
                result.mkdir()
                sources, mode, target, package, limit = args
                try:
                    summary = convert_batch(sources, mode, target, result,
                        node=shutil.which('node') or '', engine=shutil.which('readpst') or '',
                        packaging=package, limit=limit,
                        progress=lambda msg: self.events.put(('progress', msg)))
                except Exception:
                    temp.cleanup()
                    raise
            self.events.put(('progress', 'Saving verified output…'))
            try:
                # Reserve a fresh job-owned directory; never overwrite existing files.
                final = Path(tempfile.mkdtemp(prefix='Converted Mail ', dir=dest))
                try:
                    for item in result.iterdir():
                        target = final / item.name
                        if item.is_dir():
                            shutil.copytree(item, target)
                        else:
                            shutil.copyfile(item, target)
                except Exception:
                    shutil.rmtree(final)
                    raise
            except Exception:
                self.events.put(('retry', (temp, result, summary)))
                return
            temp.cleanup()
            self.events.put(('success', (final, summary)))
        except Exception as error:
            self.events.put(('error', str(error)))

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == 'progress':
                self.status.set(value)
                continue
            self.busy = False
            self.progress.stop()
            if kind == 'success':
                self.pending = None
                self.output, summary = value
                self.status.set(f'Saved {summary["messages"]:,} messages in {summary["parts"]} output(s). '
                                f'Skipped items: {summary["skipped"]}; dates substituted: {summary["undated"]}.')
            elif kind == 'retry':
                self.pending = value
                self.status.set('Could not save. Choose another destination to retry.')
            else:
                self.pending = None
                self.status.set('Conversion failed: ' + value)
            self.refresh()
        if self.busy:
            self.root.after(70, self.poll)

    def open_output(self):
        if self.output:
            os.startfile(str(self.output))

    def close(self):
        if self.busy:
            messagebox.showinfo('Conversion in progress', 'Wait until the current operation finishes.')
            return
        if self.pending and not messagebox.askyesno('Discard unsaved output?', 'The converted files have not been saved. Discard them?'):
            return
        if self.pending:
            self.pending[0].cleanup()
        self.root.destroy()


if __name__ == '__main__':
    root = tk.Tk()
    App(root)
    root.mainloop()
