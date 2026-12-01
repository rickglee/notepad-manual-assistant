# 测试方法与结果口径

## 本地复现

在Windows x64、Python3.12环境安装`requirements-lock.txt`后执行：

```powershell
python scripts/run_tests.py
python scripts/evaluate.py
python scripts/evaluate_quality.py --output reports/quality_ci.json
python scripts/check_evaluation.py
```

这些命令不调用真实API。Qt测试使用offscreen模式，界面渲染检查仍需查看实际截图。

## 三层测试

| 层次 | 方法 | 可以证明 | 不能证明 |
| --- | --- | --- | --- |
| 程序行为 | 109 项 unittest，临时文件、MockTransport与Qt控件操作 | 规则、错误处理和线程状态符合预设断言 | 服务商实时可用性、模型事实正确率 |
| 检索回归 | 原20题与新增24道不同措辞题 | 预期章节是否在前k个候选中 | 证据充分、生成正确、独立泛化 |
| 真实问答 | 用户本地填写Key后逐题调用、人工核对 | 给定模型和版本下的实际回答表现 | 样本覆盖范围外的表现 |

新增40场景开发诊断包含24个检索、8个上下文、8个本地边界场景。同一题集和同一文档对照v0.5与v0.6，原始结果带有题集SHA-256及文档指纹，见[v0.5 基线](../reports/history/v0.5/quality_baseline_v0.5.json)与[v0.6 结果](../reports/history/v0.6/quality_v0.6.json)。

| 指标 | v0.5 | v0.6 |
| --- | --- | --- |
| 不同措辞Hit@1 | 15/24 | 18/24 |
| 不同措辞Hit@5 | 20/24 | 24/24 |
| MRR@5 | 0.7222 | 0.8646 |
| 上下文场景 | 5/8 | 8/8 |
| 本地边界场景 | 4/8 | 8/8 |

这是已参与优化的开发题集。命中按标题关键词判断，每题未穷尽标注所有相关片段，因此不报告为完整文档级召回，更不报告为模型准确率100%。

## GitHub自动检查

`Windows validation`在main推送、PR和手动运行时执行测试和离线评测。CI对原回归、扩展命中及上下文/边界场景设置退化门槛，报告作为14天有效的Actions artifact保存。Actions使用已核验的固定提交SHA。

需要EXE时，在Actions手动运行并勾选`build_exe`。流程先测试，再构建，并直接执行发布包离线自检；成功后可在运行页下载Windows x64 artifact。源码仓库不直接跟踪EXE或本地Key。

## 真实模型评分

运行`python scripts/live_evaluate.py`，显式输入RUN确认费用后隐藏输入Key。脚本保存30道单轮与5组三轮结果，正确性、来源支持、完整性、追问与边界、简洁性均初始为待人工评分。

评分标准见[人工评分标准](../reports/人工评分标准.md)。调用失败单独统计；不能将失败题从分母中悄悄删除。v0.9.5 的 [DeepSeek API 冒烟测试](../reports/live-smoke_v0.9.5.json)用两道短题核对回答与手册引用，两题均通过。它只覆盖插件安装菜单和替换快捷键。独立题集的人工评分待完成。


## 工程回归与发布

v0.7 新增 18 项回归，覆盖配置类型、原子写失败与并发、缓存复用、索引校验、策略与接口、诊断线程隔离及发布清单破坏/越界。保持原开发检索题的预期，不把结构重构包装成生成准确率提升。

发布使用`python scripts/build_release.py`，版本从`__init__.py`读取，检查锁定依赖及实际EXE，再生成与当前版本匹配的发布清单（例如 `release/manifest_v0.9.5.json`）。详情见[工程化说明](engineering.md)及[历次发布记录](../reports/README.md)。
