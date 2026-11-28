#!/usr/bin/env python3
"""Download 115-111 TCTE (統測 機械群) question, answer, and grade mapping PDFs."""
import base64
import os
import re
import ssl
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT_ROOT = os.path.join(ROOT, "pdf", "tvet_mech")

YEARS = [115, 114, 113, 112, 111]

# Target filename suffixes (lowercased) -> local filename
TARGETS = {
    "00-c.pdf": "chinese-q.pdf",
    "00-c-standard.pdf": "chinese-ans.pdf",
    "00-e.pdf": "english-q.pdf",
    "00-e-standard.pdf": "english-ans.pdf",
    "00-mc.pdf": "mathc-q.pdf",
    "00-mc-standard.pdf": "mathc-ans.pdf",
    "01-1.pdf": "pro1-q.pdf",
    "01-1-standard.pdf": "pro1-ans.pdf",
    "01-2.pdf": "pro2-q.pdf",
    "01-2-standard.pdf": "pro2-ans.pdf",
}

CTX = ssl._create_unverified_context()
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, context=CTX, timeout=30) as resp:
        return resp.read()


def download_year(year: int):
    base_url = f"https://web1.tcte.edu.tw/EXAM/{year}_4y/"
    out_dir = os.path.join(OUT_ROOT, str(year))
    os.makedirs(out_dir, exist_ok=True)

    html = fetch(base_url).decode("utf-8", "ignore")

    # Collect all candidate (decoded_filename_or_relpath, download_url)
    candidates = []

    # Pattern 1: downloader.php?obj=<base64>
    for m in re.finditer(r"downloader\.php\?obj=([A-Za-z0-9+/=]+)", html):
        b64 = m.group(1)
        try:
            decoded = base64.b64decode(b64).decode("utf-8", "ignore")
            candidates.append((decoded, base_url + m.group(0)))
        except Exception:
            pass

    # Pattern 2: direct href='...pdf' or href="...pdf"
    for m in re.finditer(r'href=["\']([^"\']+\.pdf)["\']', html, re.I):
        href = m.group(1)
        full = href if href.startswith("http") else base_url + href.lstrip("/")
        candidates.append((os.path.basename(href), full))

    found = {}
    for fname, url in candidates:
        low = fname.lower()
        for suffix, local_name in TARGETS.items():
            if low.endswith(f"-{suffix}") or low == f"{year}-4y-{suffix}" or low == suffix:
                found[local_name] = url
        if "grade_mapping" in low and low.endswith(".pdf"):
            found["grade-mapping.pdf"] = url

    # Fallback direct URLs if page uses different link format
    for suffix, local_name in TARGETS.items():
        if local_name not in found:
            obj = base64.b64encode(f"{year}-4y-{suffix}".encode()).decode()
            found[local_name] = f"{base_url}downloader.php?obj={obj}"
    if "grade-mapping.pdf" not in found:
        found["grade-mapping.pdf"] = f"{base_url}{year}Grade_Mapping.pdf"

    print(f"=== {year} ({len(found)} targets) ===")
    for local_name, url in sorted(found.items()):
        dest = os.path.join(out_dir, local_name)
        if os.path.exists(dest) and os.path.getsize(dest) > 1000:
            print(f"  [SKIP] {local_name} ({os.path.getsize(dest)} bytes)")
            continue
        try:
            data = fetch(url)
            if not data.startswith(b"%PDF"):
                print(f"  [WARN] {local_name}: not a PDF ({len(data)} bytes) from {url}")
                continue
            with open(dest, "wb") as f:
                f.write(data)
            print(f"  [OK]   {local_name} ({len(data):,} bytes)")
        except Exception as e:
            print(f"  [ERR]  {local_name}: {e} ({url})")


def main():
    os.makedirs(OUT_ROOT, exist_ok=True)
    for y in YEARS:
        download_year(y)


if __name__ == "__main__":
    main()
