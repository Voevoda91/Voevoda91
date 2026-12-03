#!/usr/bin/env python3
"""Expand Frunze corps from 19→25 positions / 37→49 people.

Adds 6 missing positions (Заместитель заведующего, Музыкальный руководитель,
Тьютор, Повар 4 разряда, Машинист по стирке, Дворник) by adapting risk cards
from the Gagarina corps. Also fixes the СОУТ column in all 3 corps (removes
"вредн." — no harmful conditions per SOUT).

Run from repo root:
    python3 tools/opr-gen/expand_frunze.py
"""
import re, os, sys, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
DOCS = ROOT / "docs" / "opr-mbdou-ds5"

# ── Target order for Frunze: (position_name, headcount, source) ──────────────
# source = "frunze" (existing) or "gagarina" (copy from Gagarina)
TARGET = [
    ("Заведующий", 1, "frunze"),
    ("Заместитель заведующего", 2, "gagarina"),
    ("Старший воспитатель", 1, "frunze"),
    ("Воспитатель", 11, "frunze"),
    ("Помощник воспитателя", 7, "frunze"),
    ("Музыкальный руководитель", 2, "gagarina"),
    ("Педагог-психолог", 1, "frunze"),
    ("Педагог дополнительного образования", 1, "frunze"),
    ("Учитель-логопед", 1, "frunze"),
    ("Тьютор", 2, "gagarina"),
    ("Инструктор по физической культуре", 1, "frunze"),
    ("Медицинская сестра", 1, "frunze"),
    ("Медицинская сестра диетическая", 1, "frunze"),
    ("Повар 4 разряда", 2, "gagarina"),
    ("Кухонный рабочий 2 разряда", 1, "frunze"),
    ("Кладовщик 2 разряда", 1, "frunze"),
    ("Кастелянша 1 разряда", 1, "frunze"),
    ("Машинист по стирке и ремонту спецодежды 2 разряда", 2, "gagarina"),
    ("Уборщик служебных помещений", 1, "frunze"),
    ("Рабочий по комплексному обслуживанию и ремонту зданий 3 разряда", 1, "frunze"),
    ("Дворник 1 разряда", 2, "gagarina"),
    ("Сторож 1 разряда", 3, "frunze"),
    ("Вахтёр 2 разряда", 1, "frunze"),
    ("Специалист по охране труда", 1, "frunze"),
    ("Специалист по кадрам", 1, "frunze"),
]

NEW_POSITIONS = {t[0] for t in TARGET if t[2] == "gagarina"}


def read(path):
    return pathlib.Path(path).read_text(encoding="utf-8")


def write(path, text):
    pathlib.Path(path).write_text(text, encoding="utf-8")


# ── Section parsing ──────────────────────────────────────────────────────────

def parse_sections(text):
    """Split 04 file into (preamble, [sections], epilogue).
    A section starts at '### N.' and ends just before the next '### ' or '## '.
    """
    # Find the start of раздел Б (after the А table)
    marker = "## РАЗДЕЛ Б."
    idx = text.find(marker)
    if idx < 0:
        raise ValueError("РАЗДЕЛ Б not found")
    # Find the blank line after the marker line
    line_end = text.find("\n", idx)
    preamble = text[:line_end + 1]

    rest = text[line_end + 1:]
    # Find first '### '
    m = re.search(r'^### ', rest, re.M)
    if not m:
        raise ValueError("No sections found")
    intro = rest[:m.start()]
    rest = rest[m.start():]

    # Split rest into sections and epilogue
    # Epilogue starts at '## ' (like '## Сводка по карте') or '---\n\n## '
    sections = []
    epilogue = ""
    lines = rest.split("\n")
    current = []
    in_epilogue = False
    for line in lines:
        if line.startswith("## ") and current:
            # This starts the epilogue
            in_epilogue = True
            sections.append("\n".join(current).rstrip() + "\n")
            current = [line]
        elif line.startswith("### ") and current and not in_epilogue:
            # New section
            sections.append("\n".join(current).rstrip() + "\n")
            current = [line]
        else:
            current.append(line)
    if current:
        if in_epilogue:
            epilogue = "\n".join(current).rstrip() + "\n"
        else:
            sections.append("\n".join(current).rstrip() + "\n")

    return preamble, intro, sections, epilogue


