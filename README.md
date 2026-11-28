# OpenK 排课桌面工具

这是一个跨平台 Python 桌面工具，支持 Windows 和 macOS。它使用 OpenK 的真实 HTTP API 排课，不使用 Playwright，也不模拟排课页面点击。

## 使用

1. 安装 Python 3.10+。
2. 安装依赖：`python -m pip install -r requirements.txt`。
3. 启动：Windows 双击 `启动排课工具.bat`；macOS 运行 `启动排课工具.command`；也可以在终端执行 `python app.py` 或 `python3 app.py`。
4. 点击“登录 OpenK”，在登录窗口中完成账号、密码和验证码，然后点击“读取登录态”。
5. 点击“下载模板”。程序会复制内置的 `排课模板.xlsx`，并在副本中增加老师、起始节次和节数下拉。源码目录中如果存在不会提交到仓库的 `排课模板.private.xlsx`，程序会优先使用该文件。
6. 填写模板后选择 Excel，点击“开始排课”。程序每行只调用一次排课接口，失败后不重试并继续下一行。

## 打包发布

Windows 构建：在项目目录运行 `powershell -ExecutionPolicy Bypass -File build-windows.ps1`，生成 `dist/OpenKPaike/`，双击其中的 `OpenKPaike.exe`。把 `排课模板.xlsx` 与程序一起发布；账号配置可将 `login.example.json` 复制为同目录的 `login.json` 后填写。

macOS 构建：把项目放到安装了 Python 3.10+ 的 Mac，双击 `build-macos.command`，或在终端运行 `bash build-macos.sh`。脚本会创建独立构建环境，生成 `dist/OpenKPaike.app` 和 `dist/OpenKPaike-macOS-<架构>.zip`。macOS 包必须在 macOS 上构建，不能在 Windows 上交叉生成可运行的应用。

macOS 打包脚本会进行 ad-hoc 签名，适合本机或小范围分发。若从网络下载后被 Gatekeeper 拦截，可在 Finder 中右键应用并选择“打开”。面向不受信任用户的公开分发需要 Apple Developer ID 证书和公证。

GitHub Actions 云构建：打开仓库的 **Actions** 页面，选择 **Build macOS**，点击 **Run workflow**。工作流会同时在 Apple Silicon（arm64）和 Intel（x86_64）macOS runner 上构建。完成后在该次运行的 **Artifacts** 区域下载 `OpenKPaike-macOS-arm64` 或 `OpenKPaike-macOS-x86_64`。推送到 `main` 也会自动触发构建。

## 自动填写登录账号

可将 `login.example.json` 复制为 `login.json`，填写 `username` 和 `password`。Windows 版把 `login.json` 放在程序目录；macOS 版也可以放在应用同目录，或放在 `~/Library/Application Support/OpenKPaike/login.json`。工具打开登录页后会自动填入账号密码，但不会自动提交，也不会代填验证码。`login.json` 是明文文件，请仅保存在本人电脑并限制文件访问权限，不要上传或提交到代码仓库。

## 模板格式

工具直接支持周表格式：每行一个学生，每个日期占三列，依次填写老师、起始节次和节数。起始节次选择“第 N 节 时间”，节数表示连续节数。例如起始节次为第6节、节数为3，会排第6、7、8节。节数为1.5时按1节处理。

下载模板不需要先登录。公开仓库中的模板保留空白学生行、下周日期、默认课程和默认教室，用户只需填写或微调老师、起始节次和节数。没有课程列时默认使用 `ABA-早期密集课程`，没有教室列时默认使用 `自动`。用户现有的多个周表区域和空行也会自动识别。含有实际学生姓名的本地模板应保存为 `排课模板.private.xlsx`，该文件已被 `.gitignore` 排除；公开的可分发模板是 `排课模板.xlsx`。

如果某天有起始节次或节数但没有老师，该条记录不会提交排课接口，会在结果文件中记录失败。学生为空的行直接忽略。如果当前校区没有学生，程序会查询其他校区并缓存找到学生的校区。

## 结果

原始 Excel 不会被修改。程序会生成同目录的 `原文件名-排课结果.xlsx`，其中包含“排课结果”工作表，每处理一行就保存一次，记录原行号、成功/失败、错误信息、接口、HTTP 状态、尝试时间，以及该行实际调用的所有接口明细（请求参数、排课请求体和响应）。日志不包含 Authorization、TOKEN 等请求头敏感信息。

如果登录态在运行中失效，当前请求会记录失败；后续行也会按单次调用规则继续记录结果，重新登录后可用未完成数据再次运行。

## 已编排的 OpenK 接口

工具使用 `https://gateway.ingcare.com/api`，登录态通过请求头 `token`、`tenant`、`schoolId` 搭配 OpenK 前端公开的固定 `Authorization` 和 `Product` 头发送。

- 校区：`GET /authority/org/campus/user`
- 学生：`GET /ea/child/findBySchool/{schoolId}`
- 学生课程：`GET /ea/schedule/down/info/child/list/course/{childId}`
- 授课老师：`GET /ea/schedule/down/info/list/teacher/no/operator/{courseId}`
- 可用教室：`GET /ea/classroom/course/{courseId}`
- 课程时段：`GET /ea/time/frame/course/{courseId}`
- 新增排课：`POST /ea/schedule/batch/add`

学生、课程、老师、教室和时段的查询错误会写入该行结果并跳过提交；提交接口每条数据只调用一次，不启用自动重试。

## HTTPS 证书链

OpenK 网关目前只返回站点证书，没有返回 Let's Encrypt 中间证书。浏览器会自动补齐，但 Python 的 `requests` 不会自动下载，因此可能报 `unable to get local issuer certificate`。项目在 `certs/` 内附带 Let's Encrypt 官方 `YR1` 和交叉签名的 `Root YR` 证书，程序运行时会把它们与 `certifi` 根证书合并使用，证书校验仍然保持开启。证书来源和 SHA-256 校验值见 `certs/README.md`。
