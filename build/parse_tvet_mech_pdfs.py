#!/usr/bin/env python3
"""Parse 115-111 TCTE (統測 機械群) 5 subjects (choice questions only) into:
  - src/TvetMechQuiz/wwwroot/data/questions.json
  - src/TvetMechQuiz/wwwroot/data/grade_cutoffs.json
  - src/TvetMechQuiz/wwwroot/images/q{id}.png
  - src/TvetMechQuiz/wwwroot/images/p_{year}_{subj}_{start}_{end}.png

Run from repo root:
  python build/parse_tvet_mech_pdfs.py
"""
from __future__ import annotations

import io
import json
import re
import unicodedata
from pathlib import Path
from PIL import Image
import fitz  # PyMuPDF

ROOT = Path(__file__).resolve().parent.parent
PDF_DIR = ROOT / "pdf" / "tvet_mech"
WWWROOT = ROOT / "src" / "TvetMechQuiz" / "wwwroot"
DATA_DIR = WWWROOT / "data"
IMG_DIR = WWWROOT / "images"

YEARS = [115, 114, 113, 112, 111]
SUBJECTS = ["chinese", "english", "mathc", "pro1", "pro2"]

SUBJ_LABELS = {
    "chinese": "國文",
    "english": "英文",
    "mathc": "數學(C)",
    "pro1": "專業科目(一)",
    "pro2": "專業科目(二)",
}

PUA_MAP = {
    "\uf02b": "+", "\uf02d": "-", "\uf03d": "=", "\uf03c": "<", "\uf03e": ">",
    "\uf0a3": "≤", "\uf0b3": "≥", "\uf0b9": "≠", "\uf0b1": "±", "\uf0b4": "×",
    "\uf0b8": "÷", "\uf0bb": "≈", "\uf0ae": "→", "\uf0ab": "↔", "\uf0d0": "∠",
    "\uf044": "△", "\uf05f": "_", "\uf06d": "μ", "\uf073": "σ", "\uf070": "π",
    "\uf067": "γ", "\uf071": "θ", "\uf061": "α", "\uf062": "β", "\uf06c": "λ",
    "\uf053": "Σ", "\uf0b0": "°", "\uf0d7": "·", "\uf020": " ",
}


def clean_text(s: str) -> str:
    for k, v in PUA_MAP.items():
        s = s.replace(k, v)
    s = re.sub(r"[\ue000-\uf8ff]", "", s)
    s = s.replace("\u2006", " ").replace("\u2005", " ").replace("\u2004", " ").replace("\u2009", " ").replace("\u00a0", " ")
    s = s.replace("ˉ", "")

    def _norm_math(m):
        return unicodedata.normalize("NFKC", m.group(1))

    s = re.sub(r"([\U0001D400-\U0001D7FF])\1", _norm_math, s)
    s = re.sub(r"([\U0001D400-\U0001D7FF])", _norm_math, s)
    return s


# ===== 1. Parse Official Standard Answer PDFs =====
def parse_tvet_ans_pdf(ans_pdf: Path) -> dict[int, str]:
    """Parse 1-page TCTE standard answer table -> {qno: 'A'|'AB'|'送分'}."""
    doc = fitz.open(ans_pdf)
    ans: dict[int, str] = {}
    for page in doc:
        d = page.get_text("dict")
        header_y = 250.0
        items: list[tuple[float, float, str]] = []
        for b in d["blocks"]:
            if b.get("type", 0) != 0:
                continue
            for l in b["lines"]:
                txt = "".join(sp["text"] for sp in l["spans"]).strip()
                if not txt:
                    continue
                x0, y0, x1, y1 = l["bbox"]
                if txt == "題號":
                    header_y = max(header_y, y0)
                    continue
                if txt in ("公告", "答案"):
                    continue
                items.append((y0, x0, txt))

        # Keep only table rows below header_y and above 備註
        table_items = [it for it in items if header_y + 8 < it[0] < 582]
        table_items.sort(key=lambda t: (t[0], t[1]))
        rows: list[list[tuple[float, float, str]]] = []
        for it in table_items:
            if not rows or abs(it[0] - rows[-1][0][0]) > 6.5:
                rows.append([it])
            else:
                rows[-1].append(it)

        for row in rows:
            row.sort(key=lambda t: t[1])
            i = 0
            while i < len(row):
                txt = row[i][2]
                if re.match(r"^\d{1,2}$", txt):
                    qno = int(txt)
                    if i + 1 < len(row) and (row[i + 1][1] - row[i][1]) < 75:
                        val = unicodedata.normalize("NFKC", row[i + 1][2]).strip().upper()
                        if re.match(r"^[A-D]{1,4}$|^[A-D](?:[、,或/\s]+[A-D])+$|^送分$|^一律給分$", val):
                            ans[qno] = val
                            i += 2
                            continue
                i += 1
    return ans


