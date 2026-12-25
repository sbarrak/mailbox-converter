#!/usr/bin/env python3
import http.server, json, os, pathlib, shutil, subprocess, tempfile, threading, time, uuid, webbrowser, zipfile
from urllib.parse import urlparse

BASE = pathlib.Path(__file__).resolve().parent
TEMP = pathlib.Path(tempfile.mkdtemp(prefix='mailbox-converter-'))
JOBS = {}
LOCK = threading.Lock()
READPST = shutil.which('readpst') or ('/opt/homebrew/bin/readpst' if pathlib.Path('/opt/homebrew/bin/readpst').exists() else None)

def convert(job, source, filename):
    destination = pathlib.Path.home() / 'Downloads' / 'export eml'
    out = None
    try:
        if not READPST: raise RuntimeError('The readpst utility was not found. Install it with: brew install libpst')
        destination.mkdir(parents=True, exist_ok=True)
        name = pathlib.Path(filename).name
        name = name[:-4] if name.lower().endswith('.pst') else name
        name = name.strip(' .') or 'Converted mail'
        out = destination / name
        counter = 2
        while True:
            try: out.mkdir(); break
            except FileExistsError:
                out = destination / (name + ' (' + str(counter) + ')'); counter += 1
        result = subprocess.run([READPST, '-e', '-8', '-t', 'e', '-o', str(out), str(source)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if result.returncode: raise RuntimeError('The PST could not be converted. It may be damaged, encrypted, or unsupported. ' + result.stdout[-1200:])
        files = [p for p in out.rglob('*') if p.is_file() and p.suffix.lower() == '.eml']
        if not files: raise RuntimeError('No email messages were found in this PST file.')
        with LOCK: JOBS[job].update(status='done', count=len(files), folder=str(out))
    except Exception as e:
        if out is not None: shutil.rmtree(out, ignore_errors=True)
        with LOCK: JOBS[job].update(status='error', error=str(e))
    finally:
        source.unlink(missing_ok=True)

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args): pass
    def respond(self, code, data, content_type='application/json'):
        if isinstance(data, str): data = data.encode()
        self.send_response(code); self.send_header('Content-Type', content_type); self.send_header('Content-Length', str(len(data))); self.send_header('Cache-Control', 'no-store'); self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        path = urlparse(self.path).path
        if path == '/': return self.respond(200, (BASE/'index.html').read_bytes(), 'text/html; charset=utf-8')
        parts = path.strip('/').split('/')
        if len(parts) == 2 and parts[0] in ('status','download'):
            job = parts[1]
            with LOCK: info = JOBS.get(job, {}).copy()
            if not info: return self.respond(404, '{}')
            if parts[0] == 'status': return self.respond(200, json.dumps(info))
            archive = TEMP / job / 'converted-emails.zip'
            if info.get('status') != 'done' or not archive.exists(): return self.respond(404, '{}')
            self.send_response(200); self.send_header('Content-Type','application/zip'); self.send_header('Content-Disposition','attachment; filename="converted-emails.zip"'); self.send_header('Content-Length',str(archive.stat().st_size)); self.end_headers()
            with archive.open('rb') as f: shutil.copyfileobj(f, self.wfile)
            return
        self.respond(404, '{}')
    def do_POST(self):
        if self.path != '/convert': return self.respond(404, '{}')
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if size <= 0: return self.respond(400, json.dumps({'error':'Choose a PST file first.'}))
            job = uuid.uuid4().hex; folder = TEMP/job; folder.mkdir(); source = folder/'input.pst'
            with source.open('wb') as f:
                remaining = size
                while remaining:
                    chunk = self.rfile.read(min(1024*1024, remaining))
                    if not chunk: raise RuntimeError('Upload was interrupted.')
                    f.write(chunk); remaining -= len(chunk)
            with LOCK: JOBS[job] = {'status':'converting'}
            filename = bytes.fromhex(self.headers.get('X-Filename-Hex', '')).decode('utf-8')
            threading.Thread(target=convert, args=(job,source,filename), daemon=True).start()
            self.respond(200, json.dumps({'job':job}))
        except Exception as e: self.respond(500, json.dumps({'error':str(e)}))

if __name__ == '__main__':
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    url = 'http://127.0.0.1:%d/' % server.server_port
    print('Mailbox Converter is running at', url, flush=True)
    threading.Timer(.5, lambda: webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); shutil.rmtree(TEMP, ignore_errors=True)
