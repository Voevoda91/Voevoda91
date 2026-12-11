#!/usr/bin/env python3
"""Generate individual familiarization sheets (листы ознакомления) for each
position's risk card, replacing the single generic form in section 2 of file 07.

For each position in each corps, produces a pre-filled sheet with:
- position, subdivision, workplace, headcount, card-section reference
- applicable dangers (skvoznye codes + professional dangers)
- risk levels (before/after measures, skvoznye vs professional breakdown)
- required PPE
- incident actions / phones
- a signature table with one row per worker

Run from repo root:
    python3 tools/opr-gen/oznak_list.py
"""
import re, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
DOCS = ROOT / "docs" / "opr-mbdou-ds5"

CORPS = {
    "frunze":       ("№ 1", "ул. Фрунзе, д. 87"),
    "gagarina":     ("№ 2", "ул. Гагарина, д. 9-А"),
    "zadorozhnaya": ("№ 3", "ул. Задорожная, д. 14"),
}

# Short names for А1–А10 (used in the danger list)
A_SHORT = {
    "А1": "пожар, задымление, эвакуация воспитанников",
    "А2": "падение на скользком полу, лестнице, гололёде",
    "А3": "поражение электрическим током",
    "А4": "острые респираторные и кишечные инфекции",
    "А5": "психосоциальные факторы, выгорание",
    "А6": "нападение, агрессия постороннего лица",
    "А7": "ДТП при служебных поездках",
    "А8": "переохлаждение/перегрев",
    "А9": "падение предметов, мебели, оборудования",
    "А10": "несчастный случай с воспитанником",
}


def read(path):
    return pathlib.Path(path).read_text(encoding="utf-8")


def write(path, text):
    pathlib.Path(path).write_text(text, encoding="utf-8")


# ── Parse 03: per-position data ──────────────────────────────────────────────

def parse_03(corp):
    """Return {position_name: dict(subdivision, headcount, rm, rpo, siz)}."""
    text = read(DOCS / corp / "03-perechen-rabochih-mest.md")
    data = {}
    for line in text.split("\n"):
        line = line.strip()
        if not re.match(r'^\| \d+ \|', line):
            continue
        cells = [c.strip() for c in line.split("|")]
        cells = [c for c in cells if c != ""]
        if len(cells) < 10:
            continue
        # | № | Подразд | Должность | Ставки | РМ | РПО | СОУТ | МО | ПО | СИЗ |
        pos = cells[2]
        data[pos] = {
            "subdivision": cells[1],
            "headcount": int(re.search(r'\d+', cells[3]).group()) if re.search(r'\d+', cells[3]) else 1,
            "rm": cells[4],
            "rpo": cells[5],
            "siz": cells[9] if len(cells) > 9 else "—",
        }
    return data


# ── Parse 04: per-position card data ─────────────────────────────────────────

