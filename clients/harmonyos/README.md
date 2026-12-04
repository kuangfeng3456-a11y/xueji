# 学迹鸿蒙客户端（HarmonyOS / ArkTS · Stage 模型）

`clients/harmonyos/` 是仓库里**唯一**的鸿蒙工程，复用根目录同一套 FastAPI，不另起后端。早期为补充页面而单独存在的 `harmony/XuejiApp/` 已并入本工程，只作为历史参考保留，不再单独维护。

## 一、这一版做了什么

- 合并两套代码：保留本工程原有的**拍题、口语、语音、复盘**端侧能力，同时补入计划、错题、随堂测、闪卡、知识地图、学情洞察、评测中心、系统接入等业务页面，功能面与 Web 端对齐。
- 统一了公共层：一个 `ApiClient`（静态 `get/post/send` + 实例 `request/upload`）、一个 `Store`（token / 目标 / 昵称 / 服务地址）、一份 `Models`、一套 `Theme`。
- 主界面改为单个 `Index` 页的五个标签：**今日 / 计划 / 练习 / 洞察 / 我的**；详情页用 `router.pushUrl` 进入，顶部带返回。
- 补齐后端接口差异：新增 `POST /api/goals/{goal_id}/tasks/{task_id}/status` 别名端点（见 `backend/app/api/plan.py`），并提供回归用例 `backend/tests/test_harmony_task_status.py`。

## 二、页面与入口

| 页面 | 文件 | 说明 |
| --- | --- | --- |
| 登录 / 注册 | `pages/LoginPage.ets` | 先确认服务地址，再登录或注册（学生 / 教师 / 教务）；已有 token 直接进首页 |
| 主框架 | `pages/Index.ets` | 五标签容器；「我的」内含更多功能入口与退出登录 |
| 今日 | `pages/Dashboard.ets` | 目标、剩余天数、连续打卡、教练提醒、今日任务（可直接完成），以及拍题 / 口语 / 复盘快捷入口 |
| 计划 | `pages/Plan.ets` | 按天分组的任务，完成 / 跳过 |
| 练习 | `pages/Practice.ets` | 随堂测生成与提交、错题与掌握度速览 |
| 洞察 | `pages/Insights.ets` | 热力图、能力雷达、疲劳、成就、AI 报告、7/14/30 天预测 |
| 错题本 | `pages/Mistakes.ets` | 四类错因全量统计、错题列表、知识点掌握度 |
| 完整随堂测 | `pages/Quiz.ets` | 独立成页的随堂测，含解析与易错点 |
| 闪卡 | `pages/Flashcards.ets` | 翻卡、记住 / 没记住、本轮进度 |
| 知识地图 | `pages/KnowledgeMap.ets` | 节点、关系、候选与已验证漏洞、风险预警 |
| 评测中心 | `pages/EvalCenter.ets` | 运行评测、历史记录、逐题结果、合成学员 |
| 系统接入 | `pages/Integrations.ets` | 接入项状态与应用运行信息（版本、LLM、缓存、华为云） |
| 拍题 | `pages/CapturePage.ets` | 相机 / 相册 → `POST /cloud/ocr/extract` → 保存错题 |
| 口语 | `pages/CoachPage.ets` | 多轮教练会话、录音上传、本机听写与朗读 |
| 复盘 | `pages/ReviewPage.ets` | 今日复盘与逐条要点 |
| 设置 | `pages/SettingsPage.ets` | 服务地址、当前账号、退出登录 |

## 三、目录结构

```text
clients/harmonyos/
├── AppScope/                       # bundleName、版本、应用图标
├── entry/src/main/
│   ├── module.json5                # 入口 Ability、网络/相机/麦克风权限、明文 HTTP 配置
│   ├── ets/
│   │   ├── entryability/EntryAbility.ets   # 启动时初始化 ApiClient 与 Store
│   │   ├── common/
│   │   │   ├── ApiClient.ets       # 统一 HTTP、401 处理、上传、服务地址持久化
│   │   │   ├── Store.ets           # token / 目标 / 昵称持久化 + AppStorage 同步
│   │   │   ├── Models.ets          # 与 backend/app/schemas.py 对齐的 interface 与空值工厂
│   │   │   ├── Theme.ets           # 颜色、格式化、加载/错误提示组件
│   │   │   └── AppNav.ets          # 详情页底部返回条
│   │   └── pages/                  # 16 个页面（见上表）
│   └── resources/                  # 字符串、颜色、图标、main_pages.json、network_config.json
└── build-profile.json5             # compileSdk 5.0.3(15) / compatible & target 5.0.0(12)
```

## 四、构建（已在本机验证通过）

环境：DevEco Studio 5.0（`D:\HUAWEI\DevEco Studio`），SDK `5.0.3(15)`，Node 与 ohpm 使用 IDE 自带版本。

命令行构建：

