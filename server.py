#!/usr/bin/env python3
"""tomarkdown HTTP server v2 — upload docs, live progress, ZIP download."""

import argparse, io, os, re, shutil, sys, tempfile, threading, time, uuid, zipfile
from pathlib import Path
from typing import Dict, List

def get_converter():
    from marker.converters.pdf import PdfConverter
    from marker.models import create_model_dict
    from marker.output import save_output
    return PdfConverter, create_model_dict, save_output

_converter = None
_save_output = None

def ensure_models():
    global _converter, _save_output
    if _converter is None:
        PdfConverter, create_model_dict, save_output = get_converter()
        _save_output = save_output
        _converter = PdfConverter(artifact_dict=create_model_dict(), config={})
    return _converter

_tasks: Dict[str, dict] = {}
_tasks_lock = threading.Lock()
TASK_TTL = 3600

class ProgressCapture(io.StringIO):
    def __init__(self, task_id, real_stderr):
        super().__init__()
        self.task_id = task_id
        self.real_stderr = real_stderr
        self._buf = ""
    def write(self, s):
        ret = self.real_stderr.write(s)
        self._buf += s
        if "\n" in self._buf:
            lines = self._buf.split("\n")
            self._buf = lines.pop()
            for line in lines:
                self._process_line(line)
        self.real_stderr.flush()
        return ret
    def flush(self):
        self.real_stderr.flush()
    def _process_line(self, line):
        if "%|" in line or "it/s]" in line or "s/it]" in line:
            m = re.match(r"^(.*?)\s*\d+%", line)
            msg = m.group(1).strip().rstrip(":") if m else line.strip()
            if msg and len(msg) < 120:
                with _tasks_lock:
                    if self.task_id in _tasks:
                        _tasks[self.task_id]["msg"] = msg

def run_conversion(task_id, uploaded_files, force_ocr, use_llm):
    converter = ensure_models()
    converter.config["force_ocr"] = force_ocr
    converter.config["use_llm"] = use_llm
    tmpdir = tempfile.mkdtemp(prefix="tomarkdown_")
    zip_path = os.path.join(tmpdir, "output.zip")
    old_stderr = sys.stderr
    capture = ProgressCapture(task_id, old_stderr)
    sys.stderr = capture
    try:
        with _tasks_lock:
            _tasks[task_id]["msg"] = "Loading models..."
        for fname, content in uploaded_files:
            input_dir = os.path.join(tmpdir, "_inputs")
            os.makedirs(input_dir, exist_ok=True)
            input_path = os.path.join(input_dir, fname)
            with open(input_path, "wb") as f:
                f.write(content)
            with _tasks_lock:
                _tasks[task_id]["msg"] = f"Converting {fname}..."
            rendered = converter(input_path)
            base = Path(fname).stem or "output"
            out_dir = os.path.join(tmpdir, base)
            os.makedirs(out_dir, exist_ok=True)
            shutil.copy2(input_path, os.path.join(out_dir, fname))
            _save_output(rendered, out_dir, base)
        with _tasks_lock:
            _tasks[task_id]["msg"] = "Packing ZIP..."
        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for root, _, filenames in os.walk(tmpdir):
                for fn in filenames:
                    if fn == "output.zip": continue
                    full = os.path.join(root, fn)
                    arcname = os.path.relpath(full, tmpdir)
                    if arcname.startswith("_inputs"): continue
                    zf.write(full, arcname)
        with open(zip_path, "wb") as f:
            f.write(zip_buf.getvalue())
        with _tasks_lock:
            _tasks[task_id]["status"] = "done"
            _tasks[task_id]["zip_path"] = zip_path
            _tasks[task_id]["msg"] = "Complete"
            _tasks[task_id]["finished_at"] = time.time()
    except Exception as e:
        with _tasks_lock:
            _tasks[task_id]["status"] = "error"
            _tasks[task_id]["msg"] = str(e)[:200]
            _tasks[task_id]["finished_at"] = time.time()
        shutil.rmtree(tmpdir, ignore_errors=True)
    finally:
        sys.stderr = old_stderr

from fastapi import FastAPI, File, UploadFile, Form, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

