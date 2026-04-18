#!/usr/bin/env python3
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

try:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - exercised only when Playwright is missing
    PlaywrightTimeoutError = RuntimeError
    sync_playwright = None


DEFAULT_PAGE_URL = "https://www.inegi.org.mx/app/descarga/default.html"
BULK_CATEGORIES = (
    "DENUE",
    "Indicadores",
    "INV",
    "Microdatos",
    "Tabulados",
    "Sala de prensa",
)
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
)
DOWNLOADABLE_EXTENSIONS = {
    ".zip",
    ".xml",
    ".exe",
    ".csv",
    ".json",
    ".txt",
    ".xls",
    ".xlsx",
    ".dbf",
    ".shp",
    ".pdf",
}


@dataclass
class ManifestArtifact:
    category: str
    zip_path: Path
    source_url: str | None
    source_type: str
    xml_paths: list[Path]
    urls: list[str]


def log(message: str) -> None:
    print(message, file=sys.stderr)


def slugify(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip().lower())
    cleaned = cleaned.strip("-")
    return cleaned or "item"


def sanitize_path_part(part: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", part.strip())
    cleaned = cleaned.strip("._")
    return cleaned or "item"


def dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        result.append(value)
    return result


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def extension_from_url(url: str) -> str:
    path = urllib.parse.urlsplit(url).path
    return Path(path).suffix.lower()


def is_downloadable_asset(url: str) -> bool:
    return extension_from_url(url) in DOWNLOADABLE_EXTENSIONS


def is_zip_url(url: str) -> bool:
    return extension_from_url(url) == ".zip"


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True), encoding="utf-8")


def write_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(lines)
    if content:
        content += "\n"
    path.write_text(content, encoding="utf-8")


def sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_obj:
        while True:
            chunk = file_obj.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def build_download_path(download_root: Path, url: str) -> Path:
    parsed = urllib.parse.urlsplit(url)
    path_parts = [sanitize_path_part(parsed.netloc)] + [
        sanitize_path_part(part)
        for part in urllib.parse.unquote(parsed.path).split("/")
        if part
    ]
    if len(path_parts) == 1:
        path_parts.append("index")

    destination = download_root.joinpath(*path_parts)
    if parsed.query:
        query_hash = hashlib.sha1(parsed.query.encode("utf-8")).hexdigest()[:10]
        stem = destination.stem or destination.name
        suffix = destination.suffix
        destination = destination.with_name(f"{stem}_{query_hash}{suffix}")

    return destination


def download_url(
    url: str,
    destination: Path,
    *,
    overwrite: bool,
    timeout: int,
    user_agent: str = DEFAULT_USER_AGENT,
) -> dict[str, Any]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and not overwrite:
        return {
            "url": url,
            "path": str(destination),
            "status": "skipped",
            "bytes": destination.stat().st_size,
        }

    request = urllib.request.Request(url, headers={"User-Agent": user_agent})
    tmp_path = destination.with_name(f"{destination.name}.part")

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            with tmp_path.open("wb") as file_obj:
                shutil.copyfileobj(response, file_obj)
        tmp_path.replace(destination)
        return {
            "url": url,
            "path": str(destination),
            "status": "downloaded",
            "bytes": destination.stat().st_size,
        }
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        if tmp_path.exists():
            tmp_path.unlink()
        return {
            "url": url,
            "path": str(destination),
            "status": "error",
            "error": str(exc),
        }


def extract_zip(zip_path: Path, target_dir: Path) -> list[Path]:
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        archive.extractall(target_dir)
        return [target_dir / member for member in archive.namelist()]


def extract_archivo_urls(xml_path: Path) -> list[str]:
    urls: list[str] = []
    for _event, elem in ET.iterparse(xml_path, events=("end",)):
        tag_name = elem.tag.split("}")[-1].lower()
        if tag_name == "archivo" and elem.text:
            candidate = elem.text.strip()
            if candidate:
                urls.append(candidate)
        elem.clear()
    return dedupe_preserve_order(urls)


def summarize_xml(xml_path: Path, urls: list[str]) -> dict[str, Any]:
    return {
        "xml_path": str(xml_path),
        "sha256": sha256_file(xml_path),
        "archivo_url_count": len(urls),
    }