# ===== 2. Parse Grade Mapping PDFs =====
def parse_grade_mapping(pdf_path: Path) -> dict[str, list[float]]:
    """Extract 15-grade minimum score cutoffs [g15..g1] for chinese/english/mathc/pro1/pro2."""
    doc = fitz.open(pdf_path)
    full = "\n".join(p.get_text("text") for p in doc)
    lines = [l.strip() for l in full.splitlines() if l.strip()]

    result: dict[str, list[float]] = {}

    def extract_after(idx: int) -> list[float] | None:
        mins: list[float] = []
        for j in range(idx + 1, min(len(lines), idx + 25)):
            m = re.match(r"^(\d+(?:\.\d+)?)\s*~\s*(\d+(?:\.\d+)?)$", lines[j])
            if m:
                mins.append(float(m.group(2)))
                if len(mins) == 15:
                    return mins
        return mins if len(mins) == 15 else None

    for i, line in enumerate(lines):
        if line == "國文" and "chinese" not in result:
            c = extract_after(i)
            if c:
                result["chinese"] = c
        elif line == "英文" and "english" not in result:
            c = extract_after(i)
            if c:
                result["english"] = c
        elif line == "數學(C)" and "mathc" not in result:
            c = extract_after(i)
            if c:
                result["mathc"] = c
        elif line == "401" and i + 1 < len(lines) and "專業科目(一)" in lines[i + 1] and "pro1" not in result:
            c = extract_after(i + 1)
            if c:
                result["pro1"] = c
        elif line == "501" and i + 1 < len(lines) and "專業科目(二)" in lines[i + 1] and "pro2" not in result:
            c = extract_after(i + 1)
            if c:
                result["pro2"] = c

    return result


# ===== 3. Crop Helper =====
def crop_region_to_png(
    doc: fitz.Document,
    start_page: int,
    start_y: float,
    end_page: int,
    end_y: float,
    out_path: Path,
    zoom: float = 1.6,
) -> None:
    if out_path.exists() and out_path.stat().st_size > 1000:
        return
    mat = fitz.Matrix(zoom, zoom)
    imgs: list[Image.Image] = []
    for p in range(start_page, end_page + 1):
        page = doc[p]
        rect = page.rect
        y0 = max(58.0, start_y - 8.0) if p == start_page else 58.0
        y1 = min(rect.height - 46.0, end_y - 4.0) if p == end_page else (rect.height - 46.0)
        if y1 <= y0 + 12:
            continue
        clip = fitz.Rect(32.0, y0, rect.width - 32.0, y1)
        pix = page.get_pixmap(matrix=mat, clip=clip, alpha=False)
        imgs.append(Image.open(io.BytesIO(pix.tobytes("png"))))

    if not imgs:
        pix = doc[start_page].get_pixmap(matrix=mat, alpha=False)
        Image.open(io.BytesIO(pix.tobytes("png"))).save(out_path, optimize=True)
        return

    if len(imgs) == 1:
        imgs[0].save(out_path, optimize=True)
    else:
        total_w = max(im.width for im in imgs)
        total_h = sum(im.height for im in imgs) + 6 * (len(imgs) - 1)
        canvas = Image.new("RGB", (total_w, total_h), (255, 255, 255))
        cur_y = 0
        for im in imgs:
            canvas.paste(im, (0, cur_y))
            cur_y += im.height + 6
        canvas.save(out_path, optimize=True)


