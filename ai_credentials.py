"""Encrypt and store the cloud API key for the current Windows user."""

import base64
import ctypes
import sys
from ctypes import wintypes

from i18n import tr


class CredentialStoreError(RuntimeError):
    """The API key could not be securely stored or recovered."""


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


_ENTROPY = b"SalaryPRO cloud API credential v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


def _windows_crypto():
    if sys.platform != "win32":
        raise CredentialStoreError(tr("cred_win_only"))
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob), wintypes.LPCWSTR, ctypes.POINTER(_DataBlob),
        wintypes.LPVOID, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob), ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(_DataBlob), wintypes.LPVOID, wintypes.LPVOID,
        wintypes.DWORD, ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    return crypt32, kernel32


def _blob(data: bytes):
    buffer = ctypes.create_string_buffer(data)
    blob = _DataBlob(
        len(data),
        ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)),
    )
    return blob, buffer


def protect_api_key(api_key: str) -> str:
    if not api_key:
        raise CredentialStoreError(tr("cred_empty"))
    crypt32, kernel32 = _windows_crypto()
    plaintext_blob, plaintext_buffer = _blob(api_key.encode("utf-8"))
    entropy_blob, entropy_buffer = _blob(_ENTROPY)
    encrypted_blob = _DataBlob()
    try:
        success = crypt32.CryptProtectData(
            ctypes.byref(plaintext_blob),
            "SalaryPRO API key",
            ctypes.byref(entropy_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(encrypted_blob),
        )
        if not success:
            raise ctypes.WinError(ctypes.get_last_error())
        encrypted = ctypes.string_at(encrypted_blob.pbData, encrypted_blob.cbData)
        return base64.b64encode(encrypted).decode("ascii")
    except OSError as error:
        raise CredentialStoreError(tr("cred_protect_err", error=error)) from error
    finally:
        if encrypted_blob.pbData:
            kernel32.LocalFree(encrypted_blob.pbData)
        del plaintext_buffer, entropy_buffer


def unprotect_api_key(encrypted_key: str) -> str:
    if not encrypted_key:
        return ""
    try:
        protected = base64.b64decode(encrypted_key, validate=True)
    except (ValueError, TypeError) as error:
        raise CredentialStoreError(tr("cred_corrupt")) from error

    crypt32, kernel32 = _windows_crypto()
    protected_blob, protected_buffer = _blob(protected)
    entropy_blob, entropy_buffer = _blob(_ENTROPY)
    plaintext_blob = _DataBlob()
    description = wintypes.LPWSTR()
    try:
        success = crypt32.CryptUnprotectData(
            ctypes.byref(protected_blob),
            ctypes.byref(description),
            ctypes.byref(entropy_blob),
            None,
            None,
            _CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(plaintext_blob),
        )
        if not success:
            raise ctypes.WinError(ctypes.get_last_error())
        plaintext = ctypes.string_at(plaintext_blob.pbData, plaintext_blob.cbData)
        try:
            return plaintext.decode("utf-8")
        except UnicodeDecodeError as error:
            raise CredentialStoreError(tr("cred_decode_err")) from error
    except OSError as error:
        raise CredentialStoreError(tr("cred_unprotect_err", error=error)) from error
    finally:
        if plaintext_blob.pbData:
            kernel32.LocalFree(plaintext_blob.pbData)
        if description:
            kernel32.LocalFree(description)
        del protected_buffer, entropy_buffer
