"""Protect optional API credentials with the current Windows user's DPAPI."""
import base64
import ctypes
from ctypes import wintypes
import hashlib
import re
import sys


class CredentialError(ValueError):
    """A credential could not be protected or restored."""


def normalize_key(key: str) -> str:
    return re.sub(r'^[\s\u200b\ufeff\u2060]+|[\s\u200b\ufeff\u2060]+$', '', key)


class _Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]


def _dpapi(data: bytes, endpoint: str, *, protect: bool) -> bytes:
    if sys.platform != 'win32':
        raise CredentialError('此设备不支持 Windows 用户加密。')

    # Bind the ciphertext to the exact saved API base URL as well as the user.
    context = hashlib.sha256(
        ('NppManualAssistant/API/v1\0' + endpoint.rstrip('/')).encode('utf-8')
    ).digest()
    input_buffer = ctypes.create_string_buffer(data)
    entropy_buffer = ctypes.create_string_buffer(context)
    source = _Blob(len(data), ctypes.cast(input_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    entropy = _Blob(len(context), ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = _Blob()

    try:
        crypt32 = ctypes.WinDLL('crypt32.dll', use_last_error=True, winmode=0x800)
        free = ctypes.WinDLL('kernel32.dll', winmode=0x800).LocalFree
        free.argtypes = [ctypes.c_void_p]
        free.restype = ctypes.c_void_p
        if protect:
            operation = crypt32.CryptProtectData
            description_type = wintypes.LPCWSTR
        else:
            operation = crypt32.CryptUnprotectData
            description_type = ctypes.POINTER(wintypes.LPWSTR)
        operation.argtypes = [
            ctypes.POINTER(_Blob), description_type, ctypes.POINTER(_Blob),
            ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob),
        ]
        operation.restype = wintypes.BOOL
        # CRYPTPROTECT_UI_FORBIDDEN. Do not request machine-wide scope.
        if not operation(ctypes.byref(source), None, ctypes.byref(entropy),
                         None, None, 0x01, ctypes.byref(result)):
            raise CredentialError('Windows 无法处理此密钥，请检查当前用户的加密环境。')
        return ctypes.string_at(result.data, result.size)
    except OSError:
        raise CredentialError('Windows 用户加密服务不可用。') from None
    finally:
        ctypes.memset(input_buffer, 0, len(input_buffer))
        if result.data:
            if not protect:
                ctypes.memset(result.data, 0, result.size)
            free(result.data)


def protect_key(key: str, endpoint: str) -> str:
    if not key or len(key) > 4096 or not all(33 <= ord(c) <= 126 for c in key):
        raise CredentialError('请填写有效的 API Key 后再选择保存。')
    encrypted = _dpapi(key.encode('ascii'), endpoint, protect=True)
    return base64.b64encode(encrypted).decode('ascii')


def restore_key(encrypted: str, endpoint: str) -> str:
    if not isinstance(encrypted, str) or not encrypted or len(encrypted) > 16384:
        raise CredentialError('保存的密钥记录无效。')
    try:
        blob = base64.b64decode(encrypted, validate=True)
        value = _dpapi(blob, endpoint, protect=False).decode('ascii')
        if not value or len(value) > 4096 or not all(33 <= ord(c) <= 126 for c in value):
            raise CredentialError('保存的密钥内容无效。')
        return value
    except ValueError:
        raise CredentialError('无法读取当前 Windows 用户的已保存密钥。') from None