# ===== 4. Parse Question PDFs =====
GROUP_RE_LIST = [
    re.compile(r"(?:閱讀下文|請閱讀|閱讀).{0,25}?第\s*(\d{1,2})\s*[～~\-－–至到]\s*(\d{1,2})\s*題"),
    re.compile(r"短文共有.{0,20}?第\s*(\d{1,2})\s*[～~\-－–至到]\s*(\d{1,2})\s*題"),
    re.compile(r"第\s*(\d{1,2})\s*[～~\-－–至到]\s*(\d{1,2})\s*題為題組"),
    re.compile(r"回答第?\s*(\d{1,2})\s*[～~\-－–至到]\s*(\d{1,2})\s*題"),
    re.compile(r"^\(\s*(\d{1,2})\s*[-–－~～]\s*(\d{1,2})\s*\)$"),
]

STOP_RE = re.compile(r"^(?:二、\s*(?:寫作測驗|非選擇題)|【以下空白】|試題結束)")
NOISE_LINE_RE = re.compile(
    r"^(?:請翻頁繼續作答|背面尚有試題|公告試題僅供參考|-\s*\d+\s*-|第\s*\d+\s*頁|共\s*\d+\s*頁|"
    r"\d{3}\s*年四技.*|共同科目.*|機械群\s*專業科目.*|\d{1,2})$"
)


def detect_group_header(txt: str, next_q: int, max_q: int) -> tuple[int, int] | None:
    # Skip section overview headers like "Ⅲ. 綜合測驗：以下兩篇短文，共有8個空格，為第21至28題"
    if re.match(r"^[ⅠⅡⅢⅣⅤIVX]+[\.．、]", txt):
        return None
    for rx in GROUP_RE_LIST:
        m = rx.search(txt)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if a == next_q and a < b <= max_q:
                return (a, b)
    return None


def parse_options_from_lines(q_lines: list[str]) -> tuple[str, dict[str, str]]:
    full = "\n".join(q_lines)
    opt_pat = re.compile(r"\(\s*([A-D])\s*\)")
    matches = list(opt_pat.finditer(full))
    if not matches:
        return full.strip(), {k: "（請見原卷截圖）" for k in ("A", "B", "C", "D")}

    start_idx = None
    for idx in range(len(matches) - 1, -1, -1):
        if matches[idx].group(1) == "A":
            letters_after = [m.group(1) for m in matches[idx:]]
            if "B" in letters_after and "C" in letters_after and "D" in letters_after:
                start_idx = idx
                break
    if start_idx is None:
        for idx, m in enumerate(matches):
            if m.group(1) == "A":
                start_idx = idx
                break
    if start_idx is None:
        return full.strip(), {k: "（請見原卷截圖）" for k in ("A", "B", "C", "D")}

    opt_matches = matches[start_idx:]
    picked: list[tuple[str, int, int]] = []
    want = ["A", "B", "C", "D"]
    wi = 0
    for m in opt_matches:
        if wi < 4 and m.group(1) == want[wi]:
            picked.append((m.group(1), m.start(), m.end()))
            wi += 1

    stem = full[:picked[0][1]].strip()
    options: dict[str, str] = {}
    for i, (letter, s_pos, e_pos) in enumerate(picked):
        nxt_pos = picked[i + 1][1] if i + 1 < len(picked) else len(full)
        val = full[e_pos:nxt_pos].strip()
        val = re.sub(r"\s*\n\s*", " ", val).strip()
        options[letter] = val if val else "（請見原卷截圖）"
    for k in ("A", "B", "C", "D"):
        if k not in options:
            options[k] = "（請見原卷截圖）"
    return stem, options