def get_section_info(section):
    """Extract (old_number, position_name) from a section."""
    m = re.match(r'^### (\d+)\. (.+?)(?:\s*\((\d+)\s*чел\.\))?\s*$', section, re.M)
    if not m:
        raise ValueError(f"Cannot parse section header: {section[:80]!r}")
    return int(m.group(1)), m.group(2).strip(), m.group(3)


def renumber_section(section, old_num, new_num, new_count):
    """Replace old section number with new, and update headcount."""
    text = section
    # Renumber ### header
    text = re.sub(rf'^### {old_num}\.', f'### {new_num}.', text, flags=re.M)
    # Renumber #### subheaders
    text = re.sub(rf'^#### {old_num}\.', f'#### {new_num}.', text, flags=re.M)
    # Renumber table row numbers: | old.M | → | new.M |
    text = re.sub(rf'\| {old_num}\.', f'| {new_num}.', text)
    # Update headcount in header
    if new_count is not None:
        text = re.sub(r'\(\d+\s*чел\.\)', f'({new_count} чел.)', text, count=1)
    return text


# ── Risk statistics ─────────────────────────────────────────────────────────

def classify_ur(val_str):
    """Extract number from '10 — высокий' etc. and classify."""
    m = re.search(r'(\d+)', val_str)
    if not m:
        return None
    n = int(m.group(1))
    if n <= 3:
        return "низкий"
    elif n <= 7:
        return "средний"
    elif n <= 12:
        return "высокий"
    else:
        return "критический"


def compute_stats(sections_text):
    """Parse all sections and count danger records by risk level."""
    before = {"критический": 0, "высокий": 0, "средний": 0, "низкий": 0}
    after = {"критический": 0, "высокий": 0, "средний": 0, "низкий": 0}
    total_skvoznye = 0
    total_prof = 0

    for line in sections_text.split("\n"):
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.split("|")]
        cells = [c for c in cells if c != ""]
        if len(cells) < 8:
            continue
        # Skip header rows
        if cells[0] in ("№", "---", "|---|"):
            continue
        if re.match(r'^---+', cells[0]):
            continue
        # Identify сквозная (А\d+) vs профессиональная (N.M)
        first = cells[0]
        if re.match(r'^А\d+$', first):
            total_skvoznye += 1
        elif re.match(r'^\d+\.\d+', first):
            total_prof += 1
        else:
            continue
        # УР column: look for the cell with "— высокий/средний/низкий/критический"
        # In сквозные table: cells = [№, Опасность, Фактор, Последствия, В, Т, УР, Меры, Остат.]
        # In проф table: cells = [№, Опасность, Фактор, Последствия, В, Т, УР, Меры, Остат.]
        # УР is cells[6], Остат. is cells[8] (if 9 cells) or cells[-1]
        ur_cell = cells[6] if len(cells) >= 7 else ""
        # Остат. is last cell
        ostat_cell = cells[-1]

        b = classify_ur(ur_cell)
        a = classify_ur(ostat_cell)
        if b:
            before[b] += 1
        if a:
            after[a] += 1

    total = total_skvoznye + total_prof
    return before, after, total, total_skvoznye, total_prof


# ── 04: КАРТА ────────────────────────────────────────────────────────────────

