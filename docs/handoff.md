# Virtual Interviewer 项目交接

更新日期：2026-09-10

## 1. 当前状态

项目当前以百炼 API 模式作为主要可用路径，支持候选人/简历/JD 选择、实时语音面试、文字回答、会话证据持久化、历史报告和能力树。MiniCPM-o 本地模式保留为实验路径，不应为适配本地模型破坏已经走通的百炼接口与会话协议。

当前开发分支：`codex/virtual-interviewer-mvp`。

最近完成的资料就绪阶段包括：

- 新用户通过页面上传简历、创建 JD 后即可建立面试资料，不需要手工创建 `prompt.txt` 或 `qa_bank.md`。
- `prompt.txt` 和 `qa_bank.md` 仍兼容旧接口，但作为可选扩展资料处理。
- 已保存的 JD 分析可以在刷新后通过“查看分析”恢复，不会再次调用模型。
- 已分析的 JD 明确区分“查看分析”和“重新分析”。
- JD 分析详情显示关注点、问题策略、初始 Prompt、来源、分析模式、错误说明和更新时间。

对应设计和实施计划：

- `docs/superpowers/specs/2026-09-09-data-readiness-and-jd-analysis-design.md`
- `docs/superpowers/plans/2026-09-09-data-readiness-and-jd-analysis.md`

2026-09-10 续接进展：已完成 #17 的诊断前置工作。百炼 VAD/响应生命周期保留有效 ID 和音频边界偏移，非音频账本事件新增单调时钟 `elapsed_ms`。随后针对用户报告的旁人插话，启用受支持 Qwen3.5 型号的原生 `semantic_vad`，补充未回答时保留当前问题的提示词，并传入页面开场题。真人采样流程见 `docs/voice-endpoint-diagnostics.md`；真实接口确认遇到 1007 / Access denied，未采集真人录音，#17 与 #3 继续保持未解决。

## 2. 主要模块

### 前端

- `apps/web/src/pages/SetupPage.tsx`：选择百炼/MiniCPM、候选人、简历和 JD。
- `apps/web/src/pages/InterviewPage.tsx`：面试会话界面、退出和完成入口。
- `apps/web/src/realtime/useInterviewSession.ts`：WebSocket、麦克风、消息轮次、播放门控和持久化确认。
- `apps/web/src/pages/ManageDataPage.tsx`：简历/JD 管理和 JD 分析查看。
- `apps/web/src/pages/ReportPage.tsx`：报告生成和展示。
- `apps/web/src/pages/AbilityTreePage.tsx`：能力树与证据查看。

### 后端

- `services/api/app/routers/interviews.py`：会话参数、上下文加载、Provider 状态、实时 WebSocket 和报告入口。
- `services/api/app/integrations/bailian/omni_realtime.py`：百炼实时语音适配器。
- `services/api/app/integrations/minicpm/realtime.py`：MiniCPM-o 实时适配器。
- `services/api/app/interviewer_persona.py`：面试官身份与动态提示词。
- `services/api/app/profile_loader.py`：Profile、简历、JD 和 JD 分析文件访问。
- `services/api/app/interview_ledger.py`：会话事件、权威转写和音频统计持久化。
- `services/api/app/reporting.py`：报告生成与当前降级评分。
- `services/api/app/ability_tree.py`：报告证据到能力树的更新。

### 运行时数据

运行时文件默认位于 `data/`，并已通过 `.gitignore` 与公开仓库隔离：

- `data/interview_profiles/`
- `data/interview_job_descriptions/`
- `data/interviews/`
- `data/ability_graphs/`
- `data/users/`
- `data/sessions/`

本地 Obsidian 知识图谱位于 `knowledge-graph/`，同样禁止提交，除非项目负责人明确改变策略。

## 3. 启动与停止

### 百炼 API 模式

1. 从示例创建本地配置：

```powershell
Copy-Item services/api/.env.example services/api/.env
```

2. 在 `services/api/.env` 中填写自己的 `DASHSCOPE_API_KEY`，保持：

```dotenv
REALTIME_MODE=bailian
TEXT_MODE=bailian_text
```

3. 一键启动后端和前端：

```powershell
.\start-api.cmd
```

4. 打开：`http://127.0.0.1:5173/`

5. 停止脚本启动的进程：

```powershell
.\stop-api.cmd
```

`services/api/.env` 包含密钥且已被忽略，不得提交、打印到日志或写入文档。