def parse_subject_pdf(
    year: int,
    subj: str,
    pdf_path: Path,
    ans_map: dict[int, str],
    start_id: int,
) -> list[dict]:
    doc = fitz.open(pdf_path)
    max_q = max(ans_map.keys())
    source_key = f"tvet{year}-{subj}"

    lines: list[tuple[int, float, float, float, str]] = []
    stopped = False
    for pi, page in enumerate(doc):
        if pi == 0:
            continue
        if stopped:
            break
        # Skip Math(C) reference formula page (page 1 if it contains 參考公式 and no (A) options)
        page_raw = page.get_text("text")
        if subj == "mathc" and pi == 1 and "參考公式" in page_raw and "(A)" not in page_raw:
            continue

        rect = page.rect
        d = page.get_text("dict")
        page_items = []
        for b in d["blocks"]:
            if b.get("type", 0) != 0:
                continue
            for l in b["lines"]:
                raw = "".join(sp["text"] for sp in l["spans"])
                txt = clean_text(raw).strip()
                if not txt:
                    continue
                x0, y0, x1, y1 = l["bbox"]
                if y0 < 56 or y0 > rect.height - 46:
                    continue
                if NOISE_LINE_RE.match(txt):
                    continue
                page_items.append((y0, y1, x0, txt))
        page_items.sort(key=lambda t: (round(t[0] / 3.5) * 3.5, t[2]))
        for y0, y1, x0, txt in page_items:
            if STOP_RE.search(txt):
                lines.append((pi, y0, y1, x0, "__STOP__"))
                stopped = True
                break
            lines.append((pi, y0, y1, x0, txt))

    # Locate question starts sequentially 1..max_q and group passage starts
    q_starts: dict[int, int] = {}
    group_starts: list[tuple[int, int, int]] = []
    next_q = 1

    for idx, (pi, y0, y1, x0, txt) in enumerate(lines):
        if txt == "__STOP__":
            break
        if next_q > max_q:
            break

        gh = detect_group_header(txt, next_q, max_q)
        if gh and (not group_starts or group_starts[-1][1] != gh[0]):
            group_starts.append((idx, gh[0], gh[1]))

        m = re.match(rf"^{next_q}(?:\s*[\.．](?:\s+(.*))?|\s+\(A\).*)$", txt)
        if m and x0 < 200:
            q_starts[next_q] = idx
            next_q += 1

    # Map each group to its passage text and passage image
    group_info: dict[int, tuple[str, str]] = {}
    for g_idx, g_start, g_end in group_starts:
        if g_start not in q_starts:
            continue
        q1_idx = q_starts[g_start]
        if q1_idx <= g_idx:
            continue
        p_lines = [lines[i][4] for i in range(g_idx, q1_idx) if lines[i][4] != "__STOP__"]
        passage_text = "\n".join(p_lines).strip()
        p_start_page, p_start_y = lines[g_idx][0], lines[g_idx][1]
        p_end_page, p_end_y = lines[q1_idx][0], lines[q1_idx][1]
        img_name = f"p_{year}_{subj}_{g_start}_{g_end}.png"
        crop_region_to_png(doc, p_start_page, p_start_y, p_end_page, p_end_y, IMG_DIR / img_name)
        for qn in range(g_start, g_end + 1):
            group_info[qn] = (passage_text, f"images/{img_name}")

    stop_idx = len(lines)
    for idx, it in enumerate(lines):
        if it[4] == "__STOP__":
            stop_idx = idx
            break

    g_start_by_q: dict[int, int] = {gs: gi for gi, gs, ge in group_starts}

    records: list[dict] = []
    cur_id = start_id
    for qno in range(1, max_q + 1):
        raw_ans = ans_map[qno]
        if raw_ans in ("送分", "一律給分"):
            ans_list = ["A", "B", "C", "D"]
        else:
            ans_list = re.findall(r"[A-D]", raw_ans)

        passage_text, passage_img = group_info.get(qno, ("", ""))

        if qno not in q_starts:
            records.append({
                "id": cur_id,
                "year": year,
                "subject": subj,
                "source": source_key,
                "source_label": f"{year}年{SUBJ_LABELS[subj]}",
                "qno": qno,
                "type": "single",
                "question": f"第 {qno} 題（請見原卷截圖）",
                "options": {k: "（請見原卷截圖）" for k in ("A", "B", "C", "D")},
                "answer": ans_list,
                "answer_note": "本題官方公告送分" if raw_ans in ("送分", "一律給分") else (f"本題官方公告多解皆可（{' 或 '.join(ans_list)}）" if len(ans_list) > 1 else ""),
                "passage": passage_text,
                "passage_image": passage_img,
                "image": "",
            })
            cur_id += 1
            continue

        s_idx = q_starts[qno]
        if (qno + 1) in g_start_by_q and g_start_by_q[qno + 1] > s_idx:
            e_idx = g_start_by_q[qno + 1]
        elif (qno + 1) in q_starts:
            e_idx = q_starts[qno + 1]
        else:
            e_idx = stop_idx

        # Also stop before section headers like "Ⅱ. 對話題：" or "Ⅲ. 綜合測驗："
        for k in range(s_idx + 1, e_idx):
            if re.match(r"^[ⅡⅢⅣⅤ]\.\s*(?:對話|綜合|閱讀|字彙)", lines[k][4]):
                e_idx = k
                break

        raw_q_lines = [lines[i][4] for i in range(s_idx, e_idx) if lines[i][4] != "__STOP__"]
        if raw_q_lines:
            raw_q_lines[0] = re.sub(rf"^{qno}\s*[\.．]\s*", "", raw_q_lines[0]).strip()
        stem, options = parse_options_from_lines(raw_q_lines)
        if not stem:
            stem = "（請見原卷截圖）"

        # Crop question image
        sp_page, sp_y = lines[s_idx][0], lines[s_idx][1]
        if e_idx < len(lines):
            ep_page, ep_y = lines[e_idx][0], lines[e_idx][1]
            if ep_page > sp_page and ep_y < 80:
                ep_page = lines[e_idx - 1][0]
                ep_y = lines[e_idx - 1][2] + 12.0
        else:
            last_i = max(s_idx, e_idx - 1)
            ep_page = lines[last_i][0]
            ep_y = lines[last_i][2] + 16.0

        img_name = f"q{cur_id}.png"
        crop_region_to_png(doc, sp_page, sp_y, ep_page, ep_y, IMG_DIR / img_name)

        records.append({
            "id": cur_id,
            "year": year,
            "subject": subj,
            "source": source_key,
            "source_label": f"{year}年{SUBJ_LABELS[subj]}",
            "qno": qno,
            "type": "single",
            "question": stem,
            "options": options,
            "answer": ans_list,
            "answer_note": "本題官方公告送分" if raw_ans in ("送分", "一律給分") else (f"本題官方公告多解皆可（{' 或 '.join(ans_list)}）" if len(ans_list) > 1 else ""),
            "passage": passage_text,
            "passage_image": passage_img,
            "image": f"images/{img_name}",
        })
        cur_id += 1

    return records