def parse_04(corp):
    """Return [(num, position_name, headcount, skvoznye_codes, prof_dangers,
               ur_before, ur_after, ur_skvoz_before, ur_skvoz_after,
               ur_prof_before, ur_prof_after), ...] in order."""
    text = read(DOCS / corp / "04-karta-opasnostey-i-profriskov.md")

    # Split into sections (### N. ...)
    sections = re.split(r'(?=^### \d+\.)', text, flags=re.M)
    results = []
    for sec in sections:
        m = re.match(r'^### (\d+)\. (.+?)(?:\s*\((\d+)\s*чел\.\))?\s*$', sec, re.M)
        if not m:
            continue
        num = int(m.group(1))
        name = m.group(2).strip()
        headcount = int(m.group(3)) if m.group(3) else 1

        # Skvoznye codes present in this section's skvoznye table
        skvoz_codes = []
        for row in re.finditer(r'^\| (А\d+) \|', sec, re.M):
            code = row.group(1)
            if code not in skvoz_codes:
                skvoz_codes.append(code)

        # Professional dangers (short descriptions)
        prof_dangers = []
        for row in re.finditer(r'^\| %d\.(\d+) \| ([^|]+) \|' % num, sec, re.M):
            desc = row.group(2).strip()
            # Truncate to first sentence / ~60 chars
            short = re.split(r'[;:(]', desc)[0].strip()
            if len(short) > 70:
                short = short[:67] + "…"
            prof_dangers.append(short)

        # Итог line
        ur_before = ur_after = None
        ur_skvoz_b = ur_skvoz_a = ur_prof_b = ur_prof_a = None
        m_итог = re.search(
            r'исходный максимум — УР (\d+).*?после мер — УР (\d+)', sec)
        if m_итог:
            ur_before = int(m_итог.group(1))
            ur_after = int(m_итог.group(2))
        m_втом = re.search(
            r'сквозные опасности — УР (\d+).*?→ УР (\d+).*?'
            r'профессиональные\s+опасности — УР (\d+).*?→ УР (\d+)', sec, re.S)
        if m_втом:
            ur_skvoz_b = int(m_втом.group(1))
            ur_skvoz_a = int(m_втом.group(2))
            ur_prof_b = int(m_втом.group(3))
            ur_prof_a = int(m_втом.group(4))

        results.append({
            "num": num, "name": name, "headcount": headcount,
            "skvoz": skvoz_codes, "prof": prof_dangers,
            "ur_before": ur_before, "ur_after": ur_after,
            "ur_skvoz_b": ur_skvoz_b, "ur_skvoz_a": ur_skvoz_a,
            "ur_prof_b": ur_prof_b, "ur_prof_a": ur_prof_a,
        })
    return results


# ── Parse 06: per-position РПО + priority ────────────────────────────────────

def parse_06(corp):
    """Return {position_name: dict(pwr, priority)}."""
    text = read(DOCS / corp / "06-svodnaya-vedomost-i-pokazateli.md")
    data = {}
    for line in text.split("\n"):
        line = line.strip()
        if not re.match(r'^\| \d+ \|', line):
            continue
        cells = [c.strip() for c in line.split("|")]
        cells = [c for c in cells if c != ""]
        if len(cells) < 10:
            continue
        pos = cells[1]
        data[pos] = {
            "pwr": cells[8],      # работы повышенной опасности
            "priority": cells[9], # приоритет
        }
    return data


# ── Risk level label ─────────────────────────────────────────────────────────

def ur_label(n):
    if n is None:
        return "—"
    if n <= 3:
        return f"{n} — низкий"
    elif n <= 7:
        return f"{n} — средний"
    elif n <= 12:
        return f"{n} — **высокий**"
    else:
        return f"{n} — критический"


# ── Build a single sheet ─────────────────────────────────────────────────────