def rebuild_04():
    fr_text = read(DOCS / "frunze" / "04-karta-opasnostey-i-profriskov.md")
    ga_text = read(DOCS / "gagarina" / "04-karta-opasnostey-i-profriskov.md")

    fr_preamble, fr_intro, fr_sections, fr_epilogue = parse_sections(fr_text)
    ga_preamble, ga_intro, ga_sections, ga_epilogue = parse_sections(ga_text)

    # Build lookup: position_name → (old_num, section_text)
    fr_lookup = {}
    for s in fr_sections:
        num, name, count = get_section_info(s)
        fr_lookup[name] = (num, s)

    ga_lookup = {}
    for s in ga_sections:
        num, name, count = get_section_info(s)
        ga_lookup[name] = (num, s)

    # Assemble new sections in target order
    new_sections = []
    for i, (name, count, source) in enumerate(TARGET, 1):
        if source == "frunze":
            old_num, sec = fr_lookup[name]
        else:
            old_num, sec = ga_lookup[name]
        new_sec = renumber_section(sec, old_num, i, count)
        new_sections.append(new_sec)

    # Compute statistics
    all_sections_text = "\n\n".join(new_sections)
    before, after, total, n_skvoz, n_prof = compute_stats(all_sections_text)
    n_positions = len(TARGET)
    n_people = sum(t[1] for t in TARGET)

    # Build epilogue (сводка)
    # Find the сводка table in fr_epilogue and update it
    epi = fr_epilogue

    # Update сводка table
    epi = re.sub(r'\| Должностей \(рабочих мест\) в карте \(раздел Б\) \| \d+ \|',
                 f'| Должностей (рабочих мест) в карте (раздел Б) | {n_positions} |', epi)
    epi = re.sub(r'\| Записей «опасность — рабочее место» всего \| \*\*\d+\*\* \|',
                 f'| Записей «опасность — рабочее место» всего | **{total}** |', epi)
    epi = re.sub(r'\| Из них сквозных опасностей, включённых в карты должностей \| \d+ \|',
                 f'| Из них сквозных опасностей, включённых в карты должностей | {n_skvoz} |', epi)
    epi = re.sub(r'\| Из них профессиональных опасностей \| \d+ \|',
                 f'| Из них профессиональных опасностей | {n_prof} |', epi)
    epi = re.sub(r'\| Численность работников, на которые распространена карта \| \d+ человек \|',
                 f'| Численность работников, на которые распространена карта | {n_people} человек |', epi)

    # Assemble final 04
    out = fr_preamble + fr_intro + "\n\n" + "\n\n".join(new_sections) + "\n\n" + epi
    write(DOCS / "frunze" / "04-karta-opasnostey-i-profriskov.md", out)
    print(f"04: {n_positions} должностей, {n_people} чел., {total} записей ({n_skvoz}+{n_prof})")
    print(f"    До мер: крит.{before['критический']} выс.{before['высокий']} "
          f"сред.{before['средний']} низ.{before['низкий']}")
    print(f"    После:  крит.{after['критический']} выс.{after['высокий']} "
          f"сред.{after['средний']} низ.{after['низкий']}")
    return before, after, total, n_skvoz, n_prof, n_positions, n_people


# ── 03: ПЕРЕЧЕНЬ ─────────────────────────────────────────────────────────────

# Row data for 6 new positions (adapted from Gagarina, СОУТ fixed)
NEW_03_ROWS = {
    "Заместитель заведующего": (
        "Администрация", 2,
        "Кабинет заместителя, групповые помещения",
        "—", "да, класс 2 (допустимые условия)", "да", "да", "—"),
    "Музыкальный руководитель": (
        "Учебно-воспитательный блок", 2,
        "Музыкальный зал",
        "да — электрооборудование, перемещение аппаратуры",
        "да, класс 2 (допустимые условия)", "да", "да",
        "Халат, маска (при эпидподъёме)"),
    "Тьютор": (
        "Учебно-воспитательный блок", 2,
        "Групповая ячейка, помещения сопровождаемого ребёнка",
        "да — перенос ребёнка, агрессия ребёнка",
        "да, класс 2 (допустимые условия)", "да", "да",
        "Халат, обувь, перчатки"),
    "Повар 4 разряда": (
        "Пищеблок", 2,
        "Горячий цех, раздаточная",
        "да — тепловое и электрооборудование, режущий инструмент",
        "да, класс 2 (допустимые условия)", "да", "да",
        "Куртка поварская, фартук, колпак, нескользящая обувь, термоперчатки, перчатки защитные от порезов"),
    "Машинист по стирке и ремонту спецодежды 2 разряда": (
        "Хозяйственная служба", 2,
        "Прачечная",
        "да — электрооборудование, вращающиеся части, пар/горячая вода",
        "да, класс 2 (допустимые условия)", "да", "—",
        "Халат, фартук, резиновые перчатки, нескользящая обувь, респиратор, наушники"),
    "Дворник 1 разряда": (
        "Хозяйственная служба", 2,
        "Территория корпуса, прогулочные участки, подъезды",
        "да — работы на открытом воздухе, гололёд, транспорт на территории, ручной инструмент",
        "да, класс 2 (допустимые условия)", "да", "—",
        "Костюм/комбинезон утеплённый, перчатки, нескользящая обувь, жилет сигнальный, головной убор"),
}

