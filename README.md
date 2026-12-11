# Notepad++ 手册 AI 助手

Windows 桌面应用先从本地手册检索相关片段，再调用大模型生成带出处的中文回答。可以从仓库根目录启动交付版，也可以进入历史快照复现检索对照。

## 报告中的三个版本

| 报告阶段 | 对应代码 | 测试记录与结果 |
| --- | --- | --- |
| **版本 1 · 基线** | [独立项目](versions/1-baseline/) · [检索器](versions/1-baseline/npp_assistant/retrieval.py) | [基线评测](versions/1-baseline/reports/quality_baseline_v0.5.json)。24 道开发题中，20 道的目标章节进入前五。 |
| **版本 2 · 优化** | [独立项目](versions/2-optimized/) · [检索器](versions/2-optimized/npp_assistant/retrieval.py) · [追问处理](versions/2-optimized/npp_assistant/conversation.py) | [同题检索与会话评测](versions/2-optimized/reports/quality_v0.6.json)中，前五命中 24/24，会话与本地边界检查各通过 8/8。另有[查询扩展对照](versions/2-optimized/query-expansion/ablation.json)和[真实 API 三题记录](versions/2-optimized/api-records/live-regression_v0.9.6.json)。 |
| **版本 3 · 交付** | [根目录程序入口](app.py) · [问答编排](npp_assistant/qa.py) · [自动化测试](tests/) | [发布检查](reports/release-validation_v0.9.7.txt)记录 106 项自动化测试与 Windows 发布包自检。[单题 API 用量](reports/context-comparison_v0.9.7.json)记录检索组和全文组分别输入 2,057 和 327,788 token，均含初稿与复核两次调用。 |

版本 2 汇集了同一优化阶段的两次实验。检索与追问的源码快照对应构建 0.6，三题 API 实测对应稍后的构建 0.9.6，完成 6 次生成，按手册核对通过 2/3。可用[实测构建清单](versions/2-optimized/api-records/manifest_v0.9.6.json)核对该次运行的程序。版本 3 对应交付构建 0.9.7。

## 仓库导读

- [工程化设计与交付边界](docs/engineering.md)及[架构决策记录](docs/adr/001-desktop-architecture.md)。

- [模块设计与实际核心代码](docs/module-design.md)：按17个主题解释输入、输出、设计与源码位置。
- [系统架构与请求流程](docs/architecture.md)：离线准备、在线问答、信任边界和模块协作。
- [测试方法与结果口径](docs/testing.md)：自动化检查、检索对照和真实模型人工评分。
- [版本与验证记录](reports/README.md)及[修改记录](CHANGELOG.md)。

![程序实际窗口：本地检索，不是模型回答](docs/assets/app-offline.png)

上图为程序实际离线检索窗口。真实问答需要用户本地配置Key，不把截图当作模型质量证明。

当前版本 v0.9.7 支持在同一会话中隔轮回到旧话题。追问明确提到旧话题时，程序会找回仍在会话记录中的最近一组相关问答。模型问答会分别生成初稿和自查答复，等待时间和 Token 用量可能增加。接口契约和发布验证见[工程化说明](docs/engineering.md)。

沿用0.5的具体插件名称资料检查：全库没有该名称资料时直接说明无法确认，不调用API套用通用安装步骤；已有资料时优先提供对应片段。名称识别和主题识别均为启发式规则；程序核对引用编号，模型根据片段正文复核事实，不能宣称完全消除幻觉。

硅基流动“测试连接”使用官方GET /models接口，不发送生成请求；列表认证通过不代表生成权限、余额和问答质量已验证。其他平台使用最多256个Token的短生成探测。点击测试显示独立诊断窗口和等待计时，单次网络操作超时不超过15秒，不自动重试。Key会清理首尾空白和零宽复制字符；内部非法字符在发送前明确提示，不打印密钥内容。

响应解析兼容字符串和文字块列表。空正文、仅思考字段、长度截断、无效格式、HTTP200业务错误分别提示，并显示脱敏后的响应结构、finish_reason和本次Token计数；不把思考字段当作最终答案，不展示原始响应正文。普通问答继续使用用户设置的超时和原有重试策略。真实平台联调仍需本地Key。

Python + PySide6 的 Windows 11 x64 课程项目。采用本地文本索引检索，结合大模型 API 生成附来源的回答，支持当前会话连续追问。

## 直接运行

本仓库提供源码、手册、测试和打包配置。按下文「打包」生成 EXE 后，可使用以下步骤。

1. 双击 `release/NotepadManualAssistant_v0.9.7.exe`。程序不要求安装 Python 或 Notepad++。如旧版正在运行，关闭旧版后再打开此版本，窗口标题包含“0.9.7”。
2. 不填 Key 也可以勾选“仅检索文档”，提问后查看右侧片段。此模式不是 AI 回答，不保留追问上下文。
3. 打开“API 设置”，填写你自己的 Key，核对模型名和服务地址。默认地址为 DeepSeek 官方 API；模型名可修改。
4. 点击“测试连接”。硅基流动接口认证通过后，取消“仅检索文档”，发送简单问题验证生成。其他平台测试可能产生生成用量；问答按平台当前规则计费。
5. 连续追问沿用当前会话；“新建对话”清空上下文。右侧显示本轮提供给模型的候选证据，回答中的编号对应这些片段。

常用电脑可在“API 设置”中勾选“记住 API Key”再保存。密钥由 Windows DPAPI 加密，与当前 Windows 用户和服务地址绑定。取消勾选或清空 Key 后保存，会删除已保存的密钥。

