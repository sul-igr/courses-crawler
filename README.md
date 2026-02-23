# FIT CVUT Courses Crawler

## PURELY VIBE-CODED - USE AT YOUR OWN RISK

Downloads course pages and files from [courses.fit.cvut.cz](https://courses.fit.cvut.cz) for offline browsing. Handles SSO login automatically and saves only the latest semester run.

## Requirements

- Python 3.9+
- A valid CTU (FIT) account

## Setup

```bash
pip3 install -r requirements.txt
python3 -m playwright install chromium

cp env.example .env
# Open .env and fill in your credentials:
#   FIT_USERNAME=your_username
#   FIT_PASSWORD=your_password
```

## Usage

### 1. Configure courses

Edit the `COURSES` list at the top of `crawl.py`:

```python
COURSES = ["NI-PDP", "NI-MPI"]
```

### 2. Crawl

```bash
python3 crawl.py
```

Pages are saved to `output/COURSE-CODE/` preserving the original URL structure. Files (PDFs, ZIPs, etc.) are saved alongside HTML pages at their original paths. Re-running skips already-downloaded content.

### 3. Post-process for local browsing

```bash
python3 rewrite_links.py
```

This rewrites all absolute URLs to relative local paths and strips SVG blocks from HTML files.

### 4. Browse

```bash
python3 -m http.server 8080 --directory output
open http://localhost:8080
```

## File structure

```
courses-crawler/
├── crawl.py            # main crawler
├── rewrite_links.py    # post-processing for local browsing
├── requirements.txt
├── .env                # credentials (gitignored)
├── env.example         # credentials template
└── output/
    └── NI-PDP/
        ├── index.html
        ├── @B242/          # latest semester run
        │   └── ...
        ├── lectures/
        │   └── index.html
        └── media/
            └── slides.pdf
```

## Notes

- Only the **latest semester run** (`@BXXX`) is crawled — older runs are skipped
- SVGs are stripped from saved HTML to reduce file size
- Links to pages that were not crawled (external sites, older runs) remain pointing to the live site
- Downloaded file types: `pdf zip tar gz xlsx docx pptx tex py c cpp h java sh txt png jpg jpeg gif svg mp4 mp3`

