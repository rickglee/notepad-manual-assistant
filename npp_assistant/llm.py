import time
import re
from dataclasses import dataclass, replace
from urllib.parse import urlparse
import httpx
from .diagnostics import AppError, log_event
from .credentials import normalize_key

@dataclass
class ProbeResult:
    text: str
    verified: bool
    status: str = ''

class ModelClient:
    def __init__(self, settings, key, transport=None):
        settings.validate()
        # Clipboard tools may attach a BOM or a zero-width space to either end.
        # Only trim boundary formatting; never rewrite characters inside a key.
        key=normalize_key(key)
        self.settings, self.key, self.transport = settings, key, transport

    def validate_key(self):
        if not self.key:
            raise AppError('请先在 API 设置中填写 Key。')
        for index,char in enumerate(self.key):
            code=ord(char)
            if code>127:
                raise AppError(f'Key 第 {index+1} 个字符不是英文半角字符（U+{code:04X}），可能混入中文或不可见字符。请清空 Key 框，使用平台复制按钮重新复制密钥值，不要包含密钥名称或说明。请求尚未发送。')
            if code<=32 or code==127:
                raise AppError('Key 内部包含空格、换行或控制字符。请清空 Key 框，重新复制完整密钥值。请求尚未发送。')

    def safe_detail(self, value):
        if not isinstance(value,(str,int,float)):
            return ''
        text=str(value)
        if self.key:
            text=text.replace(self.key,'[Key 已隐藏]')
        text=re.sub(r'(?i)Bearer\s+\S+','Bearer [已隐藏]',text)
        text=re.sub(r'\bsk-[A-Za-z0-9_-]+','[Key 已隐藏]',text)
        text=re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}','[邮箱已隐藏]',text)
        text=' '.join(text.split())
        return text[:500]

    def response_error(self, response):
        status=response.status_code
        hints={401:'认证失败，请核对 Key 是否属于当前平台。',
            403:'服务商拒绝访问，请核对模型权限和账户状态。',
            402:'服务商返回付款/额度限制；请先核对下方平台原因，不必立即充值。',
            400:'请求被拒绝，请核对模型和参数。',404:'API 地址或模型不存在。',
            429:'请求受到限流，请稍后重试。'}
        lines=[f'连接失败（HTTP {status}）',
            f'服务：{urlparse(self.settings.base_url).netloc}',f'模型：{self.settings.model}',
            hints.get(status,'服务商返回异常，请根据平台原因排查。')]
        try:
            data=response.json()
        except ValueError:
            data=None
        # Whitelist error fields; never dump headers, HTML pages or complete response bodies.
        if isinstance(data,dict):
            error=data.get('error')
            details=error if isinstance(error,dict) else data
            code=self.safe_detail(details.get('code'))
            message=self.safe_detail(details.get('message') or details.get('msg'))
            if not message and isinstance(error,str):
                message=self.safe_detail(error)
            if code:
                lines.append('平台错误码：'+code)
            if message:
                lines.append('平台原因（已脱敏）：'+message)
            else:
                lines.append('平台未返回可展示的错误原因。')
        else:
            lines.append('平台返回非 JSON 错误内容，未展示原始响应。')
        return self.safe_context('\n'.join(lines))

    def safe_context(self, text):
        # Preserve diagnostic line breaks while redacting every field, including model names.
        return '\n'.join(self.safe_detail(line) for line in text.splitlines())

    def probe(self):
        self.validate_key()
        if urlparse(self.settings.base_url).hostname in ('api.siliconflow.cn','api-st.siliconflow.cn'):
            return self.models_probe()
        settings=replace(self.settings,timeout=min(15,self.settings.timeout))
        client=ModelClient(settings,self.key,self.transport)
        response,data=client.request([dict(role='user',content='Reply OK only.')],max_tokens=256,retries=0)
        choice,message,text=client.parts(response,data)
        details=client.response_summary(response,data,choice,message)
        if message.get('refusal') or choice.get('finish_reason')=='content_filter':
            return ProbeResult('API 已响应，但服务商拒绝生成测试回答。\n'+details,False)
        if text and choice.get('finish_reason') not in ('length','content_filter'):
            return ProbeResult('连接成功，已收到模型回答正文。\n'+details,True)
        reason='本次短测试没有收到最终答案；不能据此认定余额不足或Key失效。'
        if message.get('reasoning_content'):
            reason='模型返回了思考字段，但没有生成最终答案。思考内容不会作为回答展示。'
        if choice.get('finish_reason')=='length':
            reason+=' 本次输出达到长度限制。'
        return ProbeResult('API 已响应，但正文尚未验证。\n'+reason+'\n'+details+
            '\n请尝试在主窗口发送一个简单问题；如果仍失败，复制这段诊断信息。',False)

    def models_probe(self):
        self.validate_key()
        try:
            with httpx.Client(timeout=min(15,self.settings.timeout),transport=self.transport,follow_redirects=False) as client:
                response=client.get(self.settings.base_url.rstrip('/')+'/models',params={'sub_type':'chat'},
                    headers={'Authorization':'Bearer '+self.key})
        except httpx.TimeoutException:
            raise AppError('模型列表查询超时；本次没有发送生成请求。') from None
        except httpx.RequestError:
            raise AppError('模型列表查询连接失败，请检查网络；本次没有发送生成请求。') from None
        except UnicodeEncodeError:
            raise AppError('请求编码失败。Key 已通过半角字符检查，请检查服务地址或系统代理配置。未记录请求内容。') from None
        if response.status_code>=300:
            raise AppError(self.response_error(response)+'\n本次仅查询模型列表，未发送生成请求。')
        try:
            data=response.json()
        except ValueError:
            raise AppError('模型列表接口返回非JSON内容；未发送生成请求。') from None
        models=data.get('data') if isinstance(data,dict) else None
        if not isinstance(models,list):
            raise AppError('模型列表响应异常。\n'+self.response_error(response)+'\n'+self.response_summary(response,data))
        ids={item['id'] for item in models if isinstance(item,dict) and isinstance(item.get('id'),str)}
        summary=self.response_summary(response,data)
        if self.settings.model not in ids:
            return ProbeResult('接口已响应，但返回的对话模型列表中没有当前模型。请从平台复制当前可用的模型名称。\n'+
                summary+'\n未发送生成请求，也没有自动切换模型。',False,'连接已通，模型未找到')
        return ProbeResult('连接成功：接口接受了当前Key，模型列表包含所选模型。\n'+summary+
            '\n本次仅查询模型列表，未发送生成请求。\n注意：列表可见不保证该模型的生成权限、余额或回答质量；请在主窗口发送一个简单问题验证。',False,'连接成功（仅接口认证）')

    def response_summary(self,response,data,choice=None,message=None):
        lines=[f'HTTP 状态：{response.status_code}',f'服务：{urlparse(self.settings.base_url).netloc}',
            f'模型：{self.settings.model}']
        if isinstance(data,dict):
            lines.append('响应顶层字段：'+', '.join(self.safe_detail(k) for k in list(data)[:15]))
            usage=data.get('usage')
            if isinstance(usage,dict):
                for key in ('prompt_tokens','completion_tokens','total_tokens'):
                    if isinstance(usage.get(key),(int,float)):
                        lines.append(f'{key}：{usage[key]}')
        else:
            lines.append('响应类型：'+type(data).__name__)
        if isinstance(choice,dict):
            lines.append('finish_reason：'+(self.safe_detail(choice.get('finish_reason')) or '未提供'))
        if isinstance(message,dict):
            lines.append('content 类型：'+type(message.get('content')).__name__)
            lines.append('是否包含思考字段：'+('是' if bool(message.get('reasoning_content')) else '否'))
        return self.safe_context('\n'.join(lines))

    @staticmethod
    def content_text(content):
        if isinstance(content,str):
            return content.strip()
        if isinstance(content,list):
            return '\n'.join(part['text'] for part in content if isinstance(part,dict)
                and part.get('type') in ('text','output_text') and isinstance(part.get('text'),str)).strip()
        return ''

    def parts(self,response,data):
        if isinstance(data,dict) and 'choices' not in data and ('error' in data or 'message' in data or 'msg' in data):
            raise AppError('平台在成功状态码下返回了业务错误。\n'+self.response_error(response))
        choices=data.get('choices') if isinstance(data,dict) else None
        if not isinstance(choices,list) or not choices or not isinstance(choices[0],dict):
            raise AppError('模型响应缺少有效 choices，属于接口格式问题。\n'+self.response_summary(response,data))
        choice=choices[0]
        message=choice.get('message')
        if not isinstance(message,dict):
            raise AppError('模型响应缺少有效 message。\n'+self.response_summary(response,data,choice))
        return choice,message,self.content_text(message.get('content'))

    def chat(self, messages, *, max_tokens=2200, retries=1):
        response,data=self.request(messages,max_tokens=max_tokens,retries=retries)
        choice,message,text=self.parts(response,data)
        summary=self.response_summary(response,data,choice,message)
        if choice.get('finish_reason')=='length':
            raise AppError('模型输出达到长度限制，未作为完整答案展示。请缩小问题范围。\n'+summary)
        if choice.get('finish_reason')=='content_filter' or message.get('refusal'):
            raise AppError('服务商拒绝生成本次回答，请调整问题。\n'+summary)
        if text:
            return text
        if message.get('reasoning_content'):
            raise AppError('模型只返回思考字段，没有最终答案；思考内容不会作为回答展示。\n'+summary)
        raise AppError('模型未返回可展示的回答正文。\n'+summary)

    def request(self, messages, *, max_tokens, retries):
        self.validate_key()
        url = self.settings.base_url.rstrip('/')+'/chat/completions'
        # No automatic retry on ambiguous timeouts: the provider may have processed it.
        for attempt in range(retries+1):
            try:
                with httpx.Client(timeout=self.settings.timeout, transport=self.transport, follow_redirects=False) as client:
                    response = client.post(url, headers={'Authorization':'Bearer '+self.key}, json={
                        'model':self.settings.model,'messages':messages,'stream':False,'max_tokens':max_tokens})
            except httpx.TimeoutException:
                raise AppError('请求超时；服务端可能已经处理。请稍后手动重试。',code='timeout') from None
            except httpx.RequestError:
                raise AppError('无法连接模型服务，请检查网络和 API 地址。',code='network') from None
            except UnicodeEncodeError:
                raise AppError('请求编码失败。Key 已通过半角字符检查，请检查服务地址或系统代理配置。未记录请求内容。') from None
            status = response.status_code
            log_event('http.completed',status=status,attempt=attempt+1)
            if status in (429,502,503,504) and attempt < retries:
                log_event('http.retry',status=status,attempt=attempt+1)
                time.sleep(1)
                continue
            if status >= 300:
                raise AppError(self.response_error(response),code=f'http_{status}')
            try:
                data=response.json()
            except ValueError:
                raise AppError(f'模型服务返回了非 JSON 内容（HTTP {status}），可能是接口或网关响应。未展示原文。') from None
            return response,data
