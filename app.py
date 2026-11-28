from __future__ import annotations

import json
import sys
import webbrowser
from pathlib import Path

from PySide6.QtCore import QThread, QUrl, Signal, Slot
from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMessageBox, QPushButton, QProgressBar,
    QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)
from PySide6.QtWebEngineWidgets import QWebEngineView

from api_client import AuthState, OpenKApi
from scheduler import Result, read_rows, run
from template import create_static_template


SITE_LOGIN = "https://buesin.ingcare.com/login"


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_dir() -> Path:
    bundled_root = getattr(sys, "_MEIPASS", None)
    if bundled_root:
        return Path(bundled_root)
    return Path(__file__).resolve().parent


def login_config_path() -> Path:
    portable = app_dir() / "login.json"
    if portable.exists() or sys.platform != "darwin":
        return portable
    return Path.home() / "Library" / "Application Support" / "OpenKPaike" / "login.json"


LOGIN_CONFIG = login_config_path()
PRIVATE_TEMPLATE = app_dir() / "排课模板.private.xlsx"
STATIC_TEMPLATE = (
    PRIVATE_TEMPLATE
    if PRIVATE_TEMPLATE.exists()
    else resource_dir() / "排课模板.xlsx"
)


class LoginDialog(QDialog):
    authenticated = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("登录 OpenK")
        self.resize(1100, 760)
        self.web = QWebEngineView(self)
        self.web.settings().setAttribute(
            QWebEngineSettings.WebAttribute.LocalStorageEnabled, True
        )
        self.web.loadFinished.connect(self.autofill_credentials)
        self.web.setUrl(QUrl(SITE_LOGIN))
        self.status = QLabel("请在窗口中完成登录，登录成功后点击“读取登录态”。")
        self.token = QLineEdit()
        self.token.setPlaceholderText("登录后自动读取，也可手动粘贴 TOKEN")
        self.token.setEchoMode(QLineEdit.Password)
        self.tenant = QLineEdit()
        self.school = QLineEdit()
        read_btn = QPushButton("读取登录态")
        read_btn.clicked.connect(self.read_storage)
        open_btn = QPushButton("在系统浏览器打开")
        open_btn.clicked.connect(lambda: webbrowser.open(SITE_LOGIN))
        ok_btn = QPushButton("使用此登录态")
        ok_btn.clicked.connect(self.accept_auth)
        cancel_btn = QPushButton("取消")
        cancel_btn.clicked.connect(self.reject)

        form = QFormLayout()
        form.addRow("TOKEN", self.token)
        form.addRow("TENANT", self.tenant)
        form.addRow("校区 ID", self.school)
        buttons = QHBoxLayout()
        buttons.addWidget(open_btn)
        buttons.addWidget(read_btn)
        buttons.addStretch()
        buttons.addWidget(cancel_btn)
        buttons.addWidget(ok_btn)
        layout = QVBoxLayout(self)
        layout.addWidget(self.web, 1)
        layout.addWidget(self.status)
        layout.addLayout(form)
        layout.addLayout(buttons)

    def autofill_credentials(self, ok: bool):
        if not ok or not LOGIN_CONFIG.exists():
            return
        try:
            config = json.loads(LOGIN_CONFIG.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.status.setText(f"账号配置文件无法读取：{LOGIN_CONFIG.name}")
            return
        username = str(config.get("username") or config.get("account") or "")
        password = str(config.get("password") or "")
        if not username and not password:
            return
        script = f"""
        (() => {{
          const username = {json.dumps(username, ensure_ascii=False)};
          const password = {json.dumps(password, ensure_ascii=False)};
          const setValue = (el, value) => {{
            if (!el || !value || el.value) return;
            const setter = Object.getOwnPropertyDescriptor(
              HTMLInputElement.prototype, 'value'
            ).set;
            setter.call(el, value);
            el.dispatchEvent(new Event('input', {{ bubbles: true }}));
            el.dispatchEvent(new Event('change', {{ bubbles: true }}));
          }};
          const fill = () => {{
            if (!location.pathname.toLowerCase().includes('/login')) {{
              if (window.__openkAutofillTimer) {{
                clearInterval(window.__openkAutofillTimer);
                window.__openkAutofillTimer = null;
              }}
              return false;
            }}
            const fields = Array.from(document.querySelectorAll('input'));
            const userField = fields.find((el) =>
              el.type === 'text' || el.type === 'email' || el.type === 'tel' ||
              /账号|用户名|手机号|手机|account|username/i.test(
                (el.placeholder || '') + ' ' + (el.name || '')
              )
            );
            const passwordField = fields.find((el) => el.type === 'password');
            setValue(userField, username);
            setValue(passwordField, password);
            return Boolean(userField || passwordField);
          }};
          fill();
          if (window.__openkAutofillTimer) {{
            clearInterval(window.__openkAutofillTimer);
          }}
          window.__openkAutofillTimer = setInterval(fill, 500);
          return true;
        }})()
        """
        self.web.page().runJavaScript(script)

    @Slot()
    def read_storage(self):
        self.status.setText("正在读取登录态，请稍候……")
        script = """
        (() => {
          try {
            const read = (storage) => {
              const out = {};
              for (let i = 0; i < storage.length; i++) {
                const k = storage.key(i);
                out[k] = storage.getItem(k);
              }
              return out;
            };
            const tokenKey = "OpenK-管理系统_TOKEN";
            const tenantKey = "OpenK-管理系统_TENANT";
            const schoolKey = "OpenK-管理系统_schoolId";
            return JSON.stringify({
              url: location.href,
              origin: location.origin,
              ready: document.readyState,
              localLength: localStorage.length,
              direct: {
                token: localStorage.getItem(tokenKey),
                tenant: localStorage.getItem(tenantKey),
                school: localStorage.getItem(schoolKey)
              },
              local: read(localStorage),
              session: read(sessionStorage),
              cookie: document.cookie || ""
            });
          } catch (error) {
            return JSON.stringify({
              url: location.href,
              origin: location.origin,
              error: String(error)
            });
          }
        })()
        """
        self.web.page().runJavaScript(
            script,
            QWebEngineScript.ScriptWorldId.MainWorld,
            self._storage_loaded,
        )

    def _storage_loaded(self, values):
        if isinstance(values, str):
            try:
                values = json.loads(values)
            except (TypeError, ValueError):
                values = {"error": f"无法解析页面返回值：{values[:200]}"}
        values = values or {}
        direct = values.get("direct") or {}
        if values.get("error"):
            self.status.setText(
                f"读取页面存储失败：{values['error']}；页面：{values.get('url', '')}"
            )
            return
        local = values.get("local") or {}
        session = values.get("session") or {}
        merged = {**local, **session}

        def decode(value):
            if not isinstance(value, str):
                return value
            try:
                return json.loads(value)
            except (TypeError, ValueError):
                return value

        def value_from(raw):
            value = decode(raw)
            if isinstance(value, dict):
                value = value.get("access_token") or value.get("token") or value.get("value")
            return str(value) if value else ""

        def find(*names):
            for name in names:
                raw = merged.get(name)
                if raw:
                    value = value_from(raw)
                    if value:
                        return value
            return ""

        token = value_from(direct.get("token"))
        if not token:
            token = find("ACCESS_TOKEN", "access_token", "TOKEN", "token")
        if not token:
            cookies = {}
            for part in (values.get("cookie") or "").split(";"):
                if "=" in part:
                    key, value = part.strip().split("=", 1)
                    cookies[key] = value
            for key, value in cookies.items():
                if "token" in key.lower() and value:
                    token = value
                    break
        token = token.removeprefix("Bearer ").removeprefix("bearer ").strip()
        tenant = value_from(direct.get("tenant")) or find("TENANT", "tenant")
        school = value_from(direct.get("school")) or find("schoolId", "SCHOOL_ID", "school_id")
        self.token.setText(token)
        self.tenant.setText(tenant)
        self.school.setText(school)
        keys = ", ".join(sorted(set(local) | set(session))) or "无"
        if token:
            self.status.setText(
                f"已读取 TOKEN，页面：{values.get('url', '')}；来源：localStorage；"
                f"键数量：{values.get('localLength', 0)}"
            )
        else:
            self.status.setText(
                f"未找到 TOKEN。当前页面：{values.get('url', '')}；"
                f"当前 origin：{values.get('origin', '')}；存储键：{keys}。"
                f"localStorage 数量：{values.get('localLength', 0)}；"
                "请确认登录完成后仍停留在 buesin.ingcare.com 页面。"
            )

    def accept_auth(self):
        if not self.token.text().strip():
            QMessageBox.warning(self, "缺少登录态", "请先完成登录并读取 TOKEN。")
            return
        self.authenticated.emit(AuthState(self.token.text().strip(), self.tenant.text().strip(), self.school.text().strip()))
        self.status.setText("登录态已使用。此窗口会继续保留，排课完成后可直接查看系统；需要时再关闭窗口。")


class RunWorker(QThread):
    progress = Signal(int, int, object, object)
    finished_run = Signal(str, object)
    failed = Signal(str)

    def __init__(self, rows, auth, source):
        super().__init__()
        self.rows = rows
        self.auth = auth
        self.source = source

    def run(self):
        try:
            api = OpenKApi(self.auth)
            output, results = run(self.rows, api, self.source, self.progress.emit)
            self.finished_run.emit(str(output), results)
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("OpenK 排课工具")
        self.resize(1180, 760)
        self.source: Path | None = None
        self.auth: AuthState | None = None
        self.worker: RunWorker | None = None
        self.rows = []
        self.login_dialog: LoginDialog | None = None

        self.file_label = QLabel("尚未选择排课文件")
        self.auth_label = QLabel("未登录")
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["原行号", "学生", "星期", "老师", "状态"])
        self.table.horizontalHeader().setStretchLastSection(True)

        template_btn = QPushButton("下载模板")
        template_btn.clicked.connect(self.download_template)
        choose_btn = QPushButton("选择排课文件")
        choose_btn.clicked.connect(self.choose_file)
        login_btn = QPushButton("登录 OpenK")
        login_btn.clicked.connect(self.login)
        run_btn = QPushButton("开始排课")
        run_btn.clicked.connect(self.start_run)
        self.run_btn = run_btn

        top = QHBoxLayout()
        top.addWidget(template_btn)
        top.addWidget(choose_btn)
        top.addWidget(self.file_label, 1)
        top.addWidget(login_btn)
        top.addWidget(self.auth_label)
        top.addWidget(run_btn)
        body = QVBoxLayout()
        body.addLayout(top)
        body.addWidget(self.progress)
        body.addWidget(self.table, 1)
        body.addWidget(QLabel("运行日志"))
        body.addWidget(self.log, 1)
        root = QWidget()
        root.setLayout(body)
        self.setCentralWidget(root)

    def write_log(self, text):
        self.log.append(text)

    def download_template(self):
        path, _ = QFileDialog.getSaveFileName(self, "保存排课模板", "排课模板-副本.xlsx", "Excel 文件 (*.xlsx)")
        if not path:
            return
        try:
            create_static_template(STATIC_TEMPLATE, path)
            self.write_log(f"已从固定周表复制模板：{path}")
        except Exception as exc:
            QMessageBox.critical(self, "模板生成失败", str(exc))
            self.write_log(f"模板生成失败：{exc}")

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择排课文件", "", "Excel 文件 (*.xlsx)")
        if not path:
            return
        try:
            self.rows = read_rows(path)
        except Exception as exc:
            QMessageBox.critical(self, "模板错误", str(exc))
            return
        self.source = Path(path)
        self.file_label.setText(f"{Path(path).name}（{len(self.rows)} 条）")
        self.write_log(f"已读取 {len(self.rows)} 条排课数据。")

    def login(self):
        if self.login_dialog is not None:
            self.login_dialog.show()
            self.login_dialog.raise_()
            self.login_dialog.activateWindow()
            return
        dialog = LoginDialog(self)
        self.login_dialog = dialog
        dialog.authenticated.connect(self.set_auth)
        dialog.finished.connect(self._login_closed)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _login_closed(self, _result: int):
        self.login_dialog = None

    def set_auth(self, auth):
        self.auth = auth
        self.auth_label.setText("已登录")
        self.write_log(f"登录态已读取，校区 ID：{auth.school_id or '未指定'}")

    def start_run(self):
        if not self.source or not self.rows:
            QMessageBox.warning(self, "缺少文件", "请先选择排课模板文件。")
            return
        if not self.auth:
            QMessageBox.warning(self, "未登录", "请先登录 OpenK 并读取登录态。")
            return
        self.table.setRowCount(0)
        self.progress.setValue(0)
        self.run_btn.setEnabled(False)
        self.write_log("开始排课：每条记录只调用一次接口，失败不重试。")
        self.worker = RunWorker(self.rows, self.auth, self.source)
        self.worker.progress.connect(self.on_progress)
        self.worker.finished_run.connect(self.on_finished)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    @Slot(int, int, object, object)
    def on_progress(self, index, total, row, result: Result):
        self.progress.setValue(round(index * 100 / total))
        pos = self.table.rowCount()
        self.table.insertRow(pos)
        values = [row.row_number, row.student, row.weekday, row.teacher, result.status]
        for col, value in enumerate(values):
            self.table.setItem(pos, col, QTableWidgetItem(str(value)))
        self.write_log(f"第 {index}/{total} 条：{row.student} {row.weekday} -> {result.status}：{result.message}")

    def on_finished(self, output, results):
        self.progress.setValue(100)
        self.run_btn.setEnabled(True)
        success = sum(x.status == "成功" for x in results)
        self.write_log(f"完成：成功 {success} 条，失败 {len(results) - success} 条。")
        QMessageBox.information(self, "排课完成", f"成功 {success} 条，失败 {len(results) - success} 条。\n结果文件：{output}")

    def on_failed(self, message):
        self.run_btn.setEnabled(True)
        self.write_log(f"任务失败：{message}")
        QMessageBox.critical(self, "运行失败", message)


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
