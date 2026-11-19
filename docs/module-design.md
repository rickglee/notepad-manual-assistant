# v0.7 模块设计与实际核心代码

所有节选来自当前源码，不是伪代码。源文件链接保留完整上下文。工程边界与未完成验收见[工程化说明](engineering.md)。

## A1 界面与后台任务

职责：接收操作，显示答案、来源与诊断状态。输入：用户操作和后台结果。输出：任务、界面状态和会话历史。

Window负责控件与状态，Job负责执行耗时任务。state、result、error三个信号分别传递进度、结果和可解释错误。start_job记录当前会话标识，结果只在标识仍一致时交给界面。发送、配置和测试按钮在任务期间禁用；关闭时等待线程结束。仅检索模式不调用API，也不提交问答历史。

[npp_assistant/ui.py:71–74](../npp_assistant/ui.py#L71-L74)

```python
class Job(QThread):
    state=Signal(str)
    result=Signal(object)
    error=Signal(str)
```

[npp_assistant/ui.py:255–258](../npp_assistant/ui.py#L255-L258)

```python
token=self.session
self.job.state.connect(lambda text:self.status.setText(text) if not session_bound or token==self.session else None)
self.job.result.connect(lambda result:success(result) if not session_bound or token==self.session else None)
self.job.error.connect(lambda message:self.handle_error(message) if not session_bound or token==self.session else None)
```

网络任务在 QThread 中执行，信号返回主线程。会话标识过滤过期结果，避免旧答案进入新对话。

## A2 配置与 Key 边界

职责：管理普通配置，不持久化 Key。输入：API 地址、模型、超时。输出：经验证的 Settings 对象。

Settings数据类只包含base_url、model、timeout。validate拒绝HTTP、带用户名密码、查询参数或片段的地址，模型非空，超时为5～180秒。load遇到损坏文件回退默认设置。配置与日志都在用户LOCALAPPDATA目录，避免安装目录不可写的问题。Key不在Settings中，不会被asdict写入。

[npp_assistant/config.py:41–45](../npp_assistant/config.py#L41-L45)

```python
def save(self):
    self.validate()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    target = DATA_DIR / 'settings.json'
    atomic_json(target,asdict(self))
```

只序列化普通设置，Key 由窗口内存单独持有。先写临时文件再替换，避免配置写入中断后损坏。

## A3 知识片段与索引

职责：把 Markdown 转为可检索、可追溯的片段。输入：中文导读、官方原文和来源。输出：片段、文档指纹与词频统计。

document_paths读取六类中文导读和12章官方原文。build_index维护标题层级，按标题切块，正文较长时等段落边界再切；2200字符是触发条件，并非强行截断。来源可从片段内覆盖继承。SHA-256指纹检查文档变化；索引结构或指纹不符时在用户缓存重建。片段编号属于当前索引，重建后不保证跨版本永久不变。

[npp_assistant/knowledge.py:36–42](../npp_assistant/knowledge.py#L36-L42)

```python
def flush():
    content = '\n'.join(body).strip()
    if content:
        local_source=re.search(r'^来源：\s*(https://\S+)',content,re.M)
        chunks.append(dict(id=f'C{len(chunks)+1:04}', file=path.name,
            title=' / '.join(headings), text=content, source=local_source.group(1) if local_source else url))
    body.clear()
```

每个片段保留编号、标题、正文和来源。按标题与段落切分，代码围栏中的井号不当作标题。

## A4 文本特征与相关性排序

职责：为当前问题返回候选证据。输入：查询、片段和预计算统计。输出：默认前 5 个片段及排序分数。

中文采用相邻双字片段，英文采用词项；人工术语别名连接中英文。标题重复计入词频。原词与扩展词分权，避免普通扩展词过度主导排序。英文别名按边界触发；自动换行与换行符分开扩展。k1=1.2，b=0.75。分数用于相关性排序，不能解释为正确概率；0.35是开发经验参数。

[npp_assistant/retrieval.py:58–62](../npp_assistant/retrieval.py#L58-L62)

```python
original=set(tokenize(query))
added=set(tokenize(expand(query)))-original
# Aliases improve recall but must not drown out the user's own words.
terms={term:1.0 for term in original}
terms.update({term:0.35 for term in added})
```

[npp_assistant/retrieval.py:67–71](../npp_assistant/retrieval.py#L67-L71)

```python
for term,weight in terms.items():
    frequency = counts[term]
    if frequency:
        idf = math.log(1+(len(self.chunks)-self.df[term]+0.5)/(self.df[term]+0.5))
        score += weight*idf*frequency*2.2/(frequency+1.2*(0.25+0.75*length/self.average))
```

原词权重 1.0，扩展词权重 0.35。BM25 风格评分综合区分度、词频饱和及长度修正。

## A5 主题线索与话题切换

职责：判断能否延续前文。输入：当前问题、当前话题的问题。输出：是否继承上下文。

detect_topics使用有限的领域关键词与正则，不是训练得到的语义分类模型。carry_context先检查是否存在前文和追问线索，然后比较主题。当前明确主题与前文不相交时切换话题。插件代词追问快捷键作为例外继续继承。ASCII词边界兼顾紧邻中文的UTF-8等词项。复杂指代仍可能误判。

[npp_assistant/topics.py:38–46](../npp_assistant/topics.py#L38-L46)

```python
current=detect_topics(question)
earlier=detect_topics(' '.join(previous))
# "它的快捷键" still refers to a named plugin, rather than switching to general shortcuts.
if current=={'shortcut'} and 'plugin' in earlier and re.search(r'它|这个插件|该插件',question):
    return True
# An explicitly named new topic wins even when the sentence starts with "那".
if current and earlier and current.isdisjoint(earlier):
    return False
return True
```

明确的新话题优先于“那”等追问开头。“它的快捷键”仍可指向当前插件，避免丢失名称。

## A6 连续追问与历史预算

职责：保存当前会话，组织检索上下文。输入：本轮问题和已接受的问答。输出：检索查询与有限模型历史。

context_questions在已有用户消息中重建当前话题，普通追问保留话题锚点及最近追问，比较问题保留最近两个问题。retrieval_query组合这些问题与当前原问题。history(question)只选择当前需要的历史；总内存最多20条消息。成功且仍属于当前会话时才由UI提交，预览模式不提交。

[npp_assistant/conversation.py:21–22](../npp_assistant/conversation.py#L21-L22)

```python
def retrieval_query(self, question):
    return ' '.join(self.context_questions(question)+[question])
```

[npp_assistant/conversation.py:25–32](../npp_assistant/conversation.py#L25-L32)

```python
messages=self.messages
if question is not None:
    selected=self.context_questions(question)
    if not selected:
        return []
    start=next((i for i in range(len(messages)-1,-1,-1)
                if messages[i]['role']=='user' and messages[i]['content']==selected[0]),len(messages))
    messages=messages[start:]
```

追问保留起始问题与最近追问；独立新问题清除旧话题影响。请求历史最多 8 条、10000 字符。

## A7 具体插件的证据检查

职责：防止通用文档证明具体插件事实。输入：名称、全库标题与正文。输出：名称对应片段或资料不足提示。

plugin_names排除Plugins Admin等界面词、快捷键和部分平台版本词，提取英文及明确标记的中文插件名。mentions使用名称边界，NppExecPro不等于NppExec。已有名称资料优先加入模型证据，但提及名称仍不代表安装渠道、兼容性和默认按键已获证明。未收录不能推断不存在。

[npp_assistant/evidence.py:42–45](../npp_assistant/evidence.py#L42-L45)

```python
def plugin_evidence(question,chunks):
    names=plugin_names(question)
    matches={name:[c for c in chunks if mentions(c,name)] for name in names}
    return matches
```

[npp_assistant/qa.py:55–58](../npp_assistant/qa.py#L55-L58)

```python
named=plugin_evidence(query,self.retriever.chunks)
unknown=[name for name,chunks in named.items() if not chunks]
if unknown:
    return Answer(unknown_plugin_answer(unknown),[],'insufficient')
```

名称匹配独立于普通检索排名。全库没有资料时直接说明无法确认，不调用生成 API。

## A8 定向追问与回答检查

职责：在条件不足时追问，限制部分过度肯定。输入：问题、上下文、回答及本轮来源。输出：本地决策或校正问题列表。

preflight对无上下文的含糊设置问题、未说明对象的安装失败、尝试后仍失败等有限场景本地追问；其他场景交给模型。answer_issues先校验引用编号，再检查少数最常见原因、保证恢复等高强度措辞，并避免把不能保证恢复等否定句当成承诺。该规则可能漏检或过度要求改写，不是通用事实验证器。

[npp_assistant/answer_policy.py:44–49](../npp_assistant/answer_policy.py#L44-L49)

```python
def answer_issues(text, sources):
    allowed={c['id'] for c in sources}
    citations=set(re.findall(r'\[(C\d+)\]',text))
    issues=[]
    if not citations or not citations<=allowed:
        issues.append('引用编号缺失或不属于本轮证据')
```

[npp_assistant/qa.py:97–99](../npp_assistant/qa.py#L97-L99)

```python
remaining=answer_issues(text,sources)
if remaining:
    raise AppError('模型回答未通过检查：'+'；'.join(remaining)+'。请查看右侧检索资料，或重新提问。')
```

编号校验与强断言规则共用一次校正预算。通过检查不代表每句话都被证据支持。

## A9 RAG 问答编排

职责：协调上下文、证据和模型调用。输入：问题、Conversation、Retriever、ModelClient。输出：Answer：正文、候选来源、处理类型。

Assistant.ask验证输入，生成检索查询，先执行本地追问和插件名称检查，再检索。普通结果最高分低于经验阈值2.5时提示资料不足。正文证据预算18000字符，完全重复内容去重。SYSTEM要求事实以本轮证据为准，历史仅用于语境；用户消息有明确文档边界。生成后检查引用和措辞，最多校正一次。Answer.kind区分正常回答、追问、资料不足和范围提示。 v0.7通过SearchPort、ModelPort和冻结QueryPolicy隔离适配层，便于替身测试；每次ask由operation生成或继承请求编号。

[npp_assistant/qa.py:35–40](../npp_assistant/qa.py#L35-L40)

```python
with operation('qa') as request_id:
    answer=self._ask(question,conversation,client,status)
    answer=replace(answer,request_id=request_id,elapsed_ms=round((time.perf_counter()-started)*1000))
    log_event('qa.completed',outcome=answer.kind,elapsed_ms=answer.elapsed_ms,
              sources=len(answer.sources),generation_calls=answer.generation_calls)
    return answer
```

应用编排只依赖检索与模型契约；查询策略可注入。返回结果携带诊断编号、耗时和生成调用数。

## A10 模型 API 与异常处理

职责：封装 HTTPS 请求和响应解析。输入：消息、普通设置和运行时 Key。输出：最终正文、诊断结果或 AppError。

ModelClient通过/chat/completions发送非流式请求，解析字符串或文本块正文。HTTP200仍检查choices、message、正文、截断、业务错误和拒答；不把思考字段当成答案。Key首尾复制格式清理，内部非法字符发送前拒绝。SiliconFlow测试仅GET模型列表，不能证明生成权限或余额；其他平台短探测最多256个输出Token。错误只展示白名单字段并脱敏，不展示原始响应体。

[npp_assistant/llm.py:197–202](../npp_assistant/llm.py#L197-L202)

```python
status = response.status_code
log_event('http.completed',status=status,attempt=attempt+1)
if status in (429,502,503,504) and attempt < retries:
    log_event('http.retry',status=status,attempt=attempt+1)
    time.sleep(1)
    continue
```

仅对限流和部分临时错误有限重试；超时不自动重发，因为服务端可能已经处理并计费。

## A11 诊断日志与可解释错误

职责：提供错误类型和有限的运行记录。输入：状态、错误类型、来源编号。输出：用户提示及滚动 UTF-8 日志。

AppError表示可向用户解释的异常，后台Job捕获后通过error信号交给主线程。RotatingFileHandler每个文件约500KB、保留两个备份。logger只配置一次，避免重复添加处理器。日志调用点应只记录来源编号或异常类型，API层另负责错误白名单与脱敏，不能把异常对象随意写入日志。 v0.7增加结构事件和线程隔离的请求编号，日志目录不可写时降级；白名单限制字段名称，不是任意内容的通用脱敏器。

[npp_assistant/diagnostics.py:42–50](../npp_assistant/diagnostics.py#L42-L50)

```python
def logger():
    log = logging.getLogger('npp_assistant')
    if not log.handlers:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(DATA_DIR/'app.log', maxBytes=500000, backupCount=2, encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(message)s'))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
    return log
```

业务错误用 AppError 传递，意外错误只记类型。日志滚动限量，避免记录 Key 和完整请求。

## A12 Windows 打包与资源收集

职责：把运行时、程序和知识库一起交付。输入：入口脚本、依赖、文档和许可。输出：Windows x64 单文件 EXE。

PyInstaller收集app.py及依赖、resources和third_party_licenses。EXE以无控制台模式发布，支持环境变量启用调试控制台。构建排除开发环境误收集的第三方ICU，使用Windows11系统ICU。打包后必须直接运行EXE自检，验证资源、Qt依赖、检索、未知插件拦截、本地追问和话题切换；开发机仍安装Python，尚缺干净Windows验收。

[packaging/assistant.spec:19–21](../packaging/assistant.spec#L19-L21)

```python
exe = EXE(pyz, analysis.scripts, analysis.binaries, analysis.datas, [],
    name=f'NotepadManualAssistant_v{version}', debug=False, bootloader_ignore_signals=False,
    strip=False, upx=False, console=bool(os.environ.get('NPP_BUILD_CONSOLE')), disable_windowed_traceback=False)
```

资源随 EXE 打包，排除未用的 Qt 组件。发布自检在独立中文路径运行，不等于干净系统验收。

## A13 自动化测试与效果回归

职责：分开验证程序行为和检索效果。输入：固定题目、模拟响应和真实本地检索。输出：断言结果、排名与人工待评分记录。

92项unittest覆盖核心逻辑、插件证据、优化规则和Qt界面状态。示例测试模拟ReadTimeout并断言只请求一次。原20题用于旧回归，新增24道不同措辞检索题计算Hit@1/3/5与MRR，另有8个上下文和8个边界场景。题集参与开发，不是独立盲测；24/24不能解释为模型准确率。live_evaluate需要用户显式确认费用和填写Key，人工评分初始为空。

[tests/test_core.py:88–94](../tests/test_core.py#L88-L94)

```python
def test_timeout_does_not_retry(self):
    calls=[]
    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout('timeout')
    with self.assertRaises(AppError):self.client(handler).chat([])
    self.assertEqual(len(calls),1)
```

模拟 API 只验证程序行为。新增开发题比较命中排名，真实回答仍需按来源与正确性人工评分。

## A14 接口契约与策略注入

职责：隔离业务与具体Qt、HTTP实现。输入：检索/生成实现和预算。输出：可替换端口及校验后的策略。

SearchPort定义chunks与search，ModelPort定义chat；Assistant接收这些契约，不需要创建HTTP客户端或窗口。QueryPolicy验证正整数预算与有限阈值。Answer冻结字段绑定，内部sources列表不是深度不可变。组合根仍在Window入口，没有额外依赖注入框架。

[npp_assistant/contracts.py:21–22](../npp_assistant/contracts.py#L21-L22)

```python
class ModelPort(Protocol):
    def chat(self, messages: list[dict[str,str]]) -> str: ...
```

[npp_assistant/contracts.py:25–29](../npp_assistant/contracts.py#L25-L29)

```python
class QueryPolicy:
    max_question_chars: int = 3000
    evidence_chars: int = 18000
    top_k: int = 5
    minimum_score: float = 2.5
```

Protocol 表达依赖边界，冻结策略集中管理预算。当前注解用于设计约束，没有宣称完成静态类型验证。

## A15 原子写入与进程内并发

职责：共用安全写入策略。输入：目标路径与JSON对象。输出：完整新文件或原文件保留。

atomic_json用RLock串行化进程内写入，NamedTemporaryFile位于同一目录，避免共享临时名冲突。allow_nan=False拒绝非标准JSON；finally清理残留临时文件。测试注入PermissionError、NaN序列化和并发写。os.replace不是跨进程锁，也不承诺任意文件系统或掉电下绝对安全。

[npp_assistant/storage.py:19–25](../npp_assistant/storage.py#L19-L25)

```python
with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=target.parent,
                                 prefix=target.name+'.',suffix='.tmp',delete=False) as stream:
    temporary=Path(stream.name)
    json.dump(data,stream,ensure_ascii=False,indent=2,allow_nan=False)
    stream.flush()
    os.fsync(stream.fileno())
os.replace(temporary,target)
```

唯一临时文件、flush/fsync 后替换；进程内串行写入。替换失败保留旧文件，不声称跨进程事务。

## A16 诊断事件与日志降级

职责：用有限字段定位故障。输入：内部事件及受控状态。输出：带请求编号的JSON事件。

operation通过ContextVar实现线程隔离及嵌套编号复用，日志记录elapsed_ms、sources、generation_calls等受控数据。业务错误有code，界面带诊断编号。事件字段受白名单约束，调用点仍负责不把敏感值放入允许字段。日志系统没有引入远端遥测服务。

[npp_assistant/diagnostics.py:19–26](../npp_assistant/diagnostics.py#L19-L26)

```python
def log_event(event,**fields):
    if not re.fullmatch(r'[a-z_.]+',event) or fields.keys()-EVENT_FIELDS:
        raise ValueError('诊断只允许白名单字段')
    record=json.dumps({'event':event,'request_id':REQUEST_ID.get(),**fields},ensure_ascii=True,allow_nan=False)
    try:
        logger().info(record)
    except OSError:
        pass  # An unavailable log directory must not turn a good answer into failure.
```

日志只接收白名单字段；记录故障分类，不记录问题或认证头。日志路径不可写时降级，不破坏正常问答。

## A17 发布清单与完整性校验

职责：验证交付物与当前清单一致。输入：manifest和发布目录。输出：通过或明确停止发布。

build_release读取锁定依赖，执行pip check、unittest与质量门槛后打包。EXE在独立目录、无Python PATH环境中运行离线自检，再生成manifest。清单含依赖、源码与文档指纹、版本、EXE SHA-256及运行证据；CI中另含提交SHA。verify_manifest拒绝越界路径、损坏文件和错误运行证据。开发机仍安装Python，不能代替干净系统验收。

[scripts/build_release.py:32–37](../scripts/build_release.py#L32-L37)

```python
for name,digest in files.items():
    if not isinstance(name,str) or not isinstance(digest,str):
        raise ValueError('Invalid release inventory entry')
    target=(base/name).resolve()
    if not target.is_relative_to(base) or not target.is_file() or sha256(target)!=digest:
        raise ValueError('Release hash mismatch or unsafe inventory path: '+name)
```

发布前检查依赖、测试与实际 EXE。哈希能发现清单与文件不一致，不能替代数字签名。