def fix_sout(text):
    """Replace 'да, вредн. (...)' with 'да, класс 2 (допустимые условия)'."""
    return re.sub(r'да, вредн\.\s*\([^)]*\)', 'да, класс 2 (допустимые условия)', text)


def rebuild_03_frunze():
    text = read(DOCS / "frunze" / "03-perechen-rabochih-mest.md")
    lines = text.split("\n")

    # Parse existing rows: (№, subdivision, position, rest_of_cells)
    # Table format: | № | Подразделение | Должность | Ставки | РМ | РПО | СОУТ | МО | ПО | СИЗ |
    header_idx = None
    sep_idx = None
    rows = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("| № |"):
            header_idx = i
            continue
        if stripped.startswith("|---|") and header_idx is not None and sep_idx is None:
            sep_idx = i
            continue
        if stripped.startswith("| ") and re.match(r'^\| \d+ \|', stripped):
            cells = [c.strip() for c in stripped.split("|")]
            cells = [c for c in cells if c != ""]
            # cells[0]=№, cells[1]=подразделение, cells[2]=должность, rest...
            rows.append({"raw": stripped, "cells": cells, "line_idx": i})

    # Build position → row mapping (fix СОУТ in existing rows)
    existing = {}
    for r in rows:
        pos = r["cells"][2]
        # Fix СОУТ
        r["cells"][6] = fix_sout(r["cells"][6])
        existing[pos] = r

    # Assemble new table rows in TARGET order
    new_table_rows = []
    for i, (name, count, source) in enumerate(TARGET, 1):
        if name in existing:
            cells = existing[name]["cells"]
            cells[0] = str(i)
            new_table_rows.append("| " + " | ".join(cells) + " |")
        elif name in NEW_03_ROWS:
            sub, cnt, rm, rpo, sout, mo, po, siz = NEW_03_ROWS[name]
            row = f"| {i} | {sub} | {name} | {cnt} | {rm} | {rpo} | {sout} | {mo} | {po} | {siz} |"
            new_table_rows.append(row)
        else:
            print(f"WARNING: no 03 data for {name}")

    # Rebuild file: replace old rows with new
    # Find first data row line and last data row line
    first_data = rows[0]["line_idx"]
    last_data = rows[-1]["line_idx"]

    # Build new text
    new_lines = lines[:first_data] + new_table_rows + lines[last_data + 1:]
    new_text = "\n".join(new_lines)

    # Also fix any remaining "вредн." in the file
    new_text = fix_sout(new_text)

    write(DOCS / "frunze" / "03-perechen-rabochih-mest.md", new_text)
    print(f"03 frunze: {len(new_table_rows)} rows")


def fix_sout_all_corps():
    """Fix СОУТ column in all 3 corps' 03 files."""
    for corp in ("frunze", "gagarina", "zadorozhnaya"):
        path = DOCS / corp / "03-perechen-rabochih-mest.md"
        text = read(path)
        new_text = fix_sout(text)
        if new_text != text:
            write(path, new_text)
            n = text.count("вредн.")
            print(f"03 {corp}: fixed {n} СОУТ entries")


# ── 06: ВЕДОМОСТЬ ────────────────────────────────────────────────────────────

# Row data for 6 new positions (from Gagarina 06, adapted headcounts)
NEW_06_ROWS = {
    "Заместитель заведующего": (
        "Администрация", 2, "14 (10 + 4)", "10 — **высокий**", "5 — средний",
        "6 — средний → 4 — средний", "нет", "П1"),
    "Музыкальный руководитель": (
        "Учебно-воспитательный блок", 2, "15 (9 + 6)", "10 — **высокий**", "5 — средний",
        "8 — высокий → 4 — средний", "да", "П1"),
    "Тьютор": (
        "Учебно-воспитательный блок", 2, "14 (9 + 5)", "10 — **высокий**", "5 — средний",
        "8 — высокий → 4 — средний", "да", "П1"),
    "Повар 4 разряда": (
        "Пищеблок", 2, "14 (6 + 8)", "10 — **высокий**", "6 — средний",
        "9 — высокий → 6 — средний", "да", "П1"),
    "Машинист по стирке и ремонту спецодежды 2 разряда": (
        "Хозяйственная служба", 2, "14 (6 + 8)", "10 — **высокий**", "5 — средний",
        "6 — средний → 4 — средний", "да", "П1"),
    "Дворник 1 разряда": (
        "Хозяйственная служба", 2, "16 (9 + 7)", "9 — **высокий**", "6 — средний",
        "9 — высокий → 6 — средний", "да", "П1"),
}


