from __future__ import annotations

import re
import json
import shutil
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from openpyxl import load_workbook

from api_client import ApiError, OpenKApi


WEEKDAYS = {"周一": 1, "周二": 2, "周三": 3, "周四": 4, "周五": 5, "周六": 6, "周日": 7}
DEFAULT_COURSE = "ABA-早期密集课程"


@dataclass
class ScheduleRow:
    row_number: int
    student: str
    alias: str
    course: str
    begin: str
    end: str
    weekday: str
    time_type: str
    sections: str
    teacher: str
    assistants: str
    campus: str
    classroom: str


@dataclass
class Result:
    row_number: int
    status: str
    message: str
    endpoint: str = "/ea/schedule/batch/add"
    http_status: str = ""
    attempted_at: str = ""
    api_log: str = ""


def _text(value) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.isoformat()
    return "" if value is None else str(value).strip()


def _date_text(value) -> str:
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, date):
        return value.isoformat()
    return ""


def _is_weekly_sheet(ws) -> bool:
    for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 40), values_only=True):
        if _text(row[0] if row else "") == "学生" and any(_date_text(value) for value in row[1:]):
            return True
    return False


def _weekly_header(ws, row_number: int):
    values = list(next(ws.iter_rows(min_row=row_number, max_row=row_number, values_only=True)))
    date_columns = []
    for index, value in enumerate(values):
        parsed = _date_text(value)
        if parsed:
            date_columns.append((index, parsed))
    if not date_columns:
        return None
    labels = list(next(ws.iter_rows(min_row=row_number + 1, max_row=row_number + 1, values_only=True)))
    groups = []
    for start, parsed in date_columns:
        weekday = _text(labels[start])
        if weekday not in WEEKDAYS:
            weekday = {0: "周一", 1: "周二", 2: "周三", 3: "周四", 4: "周五", 5: "周六", 6: "周日"}[
                date.fromisoformat(parsed).weekday()
            ]
        groups.append((start, parsed, weekday))
    course_col = next((i for i, value in enumerate(values) if _text(value) == "课程名称"), None)
    classroom_col = next((i for i, value in enumerate(values) if _text(value) == "教室"), None)
    return groups, course_col, classroom_col


def _weekly_section_value(start_value, count_value) -> str:
    start = _text(start_value)
    count = _text(count_value)
    if not start and not count:
        return ""
    start_match = re.search(r"第\s*(\d+)\s*节", start)
    if not start_match:
        start_match = re.search(r"\d+", start)
    if not start_match or not count:
        return ""
    try:
        first = int(start_match.group(1) if start_match.lastindex else start_match.group(0))
        amount = int(float(count))
    except (TypeError, ValueError):
        return f"{start},{count}"
    if amount < 1:
        return f"{start},{count}"
    return ",".join(f"第{number}节" for number in range(first, first + amount))


def _read_weekly_rows(wb) -> list[ScheduleRow]:
    raw_rows = []
    all_dates = []
    for ws in wb.worksheets:
        for header_row in range(1, min(ws.max_row, 80) + 1):
            if _text(ws.cell(header_row, 1).value) != "学生":
                continue
            header = _weekly_header(ws, header_row)
            if not header:
                continue
            groups, course_col, classroom_col = header
            all_dates.extend(group[1] for group in groups)
            row_number = header_row + 2
            while row_number <= ws.max_row:
                values = [cell.value for cell in ws[row_number]]
                if not any(values):
                    break
                student = _text(values[0] if values else "")
                if not student or student == "学生":
                    row_number += 1
                    continue
                course = _text(values[course_col]) if course_col is not None and course_col < len(values) else DEFAULT_COURSE
                course = course or DEFAULT_COURSE
                classroom = _text(values[classroom_col]) if classroom_col is not None and classroom_col < len(values) else "自动"
                classroom = classroom or "自动"
                for start, begin, weekday in groups:
                    teacher = _text(values[start]) if start < len(values) else ""
                    section_start = values[start + 1] if start + 1 < len(values) else None
                    section_count = values[start + 2] if start + 2 < len(values) else None
                    sections = _weekly_section_value(section_start, section_count)
                    if not teacher and not sections:
                        continue
                    raw_rows.append((row_number, student, course, begin, weekday, sections, teacher, classroom))
                row_number += 1
    if not raw_rows:
        raise ValueError("周表中没有可排课数据")
    begin, end = min(all_dates), max(all_dates)
    return [ScheduleRow(row_number, student, "", course, begin, end, weekday, "自定义",
                        sections, teacher, "", "", classroom)
            for row_number, student, course, _day, weekday, sections, teacher, classroom in raw_rows]