def dismiss_common_dialogs(page: Any) -> None:
    for label in (
        re.compile(r"(aceptar|accept|entendido|continuar|cerrar)", re.I),
    ):
        try:
            button = page.get_by_role("button", name=label).first
            button.wait_for(state="visible", timeout=1000)
            button.click(timeout=1000)
        except Exception:
            continue


def collect_page_assets(page: Any) -> list[dict[str, str]]:
    raw_assets = page.evaluate(
        """
        () => Array.from(document.querySelectorAll('a[href]')).map((anchor) => {
          const contextNode = anchor.closest('section, article, div, li') || anchor.parentElement || anchor;
          return {
            href: anchor.href || '',
            text: (anchor.innerText || anchor.textContent || '').trim(),
            title: (anchor.title || '').trim(),
            context: (contextNode.innerText || contextNode.textContent || '').trim().slice(0, 600)
          };
        })
        """
    )
    assets: list[dict[str, str]] = []
    for asset in raw_assets:
        href = (asset.get("href") or "").strip()
        if not href:
            continue
        assets.append(
            {
                "href": href,
                "text": (asset.get("text") or "").strip(),
                "title": (asset.get("title") or "").strip(),
                "context": (asset.get("context") or "").strip(),
            }
        )
    return assets


def match_manifest_links(
    assets: list[dict[str, str]],
) -> tuple[dict[str, dict[str, str]], list[dict[str, str]]]:
    matched: dict[str, dict[str, str]] = {}
    used_indexes: set[int] = set()
    zip_assets = [asset for asset in assets if is_zip_url(asset["href"])]

    for category in BULK_CATEGORIES:
        needle = category.lower()
        for index, asset in enumerate(zip_assets):
            haystack = " ".join(
                [asset["href"], asset["text"], asset["title"], asset["context"]]
            ).lower()
            if needle in haystack:
                matched[category] = asset
                used_indexes.add(index)
                break

    extras = [asset for index, asset in enumerate(zip_assets) if index not in used_indexes]
    return matched, extras


def resolve_download_control(page: Any, category: str, timeout_ms: int) -> tuple[str | None, Any]:
    heading = page.get_by_text(
        re.compile(fr"Descargar todos los archivos de\\s+{re.escape(category)}", re.I)
    ).first
    heading.wait_for(state="visible", timeout=timeout_ms)
    heading_handle = heading.element_handle(timeout=timeout_ms)
    if heading_handle is None:
        raise RuntimeError(f"No se encontró el encabezado para {category}.")

    control_handle = heading_handle.evaluate_handle(
        """
        (node) => {
          let current = node;
          while (current) {
            const controls = Array.from(
              current.querySelectorAll('a[href], button, input[type="button"], input[type="submit"]')
            );
            const preferred = controls.find((control) => {
              const text = (
                control.innerText ||
                control.textContent ||
                control.value ||
                control.title ||
                control.getAttribute('aria-label') ||
                ''
              ).toLowerCase();
              const href = (control.getAttribute('href') || '').toLowerCase();
              return text.includes('descargar') || href.includes('.zip');
            });
            if (preferred) {
              return preferred;
            }
            current = current.parentElement;
          }
          return null;
        }
        """
    )

    control = control_handle.as_element()
    if control is None:
        raise RuntimeError(f"No se encontró el control de descarga para {category}.")

    href = control.get_attribute("href")
    return href, control