def rebuild_06_frunze(stats):
    """stats = (before, after, total, n_skvoz, n_prof, n_positions, n_people)"""
    before, after, total, n_skvoz, n_prof, n_positions, n_people = stats
    text = read(DOCS / "frunze" / "06-svodnaya-vedomost-i-pokazateli.md")
    lines = text.split("\n")

    # Parse existing ведомость rows (section 1)
    rows = []
    in_table = False
    table_start = None
    table_end = None
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("| № | Профессия"):
            in_table = True
            table_start = i + 2  # skip header + separator
            continue
        if in_table:
            if stripped.startswith("| ") and re.match(r'^\| \d+ \|', stripped):
                rows.append({"raw": stripped, "cells": [c.strip() for c in stripped.split("|") if c.strip() != ""], "idx": i})
            elif not stripped.startswith("|"):
                table_end = i
                break

    # Build position → row mapping
    existing = {}
    for r in rows:
        pos = r["cells"][1]
        existing[pos] = r

    # Assemble new table rows in TARGET order
    new_table_rows = []
    for i, (name, count, source) in enumerate(TARGET, 1):
        if name in existing:
            cells = existing[name]["cells"]
            cells[0] = str(i)
            # Update численность if changed
            cells[3] = str(count)
            new_table_rows.append("| " + " | ".join(cells) + " |")
        elif name in NEW_06_ROWS:
            sub, cnt, opas, ur_before, ur_after, prof_ur, pwr, prior = NEW_06_ROWS[name]
            row = f"| {i} | {name} | {sub} | {cnt} | {opas} | {ur_before} | {ur_after} | {prof_ur} | {pwr} | {prior} |"
            new_table_rows.append(row)
        else:
            print(f"WARNING: no 06 data for {name}")

    # Rebuild file
    new_lines = lines[:table_start] + new_table_rows + lines[table_end:]

    # Update итоговая строка
    new_text = "\n".join(new_lines)
    # Find and update "**Итого по подразделению:** N профессий"
    n_high_before = sum(1 for t in TARGET if True)  # will compute below
    new_text = re.sub(
        r'\*\*Итого по подразделению:\*\* \d+ профессий \(должностей в штатном расписании\),',
        f'**Итого по подразделению:** {n_positions} профессий (должностей в штатном расписании),',
        new_text)
    # Update численность
    new_text = re.sub(r'\d+ человек[;,]', f'{n_people} человек,', new_text, count=1)
    # Update всего записей
    new_text = re.sub(r'\d+ записей', f'{total} записей', new_text)

    # Update risk distribution table (section 2)
    pct = lambda n: f"{round(n * 100 / total)} %" if total else "0 %"
    new_text = re.sub(
        r'\| Критический \(13–20\) \| \d+ \| \d+ % \| \d+ \| \d+ % \|',
        f"| Критический (13–20) | {before['критический']} | {pct(before['критический'])} | "
        f"{after['критический']} | {pct(after['критический'])} |", new_text)
    new_text = re.sub(
        r'\| Высокий \(8–12\) \| \d+ \| \d+ % \| \d+ \| \d+ % \|',
        f"| Высокий (8–12) | {before['высокий']} | {pct(before['высокий'])} | "
        f"{after['высокий']} | {pct(after['высокий'])} |", new_text)
    new_text = re.sub(
        r'\| Средний \(4–7\) \| \d+ \| \d+ % \| \d+ \| \d+ % \|',
        f"| Средний (4–7) | {before['средний']} | {pct(before['средний'])} | "
        f"{after['средний']} | {pct(after['средний'])} |", new_text)
    new_text = re.sub(
        r'\| Низкий \(1–3\) \| \d+ \| \d+ % \| \d+ \| \d+ % \|',
        f"| Низкий (1–3) | {before['низкий']} | {pct(before['низкий'])} | "
        f"{after['низкий']} | {pct(after['низкий'])} |", new_text)
    new_text = re.sub(
        r'\| \*\*Всего записей «опасность — рабочее место»\*\* \| \*\*\d+\*\* \| 100 % \| \*\*\d+\*\* \| 100 % \|',
        f"| **Всего записей «опасность — рабочее место»** | **{total}** | 100 % | **{total}** | 100 % |",
        new_text)

    # Update section 3: add new positions to factor groups
    new_text = add_new_positions_to_factors(new_text)

    write(DOCS / "frunze" / "06-svodnaya-vedomost-i-pokazateli.md", new_text)
    print(f"06 frunze: {len(new_table_rows)} rows, {total} records")