```powershell
$env:PATH = "D:\HUAWEI\DevEco Studio\jbr\bin;D:\HUAWEI\DevEco Studio\tools\node;D:\HUAWEI\DevEco Studio\tools\ohpm\bin;" + $env:PATH
$env:DEVECO_SDK_HOME = "D:\HUAWEI\DevEco Studio\sdk"
Set-Location D:\90\clients\harmonyos
& "D:\HUAWEI\DevEco Studio\tools\hvigor\bin\hvigorw.bat" --mode module -p product=default assembleHap --no-daemon
```

产物：`entry/build/default/outputs/default/entry-default-unsigned.hap`（约 912 KB）。

`jbr\bin` 必须加进 `PATH`，否则 `PackageHap` 会报 `spawn java ENOENT`；缺 `System32` 时会报 `spawn cmd.exe ENOENT`。

## 五、签名与运行状态

- 工程 `build-profile.json5` 的 `signingConfigs` 为空，构建产物是**未签名 HAP**，不能直接安装到真机或模拟器。
- 需要签名时：DevEco Studio 打开本目录 → `File → Project Structure → Signing Configs` → 勾选 `Automatically generate signature`（需登录华为账号），或手工配置证书与 profile。
- 本机没有连接任何设备（`hdc list targets` 为空），因此**未做安装与运行时联调**；已完成的验证是 ArkTS 全量编译 + HAP 打包 + 后端接口单测。

## 六、服务地址

默认 `http://127.0.0.1:8000`（`backend/run.py` 默认端口）。真机调试时在登录页或「我的 → 设置」里改成电脑的局域网地址，例如 `http://192.168.1.20:8000`；后端需监听 `0.0.0.0`，并放行对应端口。工程已允许明文 HTTP（`network_config.json`），仅用于开发联调，正式发布应改 HTTPS。

## 七、接口映射

| 能力 | 方法与路径 |
| --- | --- |
| 登录 / 注册 / 退出 | `POST /api/auth/login`、`/auth/register`、`/auth/logout` |
| 今日 | `GET /api/dashboard?goal_id=` |
| 目标列表 | `GET /api/goals` |
| 计划任务 | `GET /api/goals/{goal_id}/tasks` |
| 任务状态 | `POST /api/goals/{goal_id}/tasks/{task_id}/status`（本轮新增别名）；今日页完成按钮用 `PUT /api/goals/tasks/{task_id}` |
| 拍题识别 | `POST /api/cloud/ocr/extract` |
| 错题 / 统计 / 掌握度 | `GET /api/goals/{goal_id}/mistakes`、`/mistakes/summary`、`/mastery` |
| 随堂测 | `POST /api/goals/{goal_id}/quiz/generate`、`/quiz/submit` |
| 闪卡 | `GET /api/goals/{goal_id}/flashcards?limit=`、`POST /api/goals/{goal_id}/flashcards/{kp_id}/review` |
| 知识地图 / 风险 | `GET /api/goals/{goal_id}/knowledge-graph`、`/risk-forecast` |
| 洞察 / 预测 | `GET /api/goals/{goal_id}/insights`、`/twin/forecast`、`/forecast/montecarlo?days=` |
| 教练会话 | `POST /api/coach/sessions`、`GET /api/coach/sessions`、`GET/POST /api/coach/sessions/{id}`、`/close`、`POST /api/coach/sessions/{id}/voice` |
| 语音 | `POST /api/cloud/sis/recognize`、`/cloud/sis/synthesize` |
| 复盘 / 周报 | `GET /api/dashboard`、`GET /api/goals/{goal_id}/reports/latest` |
| 评测 | `GET /api/eval/runs`、`POST /api/eval/run?limit=6`、`POST /api/eval/synthetic-students` |
| 接入 / 元信息 | `GET /api/integrations`、`GET /api/meta` |

统一约定：所有请求带 `Authorization: Bearer <token>`（同时兼容 `X-Auth-Token`）；401 清 token 并回登录页；超时为 20 秒（上传 60 秒）；非 2xx 取后端 `detail`；空响应报「服务端返回空数据」。

## 八、已知限制

- **未签名、未跑真机**：见第五节，签名后需按页面顺序逐项验证。
- **拍题 / 语音依赖云端与端侧能力**：华为云 OCR、SIS 未配置时页面会明示并回落手动输入或本机能力，不会伪造识别结果。
- **图表为原生布局简化**：知识地图、雷达、热力图用列表、进度条与色块表达，不是图形化拓扑。
- **无离线缓存与推送**：断网只显示错误与重试；学习提醒仍需服务端或 Web 端。
- **目标与计划创建仍在 Web 端**：客户端负责消费计划，不提供创建目标的完整表单。
- **token 明文存储**：使用 preferences，未接加密存储。
- **无深色模式、仅中英文占位资源**：以手机竖屏为主，未针对平板与折叠屏专门布局。
