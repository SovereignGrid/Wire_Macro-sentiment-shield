#!/usr/bin/env python3
"""
WIRE — Macro Sentiment Shield & Circuit-Breaker API
NinjaTrader 8 Add-On Archive Packager (Python 3 stdlib only)

Builds a clean, import-ready WIRE_NinjaTrader8_AddOn.zip archive containing:
  - Info.xml
  - manifest.xml
  - bin/Custom/AddOns/WireClient.cs
  - bin/Custom/AddOns/WireNT8Bridge.cs
  - bin/Custom/Indicators/WireStatusHUD.cs
  - bin/Custom/Strategies/WireSampleStrategy.cs

Usage:
  python3 build_nt8_zip.py
  python3 build_nt8_zip.py --output /tmp/WIRE_NinjaTrader8_AddOn.zip
"""

import argparse
import sys
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Tuple

PRODUCT_FULL_TITLE = "WIRE — Macro Sentiment Shield & Circuit-Breaker API"
PRODUCT_COMPACT_TITLE = "WIRE — Macro Sentiment Shield"
DEFAULT_VERSION = "3.2.0"
NT8_EXPORT_VERSION = "8.1.3.0"

# (source_filename, archive_path, nt8_type, exported_class)
PACKAGE_FILES: List[Tuple[str, str, str, str]] = [
    ("WireClient.cs", "bin/Custom/AddOns/WireClient.cs", "AddOn", "WireSdk.WireClient"),
    ("WireNT8Bridge.cs", "bin/Custom/AddOns/WireNT8Bridge.cs", "AddOn", "WireSdk.NinjaTrader8.WireNT8Bridge"),
    ("WireStatusHUD.cs", "bin/Custom/Indicators/WireStatusHUD.cs", "Indicator", "NinjaTrader.NinjaScript.Indicators.WireStatusHUD"),
    ("WireSampleStrategy.cs", "bin/Custom/Strategies/WireSampleStrategy.cs", "Strategy", "NinjaTrader.NinjaScript.Strategies.WireSampleStrategy"),
]


def _indent_xml(elem: ET.Element, level: int = 0) -> None:
    """Pretty-print XML element tree (compatible with Python 3.8+)."""
    indent = "\n" + level * "  "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = indent + "  "
        if not elem.tail or not elem.tail.strip():
            elem.tail = indent
        for child in elem:
            _indent_xml(child, level + 1)
        if not elem[-1].tail or not elem[-1].tail.strip():
            elem[-1].tail = indent
    else:
        if level and (not elem.tail or not elem.tail.strip()):
            elem.tail = indent


def build_info_xml(version: str, export_time_utc: str) -> bytes:
    """Build NinjaTrader 8 Info.xml metadata document."""
    root = ET.Element("NinjaTrader")

    export_el = ET.SubElement(root, "Export")
    ET.SubElement(export_el, "Product").text = PRODUCT_FULL_TITLE
    ET.SubElement(export_el, "DisplayName").text = PRODUCT_COMPACT_TITLE
    ET.SubElement(export_el, "PackageVersion").text = version
    ET.SubElement(export_el, "Version").text = NT8_EXPORT_VERSION
    ET.SubElement(export_el, "ExportTime").text = export_time_utc
    ET.SubElement(export_el, "Publisher").text = "SovereignGrid"

    files_el = ET.SubElement(root, "Files")
    for src_name, archive_path, nt8_type, _ in PACKAGE_FILES:
        file_el = ET.SubElement(files_el, "File")
        ET.SubElement(file_el, "Name").text = src_name
        ET.SubElement(file_el, "Type").text = nt8_type
        ET.SubElement(file_el, "Path").text = archive_path

    _indent_xml(root)
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
    ET.fromstring(xml_bytes)  # Validate well-formed XML
    return xml_bytes


def build_manifest_xml(version: str, export_time_utc: str) -> bytes:
    """Build NinjaTrader 8 manifest.xml describing exported NinjaScript types."""
    root = ET.Element("NinjaScriptManifest")

    meta = ET.SubElement(root, "Metadata")
    ET.SubElement(meta, "Title").text = PRODUCT_FULL_TITLE
    ET.SubElement(meta, "CompactTitle").text = PRODUCT_COMPACT_TITLE
    ET.SubElement(meta, "Version").text = version
    ET.SubElement(meta, "NinjaTraderVersion").text = NT8_EXPORT_VERSION
    ET.SubElement(meta, "GeneratedUtc").text = export_time_utc
    ET.SubElement(meta, "ZeroExternalDependencies").text = "true"

    types_el = ET.SubElement(root, "ExportedTypes")
    for src_name, archive_path, nt8_type, full_type in PACKAGE_FILES:
        item = ET.SubElement(types_el, "ExportedType")
        ET.SubElement(item, "Category").text = nt8_type
        ET.SubElement(item, "TypeName").text = full_type
        ET.SubElement(item, "FileName").text = src_name
        ET.SubElement(item, "ArchivePath").text = archive_path

    _indent_xml(root)
    xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
    ET.fromstring(xml_bytes)  # Validate well-formed XML
    return xml_bytes


def build_addon_zip(source_dir: Path, output_path: Path, version: str = DEFAULT_VERSION) -> Path:
    """Package WIRE NinjaTrader 8 Add-On files into a clean importable .zip archive."""
    missing = [src for src, _, _, _ in PACKAGE_FILES if not (source_dir / src).is_file()]
    if missing:
        raise FileNotFoundError(
            f"Missing required C# source file(s) in {source_dir}: {', '.join(missing)}"
        )

    export_time_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    info_xml = build_info_xml(version, export_time_utc)
    manifest_xml = build_manifest_xml(version, export_time_utc)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(output_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Info.xml", info_xml)
        zf.writestr("manifest.xml", manifest_xml)
        for src_name, archive_path, _, _ in PACKAGE_FILES:
            src_path = source_dir / src_name
            zf.write(src_path, arcname=archive_path)

    return output_path


def main(argv: List[str]) -> int:
    script_dir = Path(__file__).resolve().parent
    default_output = script_dir / "dist" / "WIRE_NinjaTrader8_AddOn.zip"

    parser = argparse.ArgumentParser(
        description=f"Build NinjaTrader 8 Add-On archive for {PRODUCT_FULL_TITLE}."
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=default_output,
        help="Destination path for the generated .zip archive (default: dist/WIRE_NinjaTrader8_AddOn.zip).",
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        default=script_dir,
        help="Directory containing WireClient.cs, WireNT8Bridge.cs, WireStatusHUD.cs, and WireSampleStrategy.cs.",
    )
    parser.add_argument(
        "--version",
        default=DEFAULT_VERSION,
        help=f"Package version string written to XML manifests (default: {DEFAULT_VERSION}).",
    )
    args = parser.parse_args(argv)

    built_path = build_addon_zip(
        source_dir=args.source_dir.resolve(),
        output_path=args.output.resolve(),
        version=args.version,
    )

    with zipfile.ZipFile(built_path, mode="r") as zf:
        entries = zf.namelist()
    print(f"Built {PRODUCT_COMPACT_TITLE} NT8 Add-On archive: {built_path}")
    print(f"Entries ({len(entries)}): {', '.join(entries)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