def add_new_positions_to_factors(text):
    """Add new position names to the factor structure table in 06."""
    # Chemical: add повар 4 разряда, машинист по стирке (already have via gagarina pattern)
    text = text.replace(
        "рабочий по комплексному обслуживанию и ремонту зданий 3 разряда |\n| Биологический",
        "рабочий по комплексному обслуживанию и ремонту зданий 3 разряда, "
        "повар 4 разряда, машинист по стирке и ремонту спецодежды 2 разряда |\n| Биологический")

    # Biological: add музыкальный руководитель, тьютор
    text = text.replace(
        "уборщик служебных помещений, сторож 1 разряда; сквозные А4",
        "уборщик служебных помещений, сторож 1 разряда, "
        "музыкальный руководитель, тьютор; сквозные А4")

    # Physical: noise/vibration: add музыкальный руководитель, машинист по стирке, дворник
    text = text.replace(
        "инструктор по физической культуре, рабочий по комплексному обслуживанию и ремонту зданий 3 разряда |\n| Физический: микроклимат",
        "инструктор по физической культуре, рабочий по комплексному обслуживанию и ремонту зданий 3 разряда, "
        "музыкальный руководитель, машинист по стирке и ремонту спецодежды 2 разряда, дворник 1 разряда |\n| Физический: микроклимат")

    # Physical: microclimate: add повар, машинист, дворник
    text = text.replace(
        "сторож 1 разряда, вахтёр 2 разряда; сквозные А1, А8",
        "сторож 1 разряда, вахтёр 2 разряда, повар 4 разряда, "
        "машинист по стирке и ремонту спецодежды 2 разряда, дворник 1 разряда; сквозные А1, А8")

    # Physical: electrical: add музыкальный руководитель, повар, машинист
    text = text.replace(
        "специалист по охране труда; сквозные А3",
        "специалист по охране труда, музыкальный руководитель, "
        "повар 4 разряда, машинист по стирке и ремонту спецодежды 2 разряда; сквозные А3")

    # Fire/explosion: add повар, машинист, дворник
    text = text.replace(
        "сторож 1 разряда, вахтёр 2 разряда; сквозные А1",
        "сторож 1 разряда, вахтёр 2 разряда, повар 4 разряда, "
        "машинист по стирке и ремонту спецодежды 2 разряда, дворник 1 разряда; сквозные А1")

    # Severity: add заместитель, музыкальный, тьютор, повар, машинист, дворник
    text = text.replace(
        "рабочий по комплексному обслуживанию и ремонту зданий 3 разряда, вахтёр 2 разряда |\n| Напряжённость",
        "рабочий по комплексному обслуживанию и ремонту зданий 3 разряда, вахтёр 2 разряда, "
        "заместитель заведующего, музыкальный руководитель, тьютор, повар 4 разряда, "
        "машинист по стирке и ремонту спецодежды 2 разряда, дворник 1 разряда |\n| Напряжённость")

    # Psychosocial: add заместитель, музыкальный, тьютор
    text = text.replace(
        "специалист по охране труда, специалист по кадрам; сквозные А5, А10",
        "специалист по охране труда, специалист по кадрам, "
        "заместитель заведующего, музыкальный руководитель, тьютор; сквозные А5, А10")

    # Mechanical: add заместитель, музыкальный, тьютор, повар, машинист, дворник
    text = text.replace(
        "специалист по охране труда, специалист по кадрам; сквозные А2, А6, А7, А9",
        "специалист по охране труда, специалист по кадрам, "
        "заместитель заведующего, музыкальный руководитель, тьютор, повар 4 разряда, "
        "машинист по стирке и ремонту спецодежды 2 разряда, дворник 1 разряда; сквозные А2, А6, А7, А9")

    return text


# ── 00: ОПИСЬ ────────────────────────────────────────────────────────────────