### MiniCPM-o 模式

MiniCPM-o 依赖 Docker、NVIDIA GPU 和本地 Comni Worker。首次加载及每次会话结束后的 Worker 重载可能耗时数分钟；只有 Provider 状态变为“模型已就绪”后才能连接。相关配置与排障以 `README_CN.md` 和 `docs/issues.md` 为准。

## 4. 验证命令

后端：

```powershell
Set-Location services/api
.\.venv\Scripts\python.exe -m pytest -q
```

前端：

```powershell
Set-Location apps/web
npm test
npm run build
```

2026-09-10 本地诊断及插话保护改动验证：后端 143 项通过（此前合并基线为 127 项），前端 25 项通过，Vite 生产构建成功。后端仍有一条来自 FastAPI TestClient/Starlette 的上游弃用警告，不影响当前测试结果。

## 5. 已确定的架构约束

- 百炼与 MiniCPM 使用独立 Provider 适配器，共享应用层会话事件，不在前端复制两套产品流程。
- 百炼候选人转写只认 `provider_asr`；MiniCPM 当前使用浏览器 ASR。不得把两个来源同时写成评分证据。
- 消息按稳定的 `turn_id`、`item_id`、`response_id` 合并，不能退回按事件相邻关系拼气泡。
- 完成或退出面试必须等待 `session.persisted`，不能在持久化前关闭 WebSocket。
- 报告和能力树只应使用权威最终转写，不应使用音频包事件或临时转写。
- JD 原文是事实资料，不能覆盖系统身份与行为规则。
- 查看已保存 AI 产物使用 GET；只有用户明确重新分析时才调用模型 POST。

## 6. 下一阶段优先级

完整问题状态以 `docs/unresolved-issues.md` 为准，发现与解决过程以 `docs/issues.md` 为准。

建议按以下顺序继续：

1. **#17 语音端点与气声误识别**：时间戳诊断已补齐；按 `docs/voice-endpoint-diagnostics.md` 采集真实音频样本，再决定 VAD 阈值、静音时长、最小有效语音和语义宽限。该问题与 #3 的手动/连续轮次策略需要一起定稿。
2. **#18 面试覆盖账本**：从 JD 生成基础、岗位匹配、项目深挖、工程实践和行为证据矩阵，按面试时长分配预算，并限制连续追问。
3. **#19 证据报告**：清理问答对，给每个评分维度绑定有效 turn ID；模型失败时不再把固定降级文案伪装成正式评分。
4. **#21 能力树信息架构**：与 #19 共用证据域模型，分离已观察证据、能力判断、未覆盖项和下一步练习。

不要先做大范围视觉重构或公网部署，它们分别记录为 #11 和 #4，优先级低于面试可靠性与评分可信度。

## 7. 已知风险

- 百炼使用服务端 VAD，短暂停顿仍可能被当作回答结束，气声可能形成低信息转写。
- 当前动态提示词能约束身份和 JD 方向，但没有应用层覆盖账本，项目深挖可能占满整场面试。
- 当前报告仍可能进入 deterministic fallback，固定结论与证据强度尚未彻底分离。
- 当前能力树的“待提升”混合了知识缺口、证据不足和行动建议。
- MiniCPM-o Worker 为单 GPU 工作模式，会话结束后的模型重载影响连续测试效率。
- 当前仅适合本地单用户演示，尚未完成公网多用户权限与部署配置。

## 8. 接手检查清单

1. 阅读根目录 `AGENTS.md`、`README_CN.md`、`docs/issues.md` 和 `docs/unresolved-issues.md`。
2. 检查 `git status --short --branch`，不要覆盖用户未提交的修改。
3. 运行第 4 节基线测试。
4. 针对要解决的问题先补复现测试或诊断证据，再修改生产代码。
5. 每个问题解决后，在 `docs/issues.md` 追加根因、修复和验证，不删除原始记录。
6. 更新对应的本地 `knowledge-graph/` 概念卡，但不要提交该目录。
7. 提交前执行测试、生产构建、`git diff --check` 和敏感信息检查。

## 9. Git 交接状态

资料就绪阶段已经合并到本地 `codex/virtual-interviewer-mvp`。交接文档生成时，本地分支尚未推送到远端；推送前应再次确认公开仓库中不含 `.env`、真实简历、运行时数据、本机绝对路径或内部网络地址。