def capture_manifests(
    page_url: str,
    manifests_dir: Path,
    reports_dir: Path,
    *,
    headless: bool,
    timeout: int,
    overwrite: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    if sync_playwright is None:
        raise RuntimeError(
            "Playwright no está instalado. Ejecuta `pip install -r requirements.txt` y "
            "`python3 -m playwright install chromium`."
        )

    manifests_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=headless)
        page = browser.new_page(accept_downloads=True)
        page.goto(page_url, wait_until="networkidle", timeout=timeout * 1000)
        dismiss_common_dialogs(page)
        page.wait_for_timeout(1500)

        snapshot_path = reports_dir / "page_snapshot.html"
        snapshot_path.write_text(page.content(), encoding="utf-8")

        page_assets = collect_page_assets(page)
        write_json(reports_dir / "page_assets.json", page_assets)

        matched_assets, extra_zip_assets = match_manifest_links(page_assets)
        manifest_records: list[dict[str, Any]] = []

        for category in BULK_CATEGORIES:
            category_slug = slugify(category)
            target_zip = manifests_dir / f"{category_slug}.zip"

            if category in matched_assets:
                source_url = matched_assets[category]["href"]
                log(f"Downloading manifest via href for {category}: {source_url}")
                result = download_url(
                    source_url,
                    target_zip,
                    overwrite=overwrite,
                    timeout=timeout,
                )
                if result["status"] == "error":
                    raise RuntimeError(
                        f"No se pudo descargar el ZIP de {category}: {result['error']}"
                    )
                manifest_records.append(
                    {
                        "category": category,
                        "zip_path": str(target_zip),
                        "source_url": source_url,
                        "source_type": "href",
                        "sha256": sha256_file(target_zip),
                    }
                )
                continue

            log(f"Falling back to browser download flow for {category}")
            href, control = resolve_download_control(page, category, timeout * 1000)
            if href and is_zip_url(href):
                result = download_url(
                    href,
                    target_zip,
                    overwrite=overwrite,
                    timeout=timeout,
                )
                if result["status"] == "error":
                    raise RuntimeError(
                        f"No se pudo descargar el ZIP de {category}: {result['error']}"
                    )
                manifest_records.append(
                    {
                        "category": category,
                        "zip_path": str(target_zip),
                        "source_url": href,
                        "source_type": "resolved-href",
                        "sha256": sha256_file(target_zip),
                    }
                )
                continue

            try:
                with page.expect_download(timeout=timeout * 1000) as download_info:
                    control.click(force=True, timeout=timeout * 1000)
                download = download_info.value
                download.save_as(str(target_zip))
            except PlaywrightTimeoutError as exc:
                raise RuntimeError(
                    f"La página no generó la descarga del ZIP para {category}."
                ) from exc

            manifest_records.append(
                {
                    "category": category,
                    "zip_path": str(target_zip),
                    "source_url": href,
                    "source_type": "browser-download",
                    "sha256": sha256_file(target_zip),
                }
            )

        browser.close()
        write_json(reports_dir / "extra_zip_assets.json", extra_zip_assets)
        return manifest_records, page_assets


def parse_manifests(manifest_records: list[dict[str, Any]], output_dir: Path) -> list[ManifestArtifact]:
    extracted_root = output_dir / "extracted_manifests"
    parsed_root = output_dir / "parsed_manifests"
    artifacts: list[ManifestArtifact] = []

    for record in manifest_records:
        category = record["category"]
        zip_path = Path(record["zip_path"])
        category_slug = slugify(category)
        extracted_dir = extracted_root / category_slug
        parsed_dir = parsed_root / category_slug
        parsed_dir.mkdir(parents=True, exist_ok=True)

        extracted_files = extract_zip(zip_path, extracted_dir)
        xml_paths = [path for path in extracted_files if path.suffix.lower() == ".xml"]
        xml_summaries: list[dict[str, Any]] = []
        category_urls: list[str] = []

        for xml_path in xml_paths:
            urls = extract_archivo_urls(xml_path)
            category_urls.extend(urls)
            xml_summary = summarize_xml(xml_path, urls)
            xml_summary["url_list_path"] = str(
                parsed_dir / f"{xml_path.stem}_archivo_urls.txt"
            )
            write_lines(parsed_dir / f"{xml_path.stem}_archivo_urls.txt", urls)
            xml_summaries.append(xml_summary)

        deduped_urls = dedupe_preserve_order(category_urls)
        write_lines(parsed_dir / "all_archivo_urls.txt", deduped_urls)
        write_json(
            parsed_dir / "summary.json",
            {
                "category": category,
                "zip_path": str(zip_path),
                "zip_sha256": record["sha256"],
                "xml_files": xml_summaries,
                "archivo_url_count": len(deduped_urls),
            },
        )

        artifacts.append(
            ManifestArtifact(
                category=category,
                zip_path=zip_path,
                source_url=record.get("source_url"),
                source_type=record["source_type"],
                xml_paths=xml_paths,
                urls=deduped_urls,
            )
        )

    return artifacts