app = FastAPI(title="tomarkdown", version="2.0.0")
UPLOAD_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>tomarkdown</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, sans-serif;
         background: #0d1117; color: #c9d1d9; min-height: 100vh;
         display: flex; justify-content: center; align-items: center; padding: 24px; }
  .card { background: #161b22; border: 1px solid #30363d; border-radius: 12px;
          padding: 40px; max-width: 560px; width: 100%; }
  h1 { font-size: 22px; font-weight: 600; margin-bottom: 4px; color: #f0f6fc; }
  h1 span { color: #58a6ff; }
  .sub { font-size: 13px; color: #8b949e; margin-bottom: 28px; }
  .dropzone { border: 2px dashed #30363d; border-radius: 10px; padding: 36px 24px;
              text-align: center; cursor: pointer; transition: border-color .2s;
              background: #0d1117; margin-bottom: 20px; }
  .dropzone:hover, .dropzone.drag { border-color: #58a6ff; background: #1a2332; }
  .dropzone p { color: #8b949e; font-size: 14px; }
  .dropzone p b { color: #58a6ff; }
  input[type=file] { display: none; }
  .file-list { margin-bottom: 20px; }
  .file-item { display: flex; align-items: center; gap: 8px; padding: 6px 10px;
               background: #0d1117; border: 1px solid #30363d; border-radius: 6px;
               margin-bottom: 6px; font-size: 13px; }
  .file-item .name { flex: 1; color: #c9d1d9; }
  .file-item .remove { color: #f85149; cursor: pointer; font-weight: 700; padding: 0 4px; }
  .options { margin-bottom: 24px; display: flex; gap: 20px; }
  .options label { font-size: 13px; color: #8b949e; display: flex; align-items: center; gap: 6px; cursor: pointer; }
  .options input[type=checkbox] { accent-color: #58a6ff; }
  button { width: 100%; padding: 12px; background: #238636; color: #fff; border: none;
           border-radius: 8px; font-size: 15px; font-weight: 600; cursor: pointer; transition: background .2s; }
  button:hover { background: #2ea043; }
  button:disabled { background: #21262d; color: #484f58; cursor: not-allowed; }
  #progress { margin-top: 16px; }
  .progress-bar { width: 100%; height: 6px; background: #21262d; border-radius: 3px;
                  margin-top: 8px; overflow: hidden; }
  .progress-bar .fill { height: 100%; background: #58a6ff; border-radius: 3px; width: 0%; transition: width .5s; }
  .msg-step { font-size: 13px; color: #8b949e; margin-top: 8px; }
  .msg-ok { color: #3fb950; font-size: 14px; margin-top: 12px; }
  .msg-err { color: #f85149; font-size: 14px; margin-top: 12px; }
  .spinner { display: inline-block; width: 14px; height: 14px; border: 2px solid #30363d;
             border-top-color: #58a6ff; border-radius: 50%; animation: spin .6s linear infinite;
             vertical-align: middle; margin-right: 6px; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .dl-btn { display: inline-block; margin-top: 8px; padding: 8px 20px; background: #238636;
            color: #fff; border-radius: 6px; text-decoration: none; font-size: 14px; font-weight: 600; }
  .dl-btn:hover { background: #2ea043; }
</style>
</head>
<body>
<div class="card">
  <h1><span>tomarkdown</span> Server</h1>
  <p class="sub">Upload documents &rarr; get a ZIP with Markdown, metadata &amp; images</p>
  <div class="dropzone" id="dropzone">
    <p><b>Drop files here</b> or click to browse</p>
    <p style="font-size:12px;margin-top:4px">PDF · DOCX · PPTX · XLSX · EPUB · HTML · Images</p>
  </div>
  <input type="file" id="fileInput" multiple accept=".pdf,.docx,.pptx,.xlsx,.epub,.html,.png,.jpg,.jpeg,.tiff,.bmp">
  <div class="file-list" id="fileList"></div>
  <div class="options">
    <label><input type="checkbox" id="forceOcr"> Force OCR</label>
    <label><input type="checkbox" id="useLlm"> Use LLM</label>
  </div>
  <button id="submitBtn" disabled>Select files to start</button>
  <div id="progress"></div>
</div>
<script>
  const dropzone = document.getElementById('dropzone');
  const fileInput = document.getElementById('fileInput');
  const fileList = document.getElementById('fileList');
  const submitBtn = document.getElementById('submitBtn');
  const progressEl = document.getElementById('progress');
  let files = [], polling = null;
  dropzone.addEventListener('click', () => fileInput.click());
  dropzone.addEventListener('dragover', e => { e.preventDefault(); dropzone.classList.add('drag'); });
  dropzone.addEventListener('dragleave', () => dropzone.classList.remove('drag'));
  dropzone.addEventListener('drop', e => {
    e.preventDefault(); dropzone.classList.remove('drag');
    addFiles(e.dataTransfer.files);
  });
  fileInput.addEventListener('change', () => addFiles(fileInput.files));
  function addFiles(newFiles) {
    for (const f of newFiles) {
      if (!files.some(x => x.name === f.name && x.size === f.size)) files.push(f);
    }
    render();
  }
  function removeFile(idx) { files.splice(idx, 1); render(); }
  function render() {
    fileList.innerHTML = files.map((f, i) =>
      '<div class="file-item"><span class="name">'+f.name+'</span><span style="color:#8b949e;font-size:11px">'+fmtSize(f.size)+'</span><span class="remove" onclick="removeFile('+i+')">X</span></div>'
    ).join('');
    submitBtn.disabled = files.length === 0;
    submitBtn.textContent = files.length ? 'Convert '+files.length+' file'+(files.length>1?'s':'') : 'Select files to start';
  }
  function fmtSize(b) { return b < 1024 ? b+' B' : b < 1048576 ? (b/1024).toFixed(1)+' kB' : (b/1048576).toFixed(1)+' MB'; }
  submitBtn.addEventListener('click', async () => {
    if (!files.length || polling) return;
    submitBtn.disabled = true;
    progressEl.innerHTML = '<div class="msg-step"><span class="spinner"></span>Uploading...</div>';
    const form = new FormData();
    for (const f of files) form.append('files', f);
    form.append('force_ocr', document.getElementById('forceOcr').checked);
    form.append('use_llm', document.getElementById('useLlm').checked);
    try {
      const resp = await fetch('/convert', { method: 'POST', body: form });
      if (!resp.ok) { const err = await resp.json(); throw new Error(err.detail || 'Upload failed'); }
      const data = await resp.json();
      startPolling(data.task_id);
    } catch (e) {
      progressEl.innerHTML = '<div class="msg-err">'+e.message+'</div>';
      submitBtn.disabled = files.length === 0;
    }
  });
  function startPolling(taskId) {
    let stepCount = 0;
    polling = setInterval(async () => {
      try {
        const resp = await fetch('/status/' + taskId);
        const data = await resp.json();
        stepCount++;
        if (data.status === 'error') {
          clearInterval(polling); polling = null;
          progressEl.innerHTML = '<div class="msg-err">Error: '+data.msg+'</div>';
          submitBtn.disabled = files.length === 0;
          return;
        }
        if (data.status === 'done') {
          clearInterval(polling); polling = null;
          progressEl.innerHTML = '<div class="msg-step">Complete &mdash; <span style="color:#3fb950">'+data.msg+'</span></div><div class="progress-bar"><div class="fill" style="width:100%"></div></div><a class="dl-btn" href="/download/'+taskId+'" download>Download ZIP</a>';
          files = []; render(); fileInput.value = '';
          submitBtn.disabled = false;
          return;
        }
        const dots = '.'.repeat((stepCount % 4) + 1);
        progressEl.innerHTML = '<div class="msg-step"><span class="spinner"></span>'+(data.msg || 'Processing')+dots+'</div><div class="progress-bar"><div class="fill" style="width:'+Math.min(stepCount * 3, 90)+'%"></div></div>';
      } catch { /* ignore transient errors */ }
    }, 2000);
  }
</script>
</body>
</html>"""

@app.get("/", response_class=HTMLResponse)
async def upload_page():
    return UPLOAD_PAGE

@app.post("/convert")
async def create_task(files: List[UploadFile] = File(...), force_ocr: bool = Form(False), use_llm: bool = Form(False)):
    if not files:
        raise HTTPException(400, "No files uploaded")
    task_id = uuid.uuid4().hex[:12]
    uploaded = []
    for uf in files:
        content = await uf.read()
        uploaded.append((uf.filename or "upload", content))
    with _tasks_lock:
        _tasks[task_id] = {"status": "processing", "msg": "Queued", "zip_path": None, "created_at": time.time()}
    threading.Thread(target=run_conversion, args=(task_id, uploaded, force_ocr, use_llm), daemon=True).start()
    return JSONResponse({"task_id": task_id})

@app.get("/status/{task_id}")
async def task_status(task_id: str):
    with _tasks_lock:
        task = _tasks.get(task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    resp = {"status": task["status"], "msg": task.get("msg", "")}
    if task["status"] == "done":
        resp["download"] = f"/download/{task_id}"
    return JSONResponse(resp)

@app.get("/download/{task_id}")
async def download(task_id: str):
    with _tasks_lock:
        task = _tasks.get(task_id)
    if not task or not task.get("zip_path") or task["status"] != "done":
        raise HTTPException(404, "Not ready or not found")
    return FileResponse(task["zip_path"], media_type="application/zip", filename="tomarkdown_output.zip")

if __name__ == "__main__":
    import uvicorn
    parser = argparse.ArgumentParser(description="tomarkdown HTTP server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8099)
    args = parser.parse_args()
    print(f"tomarkdown server v2 -> http://{args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port)