def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    IMG_DIR.mkdir(parents=True, exist_ok=True)

    all_questions: list[dict] = []
    all_cutoffs: dict[str, dict[str, list[float]]] = {}
    cur_id = 1

    for year in YEARS:
        ydir = PDF_DIR / str(year)
        cutoffs = parse_grade_mapping(ydir / "grade-mapping.pdf")
        all_cutoffs[str(year)] = cutoffs
        print(f"=== {year} (grade cutoffs: {list(cutoffs.keys())}) ===")

        for subj in SUBJECTS:
            ans_map = parse_tvet_ans_pdf(ydir / f"{subj}-ans.pdf")
            recs = parse_subject_pdf(year, subj, ydir / f"{subj}-q.pdf", ans_map, cur_id)
            missing_img = sum(1 for r in recs if not r["image"])
            with_passage = sum(1 for r in recs if r["passage"])
            print(f"  {year}-{subj:7s}: {len(recs):2d} Qs (ans={len(ans_map):2d}, passage={with_passage:2d}, missing_img={missing_img})")
            all_questions.extend(recs)
            cur_id += len(recs)

    (DATA_DIR / "questions.json").write_text(
        json.dumps(all_questions, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (DATA_DIR / "grade_cutoffs.json").write_text(
        json.dumps(all_cutoffs, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\nDONE: {len(all_questions)} questions written to {DATA_DIR / 'questions.json'}")


if __name__ == "__main__":
    main()
