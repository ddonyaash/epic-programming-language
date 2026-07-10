import ctypes
import ctypes.util
import sys
from typing import Any
import llvmlite.binding as llvm


def write_i64(x: int):
    sys.stdout.write(str(x))


def write_f64(x: float):
    sys.stdout.write(f'{x:.7g}')


def write_bool(x: bool):
    sys.stdout.write('true' if x else 'false')


def write_char(x: bytes):
    sys.stdout.write(x.decode())


def write_str(x: bytes):
    sys.stdout.write(x.decode())


write_i64 = ctypes.CFUNCTYPE(None, ctypes.c_int64)(write_i64)
write_f64 = ctypes.CFUNCTYPE(None, ctypes.c_double)(write_f64)
write_char = ctypes.CFUNCTYPE(None, ctypes.c_char)(write_char)
write_bool = ctypes.CFUNCTYPE(None, ctypes.c_bool)(write_bool)
write_str = ctypes.CFUNCTYPE(None, ctypes.c_char_p)(write_str)
libc = ctypes.CDLL(ctypes.util.find_library('c'))
calloc = libc['calloc']
free = libc['free']


def inject():
    llvm.add_symbol('$sys_write_i64', ctypes.cast(write_i64, ctypes.c_void_p).value)
    llvm.add_symbol('$sys_write_f64', ctypes.cast(write_f64, ctypes.c_void_p).value)
    llvm.add_symbol('$sys_write_char', ctypes.cast(write_char, ctypes.c_void_p).value)
    llvm.add_symbol('$sys_write_bool', ctypes.cast(write_bool, ctypes.c_void_p).value)
    llvm.add_symbol('$sys_write_str', ctypes.cast(write_str, ctypes.c_void_p).value)
    llvm.add_symbol('$sys_calloc', ctypes.cast(calloc, ctypes.c_void_p).value)
    llvm.add_symbol('$sys_free', ctypes.cast(free, ctypes.c_void_p).value)
