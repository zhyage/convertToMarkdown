# toMarkdown Server

HTTP server for converting documents to Markdown.

## Supported Formats

PDF, DOCX, PPTX, XLSX, images (JPG/PNG/TIFF), EPUB, HTML

## Quick Deploy

```bash
# 1. Clone marker (if not already present)
cd /path/to && git clone --depth 1 https://github.com/datalab-to/marker.git

# 2. Run setup
cd /path/to/tomarkdown-server
bash setup.sh

# 3. Start
bash start.sh
```

Open `http://<host>:8099` in browser.

## API

### POST /convert

Upload files, return ZIP containing Markdown + metadata + images.

```bash
curl -F "files=@paper.pdf" -F "files=@slides.pptx" -F "force_ocr=false" \
     http://localhost:8099/convert -o converted.zip
```

### GET /health

```bash
curl http://localhost:8099/health
```

## Requirements

- Linux (Ubuntu/Debian recommended)
- Python 3.10+
- ~10 GB disk (models)
- GPU optional (CPU works for digital PDFs; scanned PDFs need GPU)

## Notes

- Model download happens on first conversion (~3 GB, ~5 min)
- Models cached at `~/.cache/datalab/models/`
- Each conversion creates a fresh `PdfConverter`; models are shared in memory
- ZIP includes: `{filename}.md`, `{filename}_meta.json`, and extracted images