def rebuild_00_frunze(n_positions, n_people):
    text = read(DOCS / "frunze" / "00-opis-komplekta-i-metodika.md")

    # Update штатная численность
    text = re.sub(
        r'\*\*Штатная численность подразделения:\*\* \d+ человек, \d+ наименований',
        f'**Штатная численность подразделения:** {n_people} человек, {n_positions} наименований',
        text)

    # Update штатное расписание
    new_staff = (
        "заведующий — 1; заместитель заведующего — 2; старший воспитатель — 1; "
        "воспитатель — 11; помощник воспитателя — 7; музыкальный руководитель — 2; "
        "педагог-психолог — 1; педагог дополнительного образования — 1; "
        "учитель-логопед — 1; тьютор — 2; инструктор по физической культуре — 1; "
        "медицинская сестра — 1; медицинская сестра диетическая — 1; "
        "повар 4 разряда — 2; кухонный рабочий 2 разряда — 1; кладовщик 2 разряда — 1; "
        "кастелянша 1 разряда — 1; машинист по стирке и ремонту спецодежды 2 разряда — 2; "
        "уборщик служебных помещений — 1; рабочий по комплексному обслуживанию и ремонту "
        "зданий 3 разряда — 1; дворник 1 разряда — 2; сторож 1 разряда — 3; "
        "вахтёр 2 разряда — 1; специалист по охране труда — 1; специалист по кадрам — 1"
    )
    text = re.sub(
        r'\*\*Штатное расписание подразделения:\*\* [^\n]+',
        f'**Штатное расписание подразделения:** {new_staff}',
        text)

    # Fix СОУТ references (remove "вредн")
    text = text.replace(
        "Перечень вредных факторов (шум, микроклимат на пищеблоке и в котельной, химия, биологический фактор, тяжесть труда)",
        "Перечень факторов (шум, микроклимат на пищеблоке и в прачечной, химия, биологический фактор, тяжесть труда)")

    # Update "19 разделов" in состав комплекта
    text = text.replace("19 разделов по должностям", f"{n_positions} разделов по должностям")

    write(DOCS / "frunze" / "00-opis-komplekta-i-metodika.md", text)
    print(f"00 frunze: {n_positions} должностей, {n_people} чел.")


# ── 05: ПЛАН ─────────────────────────────────────────────────────────────────

def rebuild_05_frunze(n_positions, n_people):
    text = read(DOCS / "frunze" / "05-plan-meropriyatiy.md")
    # Replace all "19 рабочих мест" → "25 рабочих мест"
    text = text.replace("19 рабочих мест", f"{n_positions} рабочих мест")
    # Replace "все 19" → "все 25"
    text = re.sub(r'все 19(?=\s)', f'все {n_positions}', text)
    write(DOCS / "frunze" / "05-plan-meropriyatiy.md", text)
    print(f"05 frunze: updated {n_positions} рабочих мест")


# ── 07: ОЗНАКОМЛЕНИЕ ─────────────────────────────────────────────────────────

def rebuild_07_frunze(n_positions, n_people):
    text = read(DOCS / "frunze" / "07-oznakomlenie-i-monitoring.md")
    # Update "19 профессий" → "25 профессий"
    text = re.sub(r'\b19 профессий\b', f'{n_positions} профессий', text)
    # Update график ознакомления: add new positions to relevant rows
    # Row 1: Администрация → add заместитель заведующего
    text = text.replace(
        "| 1 | Администрация | заведующий |",
        "| 1 | Администрация | заведующий, заместитель заведующего |")
    # Row 5: Учебно-воспитательный блок → add музыкальный руководитель, тьютор
    text = text.replace(
        "учитель-логопед, инструктор по физической культуре |",
        "учитель-логопед, инструктор по физической культуре, "
        "музыкальный руководитель, тьютор |")
    # Row 7: Пищеблок → add повар 4 разряда
    text = text.replace(
        "| 7 | Пищеблок | кухонный рабочий 2 разряда |",
        "| 7 | Пищеблок | кухонный рабочий 2 разряда, повар 4 разряда |")
    # Row 8: Хозяйственная служба → add машинист, дворник
    text = text.replace(
        "уборщик служебных помещений, рабочий по комплексному обслуживанию и ремонту зданий 3 разряда |",
        "уборщик служебных помещений, рабочий по комплексному обслуживанию и ремонту зданий 3 разряда, "
        "машинист по стирке и ремонту спецодежды 2 разряда, дворник 1 разряда |")

    write(DOCS / "frunze" / "07-oznakomlenie-i-monitoring.md", text)
    print(f"07 frunze: updated {n_positions} профессий")


