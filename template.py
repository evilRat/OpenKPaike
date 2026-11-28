from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import shutil
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation


DEFAULT_COURSE = "ABA-早期密集课程"
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
SECTION_TIMES = [
    (1, "08:30-09:20"), (2, "09:20-10:10"), (3, "10:10-11:00"),
    (4, "11:00-11:50"), (5, "11:50-12:40"), (6, "14:00-14:50"),
    (7, "14:50-15:40"), (8, "15:40-16:30"), (9, "16:30-17:20"),
    (10, "17:20-18:10"),
]


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _unique(values: list[str]) -> list[str]:
    return sorted({value for value in values if value})


def _item_name(item: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = _text(item.get(key))
        if value:
            return value
    return ""


def collect_options(api) -> dict[str, list[str]]:
    """Collect real OpenK names for the weekly template validation lists."""
    original_school = api.auth.school_id
    campuses = api.campuses()
    student_names: list[str] = []
    course_names: list[str] = []
    teacher_names: list[str] = []
    classroom_names: list[str] = []
    course_ids: set[str] = set()
    for campus in campuses:
        campus_id = _text(campus.get("id") or campus.get("schoolId"))
        if not campus_id:
            continue
        api.set_campus(campus)
        for student in api.students():
            student_name = _item_name(student, "name", "childName")
            if not student_name:
                continue
            student_names.append(student_name)
            student_id = _text(student.get("id") or student.get("childId"))
            if not student_id:
                continue
            for course in api.courses(student_id):
                course_name = _item_name(course, "name", "courseName")
                course_id = _text(course.get("courseId") or course.get("id"))
                if course_name:
                    course_names.append(course_name)
                if not course_id or course_id in course_ids:
                    continue
                course_ids.add(course_id)
                for teacher in api.teachers(course_id):
                    name = _item_name(teacher, "teacherName", "name")
                    if name:
                        teacher_names.append(name)
                for classroom in api.classrooms(course_id):
                    name = _item_name(classroom, "name", "classroomName")
                    if name:
                        classroom_names.append(name)
    if original_school:
        for campus in campuses:
            if _text(campus.get("id") or campus.get("schoolId")) == original_school:
                api.set_campus(campus)
                break
    return {
        "students": _unique(student_names),
        "courses": _unique([DEFAULT_COURSE] + course_names),
        "teachers": _unique(teacher_names),
        "assistants": _unique(teacher_names),
        "classrooms": ["自动"] + _unique(classroom_names),
        "sections": [f"第{number}节 {clock}" for number, clock in SECTION_TIMES],
        "counts": ["1", "1.5", "2", "3", "4"],
    }


def _validation(ws, choices, choice_column: str, target_ranges: list[str], values: list[str]) -> None:
    if not values:
        return
    for row, value in enumerate(values, 1):
        choices.cell(row=row, column=ord(choice_column) - ord("A") + 1, value=value)
    validation = DataValidation(
        type="list", formula1=f"='选项'!${choice_column}$1:${choice_column}${len(values)}",
        allow_blank=True, showErrorMessage=False,
    )
    ws.add_data_validation(validation)
    for target_range in target_ranges:
        validation.add(target_range)


def create_template(path: str | Path, options: dict[str, list[str]] | None = None) -> Path:
    path = Path(path)
    options = options or {
        "students": [], "courses": [], "teachers": [], "assistants": [],
        "classrooms": ["自动"],
        "sections": [f"第{number}节 {clock}" for number, clock in SECTION_TIMES],
        "counts": ["1", "1.5", "2", "3", "4"],
    }
    wb = Workbook()
    ws = wb.active
    ws.title = "排课数据"
    ws.freeze_panes = "D3"
    ws.row_dimensions[1].height = 28
    ws.row_dimensions[2].height = 28
    header_fill = PatternFill("solid", fgColor="1F4E78")
    sub_fill = PatternFill("solid", fgColor="D9EAF7")

    ws["A1"] = "学生"
    ws["B1"] = "课程名称"
    ws["C1"] = "教室"
    for cell in (ws["A1"], ws["B1"], ws["C1"]):
        cell.fill = header_fill
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.merge_cells("A1:A2")
    ws.merge_cells("B1:B2")
    ws.merge_cells("C1:C2")

    today = date.today()
    next_monday = today + timedelta(days=(7 - today.weekday()) % 7 or 7)
    day_columns: list[tuple[int, date, str]] = []
    for day_index, weekday in enumerate(WEEKDAYS):
        start = 4 + day_index * 3
        day = next_monday + timedelta(days=day_index)
        day_columns.append((start, day, weekday))
        ws.merge_cells(start_row=1, start_column=start, end_row=1, end_column=start + 2)
        ws.cell(1, start, day)
        ws.cell(2, start, weekday)
        ws.cell(2, start + 1, "第几节")
        ws.cell(2, start + 2, "节数")
        for column in range(start, start + 3):
            ws.cell(1, column).fill = header_fill
            ws.cell(1, column).font = Font(color="FFFFFF", bold=True)
            ws.cell(1, column).alignment = Alignment(horizontal="center", vertical="center")
            ws.cell(2, column).fill = sub_fill
            ws.cell(2, column).font = Font(bold=True)
            ws.cell(2, column).alignment = Alignment(horizontal="center", vertical="center")
        ws.cell(1, start).number_format = "yyyy-mm-dd"

    for column, width in {"A": 18, "B": 24, "C": 18}.items():
        ws.column_dimensions[column].width = width
    for column in range(4, 25):
        ws.column_dimensions[get_column_letter(column)].width = 18

    # One blank student row with only low-effort defaults filled in.
    ws.cell(3, 2, DEFAULT_COURSE)
    ws.cell(3, 3, "自动")
    ws.auto_filter.ref = "A2:X3"
    for row in ws.iter_rows(min_row=3, max_row=1000, min_col=4, max_col=24):
        for cell in row:
            if cell.column % 3 == 1:
                cell.number_format = "@"

    notes = wb.create_sheet("填写说明")
    for row in [
        ("填写规则", "每行填写一个学生；每个日期填写老师、起始节次和节数。"),
        ("学生", "从下拉列表选择系统中的准确学生姓名。"),
        ("课程名称", f"默认是 {DEFAULT_COURSE}，如需其他课程可从下拉列表选择。"),
        ("第几节", "选择起始节次，选项同时显示节次和时间。"),
        ("节数", "填写连续节数；1.5按1节处理。"),
        ("教室", "默认自动，也可从系统返回的教室中选择。"),
        ("缺少老师", "有起始节次或节数但老师为空时，该条记录跳过排课并记录失败。"),
        ("日期范围", "默认是下周一至周日，排课时以表头日期范围为准。"),
    ]:
        notes.append(row)
    notes.column_dimensions["A"].width = 18
    notes.column_dimensions["B"].width = 90
    for cell in notes["A"]:
        cell.font = Font(bold=True)
    notes.freeze_panes = "A2"

    choices = wb.create_sheet("选项")
    lists = {
        "A": options.get("students", []), "B": options.get("courses", []),
        "C": options.get("teachers", []), "D": options.get("assistants", []),
        "E": options.get("classrooms", ["自动"]), "F": options.get("sections", []),
        "G": options.get("counts", ["1", "1.5", "2", "3", "4"]),
    }
    _validation(ws, choices, "A", ["A3:A1000"], lists["A"])
    _validation(ws, choices, "B", ["B3:B1000"], lists["B"])
    _validation(ws, choices, "E", ["C3:C1000"], lists["E"])
    teacher_ranges = []
    section_ranges = []
    count_ranges = []
    for start, _day, _weekday in day_columns:
        teacher_ranges.append(f"{get_column_letter(start)}3:{get_column_letter(start)}1000")
        section_ranges.append(f"{get_column_letter(start + 1)}3:{get_column_letter(start + 1)}1000")
        count_ranges.append(f"{get_column_letter(start + 2)}3:{get_column_letter(start + 2)}1000")
    _validation(ws, choices, "C", teacher_ranges, lists["C"])
    _validation(ws, choices, "F", section_ranges, lists["F"])
    _validation(ws, choices, "G", count_ranges, lists["G"])
    choices.sheet_state = "hidden"
    wb.save(path)
    return path


def create_static_template(source: str | Path, path: str | Path) -> Path:
    """Copy the user's fixed student timetable and add local editing lists."""
    source = Path(source)
    path = Path(path)
    if not source.exists():
        raise FileNotFoundError(f"找不到固定排课模板: {source}")
    shutil.copy2(source, path)
    wb = load_workbook(path)
    ws = wb.active
    teacher_names: list[str] = []
    date_groups: list[int] = []
    for column in range(2, ws.max_column + 1):
        value = ws.cell(1, column).value
        if hasattr(value, "year") and column + 2 <= ws.max_column:
            date_groups.append(column)
            for row in range(3, ws.max_row + 1):
                teacher = _text(ws.cell(row, column).value)
                if teacher:
                    teacher_names.append(teacher)
    choices = wb["选项"] if "选项" in wb.sheetnames else wb.create_sheet("选项")
    for row in choices.iter_rows():
        for cell in row:
            cell.value = None
    lists = {
        "A": _unique(teacher_names),
        "B": [f"第{number}节 {clock}" for number, clock in SECTION_TIMES],
        "C": ["1", "1.5", "2", "3", "4"],
    }
    for column, values in lists.items():
        for row, value in enumerate(values, 1):
            choices[f"{column}{row}"] = value
    for column, targets in {
        "A": [start for start in date_groups],
        "B": [start + 1 for start in date_groups],
        "C": [start + 2 for start in date_groups],
    }.items():
        values = lists[column]
        if not values:
            continue
        validation = DataValidation(
            type="list", formula1=f"='选项'!${column}$1:${column}${len(values)}",
            allow_blank=True, showErrorMessage=False,
        )
        ws.add_data_validation(validation)
        for target in targets:
            validation.add(f"{get_column_letter(target)}3:{get_column_letter(target)}{max(ws.max_row, 1000)}")
    choices.sheet_state = "hidden"
    wb.save(path)
    return path
