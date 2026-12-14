import os
import re
import time
import uuid
from collections import defaultdict

from flask import Flask, request, jsonify, abort, Response

# Vercel Blob SDK (اختياري — يعمل تلقائياً إذا كان Blob مربوطاً)
try:
    from vercel_blob import put as blob_put
    HAS_BLOB = True
except Exception:
    blob_put = None
    HAS_BLOB = False

app = Flask(__name__)

# ===== الإعدادات =====
BLOB_TOKEN = os.environ.get('BLOB_READ_WRITE_TOKEN', '')
USE_BLOB = HAS_BLOB and bool(BLOB_TOKEN)

# على Vercel: القرص للقراءة فقط ما عدا /tmp
IS_VERCEL = bool(os.environ.get('VERCEL'))
DEFAULT_DIR = '/tmp/amc_scripts' if IS_VERCEL else 'scripts'
UPLOAD_DIR = os.environ.get('UPLOAD_DIR', DEFAULT_DIR)

if not USE_BLOB:
    try:
        os.makedirs(UPLOAD_DIR, exist_ok=True)
    except OSError:
        UPLOAD_DIR = '/tmp/amc_scripts'
        try:
            os.makedirs(UPLOAD_DIR, exist_ok=True)
        except OSError:
            pass

MAX_SIZE     = int(os.environ.get('MAX_SIZE', 1024 * 1024))   # 1MB
RATE_LIMIT_N = int(os.environ.get('RATE_LIMIT', 20))
RATE_WINDOW  = int(os.environ.get('RATE_WINDOW', 60))

ID_PATTERN = re.compile(r'^[a-f0-9]{12}$')
RATE_LIMIT = defaultdict(list)


def check_rate(ip: str) -> bool:
    now = time.time()
    RATE_LIMIT[ip] = [t for t in RATE_LIMIT[ip] if now - t < RATE_WINDOW]
    if len(RATE_LIMIT[ip]) >= RATE_LIMIT_N:
        return False
    RATE_LIMIT[ip].append(now)
    return True