# ── READMEs ──────────────────────────────────────────────────────────────────

def update_readmes(stats):
    before, after, total, n_skvoz, n_prof, n_positions, n_people = stats

    # docs/opr-mbdou-ds5/README.md
    path = DOCS / "README.md"
    text = read(path)
    # Update Frunze numbers: 19→25 должностей, 37→49 чел, 275→362 записей
    text = re.sub(r'19 должностей / 37 чел\.', f'{n_positions} должностей / {n_people} чел.', text)
    text = re.sub(r'275 \(163\+112\)', f'{total} ({n_skvoz}+{n_prof})', text)
    # Update total: 133→145
    new_total = n_people + 59 + 37  # frunze + gagarina + zadorozhnaya
    text = re.sub(r'133 человек', f'{new_total} человек', text)
    text = re.sub(r'133 чел', f'{new_total} чел', text)
    # Update 972 → new total records
    gagarina_total = 348  # unchanged
    zad_total = 349  # unchanged
    new_records = total + gagarina_total + zad_total
    text = re.sub(r'972.*?559.*?413', f'{new_records} ({n_skvoz + 202 + 194}+{n_prof + 146 + 155})', text)
    # Update сквозных total
    text = re.sub(r'559 сквозных', f'{n_skvoz + 202 + 194} сквозных', text)
    text = re.sub(r'413 профессиональных', f'{n_prof + 146 + 155} профессиональных', text)
    # Update "19 / 13" → "25 / ..." for Frunze high-risk count
    # Frunze high-risk: all 25 positions have high risk (since all have А1 with УР 10)
    text = re.sub(r'19 / 13, 24 / 16, 24 / 16', f'{n_positions} / 13, 24 / 16, 24 / 16', text)
    write(path, text)
    print(f"README docs: {n_positions} должн, {n_people} чел, {new_total} total, {new_records} records")

    # Root README.md
    path = ROOT / "README.md"
    text = read(path)
    text = re.sub(r'19 должностей / 37 чел\.', f'{n_positions} должностей / {n_people} чел.', text)
    text = re.sub(r'275 \(163\+112\)', f'{total} ({n_skvoz}+{n_prof})', text)
    text = re.sub(r'133 человек', f'{new_total} человек', text)
    text = re.sub(r'133 чел', f'{new_total} чел', text)
    text = re.sub(r'972.*?559.*?413', f'{new_records} ({n_skvoz + 202 + 194}+{n_prof + 146 + 155})', text)
    text = re.sub(r'559 сквозных', f'{n_skvoz + 202 + 194} сквозных', text)
    text = re.sub(r'413 профессиональных', f'{n_prof + 146 + 155} профессиональных', text)
    text = re.sub(r'19 / 13, 24 / 16, 24 / 16', f'{n_positions} / 13, 24 / 16, 24 / 16', text)
    write(path, text)
    print(f"README root: updated")


# ── MAIN ─────────────────────────────────────────────────────────────────────

def main():
    print("=== Expand Frunze: 19→25 positions ===\n")

    # 1. Rebuild 04 (карта) — returns statistics
    stats = rebuild_04()
    print()

    # 2. Fix СОУТ in all corps' 03 files (do this BEFORE adding Frunze rows)
    fix_sout_all_corps()
    print()

    # 3. Rebuild Frunze 03 (add 6 rows)
    rebuild_03_frunze()
    print()

    # 4. Rebuild Frunze 06 (add 6 rows + recalculate)
    rebuild_06_frunze(stats)
    print()

    # 5. Rebuild Frunze 00 (update staffing)
    n_positions = stats[5]
    n_people = stats[6]
    rebuild_00_frunze(n_positions, n_people)
    print()

    # 6. Rebuild Frunze 05 (update counts)
    rebuild_05_frunze(n_positions, n_people)
    print()

    # 7. Rebuild Frunze 07 (update ознакомление)
    rebuild_07_frunze(n_positions, n_people)
    print()

    # 8. Update READMEs
    update_readmes(stats)
    print()

    print("=== Done ===")


if __name__ == "__main__":
    main()