def read_rows(path: str | Path) -> list[ScheduleRow]:
    wb = load_workbook(path, data_only=True)
    if any(_is_weekly_sheet(ws) for ws in wb.worksheets):
        return _read_weekly_rows(wb)
    ws = wb["排课数据"] if "排课数据" in wb.sheetnames else wb.active
    headers = {_text(c.value): i for i, c in enumerate(ws[1])}
    required = ["学生姓名", "课程名称", "开始日期", "结束日期", "星期", "时间类型", "上课老师"]
    missing = [x for x in required if x not in headers]
    section_headers = [
        name for name in headers
        if re.fullmatch(r"节次\d*", name)
    ]
    section_headers.sort(key=lambda name: int(name[2:] or 0))
    if not section_headers:
        missing.append("节次或节次1至节次10")
    if missing:
        raise ValueError("缺少模板列: " + ", ".join(missing))
    rows = []
    for row_number, values in enumerate(ws.iter_rows(min_row=2, values_only=True), 2):
        if not any(values):
            continue
        get = lambda name: _text(values[headers[name]]) if name in headers and headers[name] < len(values) else ""
        sections = ",".join(get(name) for name in section_headers if get(name))
        row = ScheduleRow(row_number, get("学生姓名"), get("学生小名"), get("课程名称"),
                          get("开始日期"), get("结束日期"), get("星期"), get("时间类型"),
                          sections, get("上课老师"), get("助教老师"), get("校区"), get("教室"))
        if not row.student or not row.course or not row.begin or not row.end or not row.weekday or not row.time_type or not row.teacher:
            raise ValueError(f"第 {row_number} 行存在必填项为空")
        if row.weekday not in WEEKDAYS:
            raise ValueError(f"第 {row_number} 行星期无效: {row.weekday}")
        if row.time_type not in {"上午", "下午", "全天", "自定义"}:
            raise ValueError(f"第 {row_number} 行时间类型无效: {row.time_type}")
        if row.time_type == "自定义" and not row.sections:
            raise ValueError(f"第 {row_number} 行自定义时间必须填写节次")
        rows.append(row)
    if not rows:
        raise ValueError("模板中没有可排课数据")
    return rows


def _section_numbers(value: str) -> list[int]:
    labeled = re.findall(r"第\s*(\d+)\s*节", value)
    values = [int(x) for x in labeled] if labeled else [int(x) for x in re.findall(r"\d+", value)]
    if not values or any(x < 1 or x > 10 for x in values):
        raise ValueError(f"节次无效: {value}")
    return values


def _find(items, name: str, aliases: list[str], label_key: str, id_key: str):
    wanted = [name] + aliases
    for candidate in wanted:
        for item in items:
            label = _text(item.get(label_key) or item.get("name") or item.get("childName"))
            if label == candidate:
                return item
    return None


def _result_copy(source: Path) -> Path:
    return source.with_name(source.stem + "-排课结果.xlsx")


def _format_api_log(records: list[dict]) -> str:
    lines = []
    for record in records:
        text = json.dumps(record, ensure_ascii=False, default=str, separators=(",", ":"))
        lines.append(text[:6000] + ("..." if len(text) > 6000 else ""))
    result = "\n".join(lines)
    return result[:32000] + ("..." if len(result) > 32000 else "")


def _write_result(path: Path, results: list[Result], source: Path) -> None:
    if not path.exists():
        shutil.copy2(source, path)
    wb = load_workbook(path)
    if "排课结果" in wb.sheetnames:
        del wb["排课结果"]
    ws = wb.create_sheet("排课结果")
    ws.append(["原数据行号", "状态", "信息", "接口", "HTTP状态", "尝试时间", "接口调用明细"])
    for result in results:
        ws.append([result.row_number, result.status, result.message, result.endpoint,
                   result.http_status, result.attempted_at, result.api_log])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(path)