def download_all_urls(
    urls: list[str],
    download_root: Path,
    *,
    workers: int,
    overwrite: bool,
    timeout: int,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    unique_urls = dedupe_preserve_order(urls)
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        future_to_url = {
            executor.submit(
                download_url,
                url,
                build_download_path(download_root, url),
                overwrite=overwrite,
                timeout=timeout,
            ): url
            for url in unique_urls
        }
        for future in concurrent.futures.as_completed(future_to_url):
            results.append(future.result())
    results.sort(key=lambda item: item["url"])
    return results


def collect_command(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir).resolve()
    manifests_dir = output_dir / "manifests"
    reports_dir = output_dir / "reports"
    downloads_dir = output_dir / "downloads"
    output_dir.mkdir(parents=True, exist_ok=True)

    manifest_records, page_assets = capture_manifests(
        args.page_url,
        manifests_dir,
        reports_dir,
        headless=not args.headed,
        timeout=args.timeout,
        overwrite=args.overwrite,
    )

    artifacts = parse_manifests(manifest_records, output_dir)
    all_urls = dedupe_preserve_order(
        [url for artifact in artifacts for url in artifact.urls]
    )

    manifest_summary = []
    for artifact in artifacts:
        manifest_summary.append(
            {
                "category": artifact.category,
                "zip_path": str(artifact.zip_path),
                "zip_sha256": sha256_file(artifact.zip_path),
                "source_url": artifact.source_url,
                "source_type": artifact.source_type,
                "xml_paths": [str(path) for path in artifact.xml_paths],
                "archivo_url_count": len(artifact.urls),
            }
        )

    write_lines(reports_dir / "all_urls.txt", all_urls)
    write_json(
        reports_dir / "summary.json",
        {
            "page_url": args.page_url,
            "collected_at": now_iso(),
            "page_asset_count": len(page_assets),
            "manifest_count": len(manifest_summary),
            "all_archivo_url_count": len(all_urls),
            "manifests": manifest_summary,
        },
    )

    if args.download_files:
        log(f"Downloading {len(all_urls)} data files to {downloads_dir}")
        download_results = download_all_urls(
            all_urls,
            downloads_dir,
            workers=args.workers,
            overwrite=args.overwrite,
            timeout=args.timeout,
        )
        failures = [result for result in download_results if result["status"] == "error"]
        write_json(reports_dir / "download_results.json", download_results)
        write_lines(
            reports_dir / "failed_downloads.txt",
            [
                f"{item['url']}\t{item.get('error', 'unknown error')}"
                for item in failures
            ],
        )
    else:
        download_results = []

    log(f"Manifest ZIPs: {len(manifest_records)}")
    log(f"Unique <Archivo> URLs: {len(all_urls)}")
    if args.download_files:
        downloaded = sum(1 for item in download_results if item["status"] == "downloaded")
        skipped = sum(1 for item in download_results if item["status"] == "skipped")
        failed = sum(1 for item in download_results if item["status"] == "error")
        log(f"Downloaded files: {downloaded}, skipped: {skipped}, failed: {failed}")

    return 0


def download_command(args: argparse.Namespace) -> int:
    url_file = Path(args.url_file).resolve()
    download_root = Path(args.output_dir).resolve()
    urls = [
        line.strip()
        for line in url_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    results = download_all_urls(
        urls,
        download_root,
        workers=args.workers,
        overwrite=args.overwrite,
        timeout=args.timeout,
    )
    write_json(download_root / "download_results.json", results)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Scraper/downloader para la página de descarga masiva de INEGI. "
            "Descarga los ZIP de manifiesto, extrae los XML y opcionalmente "
            "descarga todos los archivos listados en <Archivo>."
        )
    )
    subparsers = parser.add_subparsers(dest="command")

    collect = subparsers.add_parser(
        "collect",
        help="Captura los manifiestos desde la página y extrae todas las URLs de datos.",
    )
    collect.add_argument("--page-url", default=DEFAULT_PAGE_URL)
    collect.add_argument("--output-dir", default="output")
    collect.add_argument("--timeout", type=int, default=90)
    collect.add_argument("--workers", type=int, default=4)
    collect.add_argument("--overwrite", action="store_true")
    collect.add_argument("--download-files", action="store_true")
    collect.add_argument("--headed", action="store_true")
    collect.set_defaults(func=collect_command)

    download = subparsers.add_parser(
        "download",
        help="Descarga URLs desde un archivo de texto ya generado.",
    )
    download.add_argument("url_file")
    download.add_argument("--output-dir", default="downloads")
    download.add_argument("--timeout", type=int, default=90)
    download.add_argument("--workers", type=int, default=4)
    download.add_argument("--overwrite", action="store_true")
    download.set_defaults(func=download_command)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    argv = argv if argv is not None else sys.argv[1:]
    if not argv:
        argv = ["collect"]
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 1
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
