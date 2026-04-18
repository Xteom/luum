from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scrapper.inegi_scraper import build_download_path
from scrapper.inegi_scraper import dedupe_preserve_order
from scrapper.inegi_scraper import extract_archivo_urls
from scrapper.inegi_scraper import sanitize_path_part
from scrapper.inegi_scraper import slugify


class InegiScraperTests(unittest.TestCase):
    def test_extract_archivo_urls_deduplicates_and_keeps_order(self) -> None:
        xml_content = """<?xml version="1.0" encoding="UTF-8"?>
<Raiz>
  <Registro>
    <Archivo>https://example.com/files/uno.csv</Archivo>
    <Archivo>https://example.com/files/dos.zip</Archivo>
  </Registro>
  <Registro>
    <Archivo>https://example.com/files/uno.csv</Archivo>
  </Registro>
</Raiz>
"""
        with tempfile.TemporaryDirectory() as temp_dir:
            xml_path = Path(temp_dir) / "manifest.xml"
            xml_path.write_text(xml_content, encoding="utf-8")
            self.assertEqual(
                extract_archivo_urls(xml_path),
                [
                    "https://example.com/files/uno.csv",
                    "https://example.com/files/dos.zip",
                ],
            )

    def test_build_download_path_keeps_host_and_hashes_query(self) -> None:
        root = Path("/tmp/output")
        path = build_download_path(
            root,
            "https://www.inegi.org.mx/data/a folder/file.csv?token=abc&x=1",
        )
        self.assertEqual(path.parent, root / "www.inegi.org.mx" / "data" / "a_folder")
        self.assertRegex(path.name, r"^file_[0-9a-f]{10}\.csv$")

    def test_helpers_normalize_strings(self) -> None:
        self.assertEqual(slugify("Sala de prensa"), "sala-de-prensa")
        self.assertEqual(sanitize_path_part("a folder/with spaces"), "a_folder_with_spaces")
        self.assertEqual(
            dedupe_preserve_order(["a", "b", "a", "c", "b"]),
            ["a", "b", "c"],
        )


if __name__ == "__main__":
    unittest.main()