def run(rows: list[ScheduleRow], api: OpenKApi, source: str | Path,
        progress: Callable[[int, int, ScheduleRow, Result], None] | None = None) -> tuple[Path, list[Result]]:
    source = Path(source)
    output = _result_copy(source)
    results: list[Result] = []
    campus_cache: dict[str, dict] = {}
    campuses = None
    for index, row in enumerate(rows, 1):
        attempted = datetime.now().isoformat(timespec="seconds")
        call_start = len(getattr(api, "call_log", []))
        try:
            if not row.teacher:
                raise ValueError(f"{row.student} {row.weekday} 缺少老师")
            if not row.sections:
                raise ValueError(f"{row.student} {row.weekday} 缺少起始节次或节数")
            if row.student in campus_cache:
                api.set_campus(campus_cache[row.student])
            students = api.students()
            aliases = [row.alias] if row.alias else []
            student = _find(students, row.student, aliases, "name", "id")
            if not student:
                campuses = campuses or api.campuses()
                current = api.auth.school_id
                for campus in campuses:
                    if str(campus.get("id") or campus.get("schoolId")) == current:
                        continue
                    api.set_campus(campus)
                    student = _find(api.students(), row.student, aliases, "name", "id")
                    if student:
                        campus_cache[row.student] = campus
                        break
            if not student:
                raise ValueError(f"所有校区均未找到学生: {row.student}")

            student_id = str(student.get("id") or student.get("childId"))
            course = _find(api.courses(student_id), row.course, [], "name", "courseId")
            if not course:
                raise ValueError(f"学生名下未找到课程: {row.course}")
            course_id = str(course.get("courseId") or course.get("id"))
            teachers = api.teachers(course_id)
            teacher = _find(teachers, row.teacher, [], "teacherName", "teacherId")
            if not teacher:
                raise ValueError(f"未找到老师: {row.teacher}")
            classrooms = api.classrooms(course_id)
            wanted_room = row.classroom or "自动"
            classroom = next((x for x in classrooms if wanted_room != "自动" and _text(x.get("name")) == wanted_room), None)
            classroom = classroom or (classrooms[0] if classrooms else None)
            if not classroom:
                raise ValueError("该课程没有可用教室")
            frames = api.time_frames(course_id)
            if row.time_type == "自定义":
                numbers = _section_numbers(row.sections)
                frame_ids = []
                for number in numbers:
                    frame = next((x for x in frames if str(x.get("name", "")).startswith(f"第{number}节") or int(x.get("sort", -1)) == number), None)
                    if not frame:
                        raise ValueError(f"未找到第{number}节时段")
                    frame_ids.append(frame.get("id"))
            else:
                frame_ids = [x.get("id") for x in frames]
            assistants = []
            for assistant_name in [x.strip() for x in row.assistants.replace("，", ",").split(",") if x.strip()]:
                assistant = _find(teachers, assistant_name, [], "teacherName", "teacherId")
                if not assistant:
                    raise ValueError(f"未找到助教老师: {assistant_name}")
                assistants.append(assistant)
            payload = {
                "childClassId": student.get("id") or student.get("childId"),
                "childClassName": student.get("name") or student.get("childName"),
                "courseId": course_id,
                "courseName": course.get("name") or course.get("courseName"),
                "hoildayTag": False,
                "classType": 1,
                "beginDate": row.begin,
                "endDate": row.end,
                "scheduleData": [{
                    "week": [WEEKDAYS[row.weekday]],
                    "timeFrameIds": frame_ids,
                    "teacher": teacher,
                    "assistTeachers": assistants,
                    "classroomId": classroom.get("id"),
                }],
            }
            api.add_schedule(payload)
            result = Result(row.row_number, "成功", "操作成功", attempted_at=attempted)
        except ApiError as exc:
            result = Result(row.row_number, "失败", str(exc), exc.endpoint or "/ea/schedule/batch/add",
                            str(exc.status or ""), attempted)
        except Exception as exc:
            result = Result(row.row_number, "失败", str(exc), attempted_at=attempted)
        result.api_log = _format_api_log(getattr(api, "call_log", [])[call_start:])
        results.append(result)
        _write_result(output, results, source)
        if progress:
            progress(index, len(rows), row, result)
    return output, results
