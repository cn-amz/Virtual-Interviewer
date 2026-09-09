# 资料就绪与 JD 分析回显设计

## 目标

第一阶段解决 `docs/unresolved-issues.md` 中的 #20 与 #22：新克隆用户只通过页面上传简历、创建 JD 并配置百炼 API 后即可开始第一次面试；已经生成的 JD 分析在刷新页面后仍可查看，并可由用户明确触发重新分析。

## 根因结论

### 首次面试资料

实时面试的真实调用链是 `load_interview_context` -> `profile.json`、选定简历、选定 JD 和可选的 JD 分析。它不读取 `prompt.txt` 或 `qa_bank.md`。

`GET /api/profiles/{profile_id}/session-profile` 是保留的旧接口，它仍把 `prompt.txt` 和 `qa_bank.md` 当作必填文件。这个遗留约束会让接口和 README 错误地暗示新用户必须手工修复目录。

### JD 分析回显

后端已经提供并鉴权 `GET /api/job-descriptions/{jd_id}/analysis`，分析结果也已持久化为 `*.analysis.json`。前端 API 客户端没有对应读取函数，资料管理页只在本次点击分析成功后把响应保存在组件内存中，因此刷新后只能看到“已有面试重点”状态，不能查看内容。

## 已确认决策

1. `prompt.txt` 和 `qa_bank.md` 是可选扩展资料，不再作为首次面试或遗留会话资料接口的硬依赖。
2. 不在上传简历时自动生成这两个文件；空文件会制造“已经配置”的假象，也没有进入当前实时提示词链路。
3. 保留现有 `SessionProfile` 响应结构；文件缺失时 `prompt` 和 `qa_bank` 返回空字符串，已有文件继续原样读取。
4. JD 分析读取复用现有 GET 接口，不新增路由、不改变持久化格式。
5. 已分析的 JD 显示“查看分析”和“重新分析”；未分析的 JD 显示“AI 分析面试重点”。
6. “查看分析”不得触发新的模型调用；“重新分析”继续调用现有 POST 分析接口。
7. 重新分析失败时保留当前已显示的旧分析，并显示错误，避免用户误以为旧数据丢失。

## 后端行为

`ProfileLoader.load_session_profile(profile_id, jd_id)` 继续验证 `profile.json` 和 JD 是否存在。读取可选文本时：

- 文件存在：按 UTF-8 原样读取。
- 文件不存在：返回空字符串。
- 其他读取错误：保留异常，不静默吞掉权限或编码问题。

JD 分析接口保持不变：

- `GET /api/job-descriptions/{jd_id}/analysis` 返回保存的 `JobDescriptionAnalysis`。
- 没有保存结果时返回 404。
- `POST /api/job-descriptions/{jd_id}/analyze` 重新计算并覆盖该 JD 的分析文件。

## 前端交互

API 客户端增加 `getJobDescriptionAnalysis(jdId): Promise<JobDescriptionAnalysis>`，携带现有鉴权头并调用 GET 接口。

资料管理页按 `analysis_ready` 渲染操作：

- 未分析：`AI 分析面试重点`。
- 已分析：`查看分析`、`重新分析`。
- 查看中或分析中：禁用对应 JD 的分析操作，避免重复提交。

分析详情继续显示标题、岗位族、实际方向、关注点、初始提示词与来源，并补充：

- 问题策略。
- 更新时间。
- 分析模式。
- 降级或分析错误（存在时）。

## 验证

1. 缺少 `prompt.txt` 和 `qa_bank.md` 时，`load_session_profile` 仍返回完整 profile/JD，两个可选字段为空。
2. 已存在可选文件时，读取行为不变。
3. 前端 GET 客户端使用正确 URL、方法和鉴权头。
4. 刷新资料管理页后，已分析 JD 可通过“查看分析”恢复详情，且不发起 POST。
5. “重新分析”成功后更新详情与列表状态。
6. 后端完整测试、前端测试和生产构建全部通过。

## 非目标

- 本阶段不把 `qa_bank.md` 接入检索增强。
- 本阶段不自动从简历生成结构化技能、项目或候选人提示词。
- 本阶段不修改 JD 分析模型、提示词或联网搜索供应商。
- 本阶段不修改实时语音、面试编排、评分或能力树。
