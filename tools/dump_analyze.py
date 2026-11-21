"""Parse a llama-server crash dump: exception + faulting thread registers.

Usage: python tools/dump_analyze.py <dump.dmp>
Prints the exception code/address and the x64 registers at the fault, which
is enough to identify the invalid pointer (e.g. r15 == 0 in process_token).
"""
import sys
from minidump.minidumpfile import MinidumpFile

path = sys.argv[1]
mf = MinidumpFile.parse(path)
print("dump:", path)
if mf.exception is None:
    print("no exception stream")
    sys.exit(1)
for rec in mf.exception.exception_records:
    print("thread_id:", rec.ThreadId)
    er = rec.ExceptionRecord
    print("exception_code: 0x%08X" % er.ExceptionCode)
    print("exception_address: 0x%016X" % er.ExceptionAddress)
    print("flags: 0x%X" % er.ExceptionFlags)
    try:
        print("params:", [hex(x) for x in er.ExceptionInformation])
    except Exception:
        pass
    ctx = rec.ThreadContext
    if ctx is not None:
        regs = ["Rax", "Rbx", "Rcx", "Rdx", "Rsi", "Rdi", "Rbp", "Rsp",
                "R8", "R9", "R10", "R11", "R12", "R13", "R14", "R15", "Rip"]
        for r in regs:
            v = getattr(ctx, r, None)
            if v is not None:
                print("  %-4s = 0x%016X" % (r, v & 0xFFFFFFFFFFFFFFFF))
print("modules:", len(mf.modules.modules) if mf.modules else 0)
for m in (mf.modules.modules if mf.modules else []):
    name = m.name.split("\\")[-1]
    if name.lower().startswith("llama-server") or "cuda" in name.lower():
        print("  module %s base=0x%016X size=0x%X" % (name, m.baseaddress, m.size))
