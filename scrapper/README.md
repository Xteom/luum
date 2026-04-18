# INEGI bulk scraper

This project targets the bulk-download page at [https://www.inegi.org.mx/app/descarga/default.html](https://www.inegi.org.mx/app/descarga/default.html).

The scraper does not rely on scraping the visible result cards one by one. Instead, it uses the page's six bulk-download manifests:

- `DENUE`
- `Indicadores`
- `INV`
- `Microdatos`
- `Tabulados`
- `Sala de prensa`

Each bulk download is a ZIP. Inside each ZIP there is usually an XML manifest with `<Archivo>` entries, and those URLs point to the real data files. That is the correct path if you want everything exposed by this page.

## What it produces

Running the collector creates:

- `output/manifests/`: the downloaded ZIP manifests
- `output/extracted_manifests/`: the extracted XML files
- `output/parsed_manifests/`: per-category URL lists and summaries
- `output/reports/all_urls.txt`: every unique `<Archivo>` URL found
- `output/reports/summary.json`: high-level counts and SHA-256 hashes
- `output/reports/page_assets.json`: direct links found on the page itself
- `output/reports/page_snapshot.html`: saved HTML snapshot of the landing page
- `output/downloads/`: actual downloaded data files if `--download-files` is enabled

## Install

```bash
python3 -m pip install -r requirements.txt
python3 -m playwright install chromium
```

## Run

Collect manifests and extract every `<Archivo>` URL:

```bash
python3 inegi_scraper.py collect --output-dir output
```

Collect manifests and also download every referenced data file:

```bash
python3 inegi_scraper.py collect --output-dir output --download-files --workers 4
```

Open the browser while debugging selectors:

```bash
python3 inegi_scraper.py collect --headed
```

Download again later from the saved URL list:

```bash
python3 inegi_scraper.py download output/reports/all_urls.txt --output-dir output/downloads --workers 4
```

## Notes

- Downloading everything may take a long time and a lot of disk space.
- Keep `--workers` conservative. Hitting the host too aggressively is unnecessary and more likely to fail.
- The collector first tries to resolve ZIP links directly from the page DOM. If the page does not expose a direct ZIP `href`, it falls back to a browser-driven download click.
- The raw XML manifests are preserved on disk, so you keep the source metadata even if you only care about the files referenced by `<Archivo>`.

## Offline test

```bash
python3 -m unittest discover -s tests
```
