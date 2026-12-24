# TRINITY Native syscall ABI v1

Source of truth: `native/kernel/include/uapi/syscall_numbers.h` and `native/kernel/kernel/syscall.c`. Status: **unit-tested on the host, self-test passed in QEMU** (see FEATURES.json).

**Convention** (`int 0x80`, x86-64): `rax` = number; arguments in `rdi, rsi, rdx, r10, r8, r9`; result in `rax`. A negative result is `-errno`. Numbers `>= SYS_NUM_MAX` return `-ENOSYS`.
**Stability**: the version is returned by `SYS_ABI_VERSION`. Within v1, numbers are never reused or renumbered; new calls get new numbers; changed semantics need `TRINITY_ABI_VERSION` to increase. Structures are never shared across the boundary yet; when they are, they must carry a size/version field.

| # | Name | Arguments | Returns | Capability | Errors |
|---|------|-----------|---------|-----------|--------|
| 1 | `SYS_EXIT` | `code` | does not return | none | none |
| 2 | `SYS_WRITE` | `fd` (1 or 2), `buf`, `len` (<= 65536) | bytes written | `CAP_CONSOLE` | `EBADF` bad fd, `EINVAL` len too big, `EFAULT` bad user pointer (partial count if some bytes were written), `EPERM`/`EACCES` missing capability |
| 3 | `SYS_YIELD` | none | 0 | none | none |
| 4 | `SYS_GETPID` | none | pid | none | none |
| 5 | `SYS_CLOCK_MS` | none | milliseconds since boot (10 ms tick resolution) | `CAP_TIME` | capability error |
| 6 | `SYS_SLEEP_MS` | `ms` (<= 60000) | 0 | none | `EINVAL` |
| 7 | `SYS_ABI_VERSION` | none | `TRINITY_ABI_VERSION` (1) | none | none |

## Rules the kernel enforces
- User pointers are only touched through `copy_from_user`/`copy_to_user`, which validate against the caller's address space. Hostile pointers (NULL, kernel addresses, unmapped, overflowing ranges) return `-EFAULT`, never crash the kernel.
- Every privileged call goes through `cap_check()`, which denies and logs. Default user capability set is `CAP_TIME`; `/bin/init` also gets `CAP_CONSOLE` and `CAP_SPAWN`.
- Lengths and durations are bounded (see table) so a process cannot hold the kernel in a long copy or sleep.

## Hostile-input tests
`native/kernel/tests/unit/test_kernel.c` (host, ASan/UBSan) and `native/kernel/userland/init/init.c` (in-VM, runs under `make qemu-test`) exercise bad fds, oversize lengths, bad pointers, unknown numbers and missing capabilities. The in-VM part has **not been run**.

## Not yet defined
Process creation, file/handle calls, IPC, memory mapping, sockets. They must be added with new numbers, a table row here, and hostile-input tests before they are marked implemented.