# ===== HTML الواجهة =====
INDEX_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AMC HOSTING</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }

  html, body {
    background: #000;
    color: #e8e8f0;
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    min-height: 100vh;
    overflow-x: hidden;
  }

  body::before {
    content: '';
    position: fixed;
    inset: 0;
    background:
      radial-gradient(circle at 85% 15%, rgba(123, 92, 255, 0.15), transparent 45%),
      radial-gradient(circle at 15% 85%, rgba(255, 0, 128, 0.08), transparent 45%);
    pointer-events: none;
    z-index: 0;
  }

  .container {
    position: relative;
    z-index: 1;
    max-width: 560px;
    margin: 0 auto;
    padding: 40px 24px 60px;
  }

  .header { text-align: right; margin-bottom: 36px; }

  .amc-logo {
    font-size: 5rem;
    font-weight: 900;
    letter-spacing: 4px;
    color: #7b5cff;
    line-height: 1;
    text-shadow:
      0 1px 0 #5f44d6, 0 2px 0 #5f44d6, 0 3px 0 #4e37b8, 0 4px 0 #4e37b8,
      0 5px 0 #3d2b9a, 0 6px 0 #3d2b9a, 0 7px 0 #2c1f7c, 0 8px 0 #2c1f7c,
      0 10px 18px rgba(123, 92, 255, 0.55),
      0 14px 30px rgba(123, 92, 255, 0.35);
    transform: perspective(600px) rotateX(12deg);
    transform-origin: right center;
    display: inline-block;
    user-select: none;
  }

  .hosting {
    font-size: 1.4rem;
    font-weight: 600;
    color: #ffffff;
    letter-spacing: 3px;
    margin-top: 10px;
    text-shadow: 0 2px 8px rgba(123, 92, 255, 0.5);
  }

  .upload-box {
    width: 100%;
    aspect-ratio: 1 / 1;
    max-width: 340px;
    margin: 0 auto 24px;
    background: linear-gradient(145deg, #0a0a12, #05050a);
    border: 2px dashed #333;
    border-radius: 20px;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    transition: all 0.25s ease;
    position: relative;
    overflow: hidden;
  }

  .upload-box::before {
    content: '';
    position: absolute;
    inset: 0;
    background: radial-gradient(circle at center, rgba(123, 92, 255, 0.08), transparent 70%);
    opacity: 0;
    transition: opacity 0.25s;
  }

  .upload-box:hover {
    border-color: #7b5cff;
    box-shadow:
      0 0 0 1px rgba(123, 92, 255, 0.4),
      0 0 30px rgba(123, 92, 255, 0.35),
      inset 0 0 30px rgba(123, 92, 255, 0.08);
    transform: translateY(-2px);
  }

  .upload-box:hover::before { opacity: 1; }

  .upload-box.dragover {
    border-color: #b399ff;
    background: linear-gradient(145deg, #12082a, #0a0518);
    box-shadow:
      0 0 0 2px rgba(179, 153, 255, 0.6),
      0 0 45px rgba(123, 92, 255, 0.55);
  }

  .upload-box.has-file {
    border-style: solid;
    border-color: #7b5cff;
    background: linear-gradient(145deg, #0f0a24, #0a0618);
  }

  .upload-icon {
    font-size: 3.5rem;
    margin-bottom: 12px;
    filter: drop-shadow(0 0 12px rgba(123, 92, 255, 0.6));
    transition: transform 0.25s;
  }

  .upload-box:hover .upload-icon { transform: scale(1.1) translateY(-4px); }

  .upload-text {
    color: #888;
    font-size: 0.95rem;
    font-weight: 500;
    text-align: center;
    padding: 0 20px;
  }

  .upload-file {
    margin-top: 10px;
    color: #7b5cff;
    font-family: monospace;
    font-size: 0.85rem;
    font-weight: 600;
    max-width: 90%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    padding: 0 20px;
  }

  .confirm-btn {
    display: block;
    width: 100%;
    max-width: 340px;
    margin: 0 auto;
    padding: 14px 20px;
    background: linear-gradient(135deg, #7b5cff, #5a3fd6);
    color: #fff;
    border: none;
    border-radius: 12px;
    font-size: 1rem;
    font-weight: 700;
    letter-spacing: 2px;
    cursor: pointer;
    transition: all 0.2s;
    box-shadow:
      0 4px 20px rgba(123, 92, 255, 0.4),
      inset 0 1px 0 rgba(255, 255, 255, 0.2);
  }

  .confirm-btn:hover:not(:disabled) {
    transform: translateY(-2px);
    box-shadow:
      0 8px 30px rgba(123, 92, 255, 0.6),
      inset 0 1px 0 rgba(255, 255, 255, 0.25);
  }

  .confirm-btn:active:not(:disabled) { transform: translateY(0); }
  .confirm-btn:disabled { opacity: 0.5; cursor: not-allowed; box-shadow: none; }

  .status {
    text-align: center;
    color: #888;
    font-size: 0.85rem;
    margin-top: 16px;
    min-height: 20px;
  }
  .status.error { color: #ff5c8a; }
  .status.success { color: #7bff9e; }

  .output-wrap {
    display: none;
    margin-top: 20px;
    background: linear-gradient(145deg, #0a0a12, #05050a);
    border: 1px solid #7b5cff;
    border-radius: 14px;
    padding: 16px;
    box-shadow: 0 0 25px rgba(123, 92, 255, 0.2);
  }

  .output-wrap.show { display: block; animation: fadeIn 0.4s ease; }

  @keyframes fadeIn {
    from { opacity: 0; transform: translateY(10px); }
    to   { opacity: 1; transform: translateY(0); }
  }

  .output-label {
    font-size: 0.75rem;
    color: #7b5cff;
    letter-spacing: 2px;
    font-weight: 700;
    margin-bottom: 10px;
  }

  .output-code {
    font-family: 'Consolas', 'Monaco', monospace;
    font-size: 0.8rem;
    color: #c8c8d8;
    white-space: pre-wrap;
    word-break: break-all;
    background: #000;
    padding: 12px;
    border-radius: 8px;
    border: 1px solid #1a1a2a;
    direction: ltr;
    text-align: left;
  }

  .copy-btn {
    display: block;
    width: 100%;
    margin-top: 12px;
    padding: 10px;
    background: #1a1a2a;
    color: #7b5cff;
    border: 1px solid #7b5cff;
    border-radius: 8px;
    font-size: 0.85rem;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.2s;
  }

  .copy-btn:hover { background: #7b5cff; color: #fff; }

  @media (max-width: 480px) {
    .amc-logo { font-size: 3.8rem; }
    .hosting { font-size: 1.1rem; }
    .container { padding: 24px 16px 40px; }
  }
</style>
</head>
<body>
  <div class="container">
    <div class="header">
      <div class="amc-logo">AMC</div>
      <div class="hosting">HOSTING🫦</div>
    </div>

    <div class="upload-box" id="uploadBox">
      <div class="upload-icon">📁</div>
      <div class="upload-text" id="uploadText">اضغط لرفع ملف .lua</div>
      <div class="upload-file" id="fileName"></div>
    </div>
    <input type="file" id="fileInput" accept=".lua,.txt,text/plain" style="display:none">

    <button class="confirm-btn" id="confirmBtn" onclick="upload()" disabled>CONFIRM</button>

    <div class="status" id="status"></div>

    <div class="output-wrap" id="outputWrap">
      <div class="output-label">OUTPUT</div>
      <div class="output-code" id="outputCode"></div>
      <button class="copy-btn" onclick="copyOut()">📋 نسخ الكود</button>
    </div>
  </div>

<script>
  const uploadBox  = document.getElementById('uploadBox');
  const fileInput  = document.getElementById('fileInput');
  const fileName   = document.getElementById('fileName');
  const uploadText = document.getElementById('uploadText');
  const confirmBtn = document.getElementById('confirmBtn');
  const status     = document.getElementById('status');
  const outputWrap = document.getElementById('outputWrap');
  const outputCode = document.getElementById('outputCode');

  let currentContent = '';

  uploadBox.addEventListener('click', () => fileInput.click());
  fileInput.addEventListener('change', e => {
    const f = e.target.files[0];
    if (f) readFile(f);
  });

  ['dragenter', 'dragover'].forEach(ev => {
    uploadBox.addEventListener(ev, e => {
      e.preventDefault();
      uploadBox.classList.add('dragover');
    });
  });
  ['dragleave', 'drop'].forEach(ev => {
    uploadBox.addEventListener(ev, e => {
      e.preventDefault();
      uploadBox.classList.remove('dragover');
    });
  });
  uploadBox.addEventListener('drop', e => {
    const f = e.dataTransfer.files[0];
    if (f) readFile(f);
  });

  function readFile(f) {
    const reader = new FileReader();
    reader.onload = () => {
      currentContent = reader.result;
      fileName.textContent = f.name;
      uploadText.textContent = 'اضغط لتغيير الملف';
      uploadBox.classList.add('has-file');
      confirmBtn.disabled = false;
      setStatus('✅ تم تحميل الملف، اضغط CONFIRM', 'success');
      outputWrap.classList.remove('show');
    };
    reader.onerror = () => setStatus('❌ فشل قراءة الملف', 'error');
    reader.readAsText(f);
  }

  function setStatus(text, type = '') {
    status.textContent = text;
    status.className = 'status' + (type ? ' ' + type : '');
  }

  async function upload() {
    if (!currentContent.trim()) {
      setStatus('⚠️ الملف فارغ!', 'error');
      return;
    }

    confirmBtn.disabled = true;
    setStatus('⏳ جاري الرفع...');

    try {
      const res = await fetch('/upload', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content: currentContent })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));

      // blob: data.url مباشرة | local: origin + data.path
      const fullUrl = data.url || (window.location.origin + data.path);
      const code =
`local AMC = "${fullUrl}"
local source = game:HttpGet(AMC, true)
loadstring(source)()`;

      outputCode.textContent = code;
      outputWrap.classList.add('show');
      setStatus('✅ تم الرفع بنجاح!', 'success');
    } catch (e) {
      setStatus('❌ فشل الرفع: ' + e.message, 'error');
    } finally {
      confirmBtn.disabled = false;
    }
  }

  function copyOut() {
    navigator.clipboard.writeText(outputCode.textContent).then(() => {
      setStatus('📋 تم نسخ الكود!', 'success');
    });
  }
</script>
</body>
</html>
"""


# ===== Routes =====
@app.route('/')
def index():
    return Response(INDEX_HTML, content_type='text/html; charset=utf-8')


@app.route('/health')
def health():
    return jsonify({
        'status': 'ok',
        'service': 'AMC HOSTING',
        'storage': 'vercel-blob' if USE_BLOB else 'local-filesystem',
        'blob_sdk': HAS_BLOB,
        'blob_token_set': bool(BLOB_TOKEN),
    })


@app.route('/test.lua')
def test_lua():
    return Response('print("AMC HOSTING works!")',
                    content_type='text/plain; charset=utf-8')


@app.route('/upload', methods=['POST'])
def upload():
    ip = (request.headers.get('X-Forwarded-For', request.remote_addr) or '')
    ip = ip.split(',')[0].strip()

    if not check_rate(ip):
        return jsonify({'error': 'rate limit exceeded'}), 429

    if request.is_json:
        content = (request.get_json(silent=True) or {}).get('content', '')
    else:
        content = request.form.get('content', '')

    if not content or not content.strip():
        return jsonify({'error': 'empty script'}), 400

    if len(content.encode('utf-8')) > MAX_SIZE:
        return jsonify({'error': f'too large (max {MAX_SIZE} bytes)'}), 413

    script_id = uuid.uuid4().hex[:12]

    # ===== Vercel Blob =====
    if USE_BLOB:
        try:
            resp = blob_put(
                f'amc/{script_id}.lua',
                content.encode('utf-8'),
                options={
                    'access': 'public',
                    'addRandomSuffix': False,
                    'contentType': 'text/plain; charset=utf-8',
                }
            )
            url = resp.get('url') if isinstance(resp, dict) else getattr(resp, 'url', None)
            if not url:
                raise RuntimeError('blob response has no url')
            return jsonify({'id': script_id, 'url': url})
        except Exception as e:
            return jsonify({'error': f'blob upload failed: {e}'}), 500

    # ===== Fallback: تخزين محلي (للتجربة المحلية / Render) =====
    try:
        path = os.path.join(UPLOAD_DIR, f'{script_id}.lua')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(content)
    except OSError:
        return jsonify({
            'error': 'storage unavailable: connect Vercel Blob in dashboard '
                     '(Storage -> Blob -> Connect Project) then redeploy'
        }), 500

    return jsonify({'id': script_id, 'path': f'/s/{script_id}'})


@app.route('/s/<script_id>')
def serve_script(script_id):
    if not ID_PATTERN.match(script_id):
        abort(404)
    path = os.path.join(UPLOAD_DIR, f'{script_id}.lua')
    if not os.path.exists(path):
        abort(404)

    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()

    resp = Response(content, content_type='text/plain; charset=utf-8')
    resp.headers['Access-Control-Allow-Origin'] = '*'
    resp.headers['Cache-Control'] = 'public, max-age=3600'
    return resp


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port)