跨电脑演示时，在自己的电脑上解压演示包，打开新版 EXE，在“API 设置”填好服务地址、模型、Key，再点击“导出演示配置”。将生成的 `NotepadManualAssistant.demo.json` 与 PPT、EXE 放在同一目录，目标电脑上的程序会自动载入配置。导出文件以明文携带 Key，拿到文件的人可以使用这把 Key。请仅私下携带，演示结束后从共用电脑移除该文件。发布包不包含导出文件。

问题、近期对话和相关文档会发送给配置的 API 服务商。应用不自动读取本机 Notepad++ 的文件和设置。普通配置、加密密钥、索引缓存和脱敏日志位于 `%LOCALAPPDATA%/NppManualAssistant`。

请求超时不自动重发，以免产生重复费用。限流或部分临时服务错误最多重试一次。请求期间关闭窗口会等待当前请求结束，最长受超时与重试影响；不会强行销毁运行中的线程。

## 从源码运行

建议 Python 3.12 x64。在项目目录打开 PowerShell：

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-lock.txt
.venv\Scripts\python app.py
```

依赖版本固定；完整依赖快照见 `requirements-lock.txt`。程序只使用 PySide6 Essentials 的 Widgets/Core/Gui，不依赖 WebEngine 或浏览器。

## 知识库与索引

- `resources/docs`：六类中文导读，属于课程项目整理版。
- `resources/originals`：12 个官方 Markdown 原始快照。
- `resources/official_docs`：保留来源、去除网页元数据后供检索的官方内容。
- `resources/sources.json`：固定的 Git 提交、采集时间和原文 SHA-256。
- `resources/index.json`：376 个片段的预建索引。
- `resources/MANUAL-LICENSE.txt`：官方手册版权及 GNU FDL 原文。

检索使用中文字符二元组、英文词和术语别名，采用 BM25 风格排序；不下载嵌入模型、不使用向量数据库。它是 RAG 的文本检索实现。索引分数仅用于排序，不代表事实正确概率。

更新中文内容后重建索引：

```powershell
.venv\Scripts\python scripts/rebuild_index.py
```

需要联网更新官方快照时执行下列脚本。它会固定本次获取的提交，下载后重新建立索引；更新后必须重新核对中文导读并运行测试。

```powershell
.venv\Scripts\python scripts/prepare_knowledge.py
```

运行时检查文档指纹；索引缺失或过期时在用户缓存目录重建。重建不会覆盖安装目录中的资源。

## 测试

```powershell
.venv\Scripts\python scripts/run_tests.py
.venv\Scripts\python scripts/evaluate.py
.venv\Scripts\python scripts/evaluate_quality.py
```

依次执行106项自动化检查、原20题检索回归和40个开发诊断场景，均使用离线数据或模拟响应。诊断包含24道检索题、8个上下文场景和8个边界场景。检索测试衡量手册证据命中情况。检索优化历史见 [v0.6 优化策略](reports/history/v0.6/优化策略与验证_v0.6.md)和[早期测试报告](reports/测试报告.md)。

真实 API 验收可使用界面逐题测试，或运行下列脚本。脚本会明确提示费用，并通过隐藏输入接收 Key，不保存 Key；输出结果需人工核查。

```powershell
.venv\Scripts\python scripts/live_evaluate.py
```

## 打包

```powershell
.venv\Scripts\python scripts/build_release.py
```

在 Windows x64 上构建 Windows x64 发布包。EXE 内含运行时与文档，首次启动需解压到临时目录。未签名版本可能显示系统信誉提示；本项目不包含代码签名。

打包配置会排除构建环境中可能被错误收集的第三方`icuuc.dll`，避免覆盖Qt所需的Windows 11系统ICU。请保留此规则；目标系统明确为Windows 11 x64。

## 模块

`ui.py` 界面与后台任务；`config.py` 普通配置；`knowledge.py` 文档与索引生命周期；`retrieval.py` 排序检索；`topics.py` 主题线索；`conversation.py` 会话上下文；`answer_policy.py` 本地追问与回答提示；`evidence.py` 具体插件资料检查；`qa.py` 问答编排；`llm.py` API；`diagnostics.py` 脱敏诊断。

## 已知限制

1. v0.9.5 的两道真实 API 基础题均通过，见[测试记录](reports/live-smoke_v0.9.5.json)。独立题集的模型评分和真实限流表现仍需验收。
2. 已在开发机做 Qt 自动化检查；无 Python 的干净 Windows 11 环境仍需最终验收。
3. 追问采用近期用户问题的启发式补全，复杂指代不保证正确；不包含额外的模型问题改写调用。
4. 引用编号检查只验证编号属于本轮证据；模型复核结论是否有依据；真实模型正确性、简洁性和支持性仍需人工核对，评分标准见 `reports/人工评分标准.md`。
5. 中文导读不是逐字官方翻译；版本差异和长尾问题应核对英文原文。
6. 不保存会话，不提供跨会话记忆；第一版不包含流式输出、用户文档上传或多供应商专用适配。

## 文档版权与修改记录

官方手册版权为 Don HO 及贡献者，按 GNU Free Documentation License 1.3 或更高版本提供，无不变章节、封面或封底文本。随附英文原文、来源清单和完整许可。中文导读为本课程项目于 2026-10-21 整理的修改/导读版本，文档部分沿用同一许可；未声称获得 Notepad++ 官方背书。修改记录：新增六类中文导航和教学示例；移除检索副本的 YAML 页面元数据，保留原始快照。

第三方运行依赖及许可证信息见 `THIRD_PARTY_NOTICES.md` 与发布包附带的 `third_party_licenses`。