def build_sheet(card, p03, p06, corp_num, corp_addr):
    """Build one familiarization sheet for a position."""
    name = card["name"]
    num = card["num"]
    hc = card["headcount"]
    sub = p03.get("subdivision", "—") if p03 else "—"
    rm = p03.get("rm", "—") if p03 else "—"
    siz = p03.get("siz", "—") if p03 else "—"
    rpo_03 = p03.get("rpo", "—") if p03 else "—"
    pwr = p06.get("pwr", "—") if p06 else "—"
    priority = p06.get("priority", "—") if p06 else "—"

    # Determine РПО text — check both 03 (РПО column) and 06 (работы повыш. опасн.)
    def _rpo_yes(val):
        if not val:
            return False
        v = val.replace("*", "").strip().lower()
        return v.startswith("да")

    has_rpo = _rpo_yes(pwr) or _rpo_yes(rpo_03)
    rpo_text = "да — требуется обучение по программе «В», наряд-допуск" if has_rpo else "нет"

    # Skvoznye dangers list
    if card["skvoz"]:
        skvoz_list = "; ".join(f"{c} — {A_SHORT.get(c, '')}" for c in card["skvoz"])
    else:
        skvoz_list = "не отнесены"

    # Professional dangers list
    if card["prof"]:
        prof_list = "; ".join(f"{i+1}. {d}" for i, d in enumerate(card["prof"]))
    else:
        prof_list = "не идентифицированы"

    # Risk table
    ur_b = ur_label(card["ur_before"])
    ur_a = ur_label(card["ur_after"])
    ur_sb = ur_label(card["ur_skvoz_b"])
    ur_sa = ur_label(card["ur_skvoz_a"])
    ur_pb = ur_label(card["ur_prof_b"])
    ur_pa = ur_label(card["ur_prof_a"])

    # Signature table rows
    sig_rows = "\n".join(f"| {i+1} | | | |" for i in range(max(hc, 1)))

    sheet = f"""### {num}. Лист ознакомления — {name} ({hc} чел.)

**Структурное подразделение:** {sub}
**Рабочее место (локализация):** {rm}
**Раздел Карты рисков:** `04-karta-opasnostey-i-profriskov.md`, раздел {num}
**Работы повышенной опасности:** {rpo_text}
**Приоритет риска:** {priority}

С работником проведено ознакомление с идентифицированными на его рабочем месте
опасностями, уровнями профессионального риска и мерами защиты
(ст. 214, 216 ТК РФ; Постановление Правительства РФ от 31.12.2020 № 2464).

| Категория | Опасности, отнесённые к рабочему месту |
|---|---|
| Сквозные (раздел А) | {skvoz_list} |
| Профессиональные | {prof_list} |

| Показатель | До применения мер | После применения мер |
|---|---|---|
| Максимальный УР (с учётом сквозных опасностей) | {ur_b} | {ur_a} |
| В т. ч. по сквозным опасностям | {ur_sb} | {ur_sa} |
| В т. ч. по профессиональным опасностям | {ur_pb} | {ur_pa} |

**Положенные СИЗ:** {siz}

**Действия при инциденте / телефоны:** при травме, пожаре, аварии — немедленно
сообщить заведующему корпусом и ответственному за охрану труда; при пожаре —
эвакуировать воспитанников по плану эвакуации, вызвать пожарную охрану; при
травме — оказать первую помощь, вызвать скорую. Единый номер — 112; пожарная
охрана — 101; скорая помощь — 103; полиция — 102; заведующий корпусом — <…>;
ответственный за ОТ — <…>; медицинская сестра — <…>.

**С мерами защиты, СИЗ и порядком действий при инциденте ознакомлен:**

| № | Ф. И. О. работника | Дата ознакомления | Подпись |
|---|---|---|---|
{sig_rows}

Ответственный за охрану труда ____________ / <Ф. И. О.>/

---

"""
    return sheet


# ── Rebuild section 2 of 07 ──────────────────────────────────────────────────

def rebuild_07(corp):
    corp_num, corp_addr = CORPS[corp]
    p03_all = parse_03(corp)
    p06_all = parse_06(corp)
    cards = parse_04(corp)

    text = read(DOCS / corp / "07-oznakomlenie-i-monitoring.md")

    # Find section 2 boundaries: from "## 2. Лист ознакомления" to "## 3."
    m_start = re.search(r'^## 2\. Лист[аы]? ознакомления.*$', text, re.M)
    m_end = re.search(r'^## 3\.', text, re.M)
    if not m_start or not m_end:
        print(f"WARNING: {corp} — cannot locate section 2 boundaries")
        return

    before = text[:m_start.start()]
    after = text[m_end.start():]

    # Build new section 2
    intro = (
        f"## 2. Листы ознакомления с Картой профессиональных рисков (по каждой должности)\n\n"
        f"На каждую должность (рабочее место) сформирован отдельный лист ознакомления "
        f"с предзаполненными данными о рисках и мерах защиты. Работник ставит подпись "
        f"после изучения своей карты рисков (раздел 04) и инструктажа.\n\n"
    )

    sheets = []
    for card in cards:
        name = card["name"]
        p03 = p03_all.get(name)
        p06 = p06_all.get(name)
        if not p03:
            print(f"  WARNING: {corp} — no 03 data for '{name}'")
        sheet = build_sheet(card, p03, p06, corp_num, corp_addr)
        sheets.append(sheet)

    new_section_2 = intro + "".join(sheets)
    new_text = before + new_section_2 + after
    write(DOCS / corp / "07-oznakomlenie-i-monitoring.md", new_text)
    print(f"07 {corp}: {len(cards)} листов ознакомления")


# ── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    print("=== Generate individual familiarization sheets ===\n")
    for corp in CORPS:
        rebuild_07(corp)
    print("\n=== Done ===")


if __name__ == "__main__":
    main()
