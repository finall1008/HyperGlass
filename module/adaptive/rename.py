"""ARM64 register roles and data-flow renaming equivalence.

Register allocation changes between builds of the same code. Two instruction
windows are equivalent when their non-register bits match under the anchor
masks and a consistent, flow-sensitive register renaming maps one onto the
other: reads must see the value the other side wrote, writes start new values,
and ABI registers never move. module/native/resolver.cpp mirrors this file.
"""

GP, FP = 0, 1
# Dart AOT reserves these registers (SP, TMP/TMP2 are allocated too, but the
# platform register, dispatch table, null, thread, pool, heap base, FP and LR
# are fixed ABI); register 31 is SP or ZR depending on the field.
DART_FIXED = frozenset((15, 18, 21, 22, 26, 27, 28, 29, 30, 31))
NATIVE_FIXED = frozenset((18, 30, 31))
NATIVE_FP_FIXED = frozenset((18, 29, 30, 31))
# Indel budget and the runner-up margin for the renamed-window fallback.
BUDGET, MARGIN = 8, 3


def has_frame_pointer(prologue_words):
    """True when a native function establishes x29 as its frame pointer."""
    for w in prologue_words[:16]:
        if w == 0x910003fd or (w & 0xff8003ff) == 0x910003fd:
            return True
    return False


def roles(w):
    """Return (reads, writes) as lists of (bank, shift) or None if unknown."""
    R = lambda *s: [(GP, x) for x in s]
    V = lambda *s: [(FP, x) for x in s]
    # Branches.
    if w & 0x7c000000 == 0x14000000:  # b / bl
        return [], []
    if w & 0xff000010 == 0x54000000:  # b.cond
        return [], []
    if w & 0x7e000000 == 0x34000000 or w & 0x7e000000 == 0x36000000:  # cbz/cbnz/tbz/tbnz
        return R(0), []
    if w & 0xfe1ffc1f == 0xd61f0000 or w & 0xfffffc1f == 0xd63f0000:  # br/blr/ret
        return R(5), []
    if (w & 0xfffff01f) == 0xd503201f or (w & 0xfffff0ff) == 0xd50330bf:  # nop/hint/dmb/dsb
        return [], []
    # Loads and stores.
    if w & 0x0a000000 == 0x08000000:
        if (w & 0x3ffffc00) == 0x08dffc00:  # ldar/ldarb/ldarh
            return R(5), R(0)
        if (w & 0x3ffffc00) == 0x089ffc00:  # stlr/stlrb/stlrh
            return R(5, 0), []
        if (w & 0x3fff7c00) == 0x085f7c00:  # ldxr/ldaxr
            return R(5), R(0)
        if (w & 0x3fe07c00) == 0x08007c00:  # stxr/stlxr
            return R(5, 0), R(16)
        if (w & 0x3fa07c00) == 0x08a07c00:  # cas/casa/casl/casal
            return R(5, 16, 0), R(16)
        simd = bool(w & (1 << 26))
        T = V if simd else R
        if w & 0x3a000000 == 0x28000000:  # load/store pair
            load = bool(w & (1 << 22))
            back = (w >> 23) & 3 in (1, 3)
            reads = R(5)
            writes = R(5) if back else []
            return (reads, writes + T(0, 10)) if load else (reads + T(0, 10), writes)
        if w & 0x3b000000 == 0x18000000:  # literal
            return [], T(0)
        if not simd and (w & 0x3b200c00) == 0x38200000:  # LSE atomics (ldadd/swp/...)
            return R(5, 16), R(0)
        if w & 0x3b000000 == 0x39000000 or w & 0x3b200000 == 0x38000000 or w & 0x3b200c00 == 0x38200800:
            opc = (w >> 22) & 3
            load = opc != 0 if not simd else opc in (1, 3)
            back = w & 0x3b200000 == 0x38000000 and (w >> 10) & 3 in (1, 3)
            reads = R(5) + (R(16) if w & 0x3b200c00 == 0x38200800 else [])
            writes = R(5) if back else []
            return (reads, writes + T(0)) if load else (reads + T(0), writes)
        return None
    # Data processing, immediate.
    if w & 0x1f000000 == 0x10000000:  # adr/adrp
        return [], R(0)
    if w & 0x1f000000 == 0x11000000 or w & 0x1f800000 == 0x12000000:  # add/sub/logical imm
        return R(5), R(0)
    if w & 0x1f800000 == 0x12800000:  # movn/movz/movk
        return (R(0) if (w >> 29) & 3 == 3 else []), R(0)
    if w & 0x1f800000 == 0x13000000:  # bitfield
        return (R(5, 0) if (w >> 29) & 3 == 1 else R(5)), R(0)
    if w & 0x1f800000 == 0x13800000:  # extract
        return R(5, 16), R(0)
    # Data processing, register.
    if w & 0x1f000000 in (0x0a000000, 0x0b000000):  # logical/add/sub shifted or extended
        return R(5, 16), R(0)
    if w & 0x1fe00000 == 0x1a400000:  # conditional compare
        return (R(5) if w & (1 << 11) else R(5, 16)), []
    if w & 0x1fe00000 in (0x1a000000, 0x1a800000, 0x1ac00000):  # adc, csel, 2-source
        return R(5, 16), R(0)
    if w & 0x5fe00000 == 0x5ac00000:  # 1-source
        return R(5), R(0)
    if w & 0x1f000000 == 0x1b000000:  # 3-source
        return R(5, 16, 10), R(0)
    # Scalar floating point and SIMD/GP moves.
    if w & 0x5f200c00 in (0x1e200800, 0x1e200c00) or w & 0x5f20fc00 == 0x1e202000:  # fp 2-source, fcsel, fcmp
        return (V(5, 16), V(0)) if w & 0x5f200c00 in (0x1e200800, 0x1e200c00) else (V(5, 16), [])
    if w & 0x5f207c00 == 0x1e204000:  # fp 1-source (fmov/fabs/fneg/fsqrt/fcvt/frint)
        return V(5), V(0)
    if w & 0x5f20fc00 == 0x1e200000:  # fp <-> integer conversions and fmov
        rm = (w >> 16) & 7  # opcode
        to_fp = rm in (2, 3, 7)  # scvtf/ucvtf/fmov(gp->fp)
        return (R(5), V(0)) if to_fp else (V(5), R(0))
    if (w & 0xbfe0fc00) in (0x0e003c00, 0x0e002c00):  # umov / smov (simd element -> gp)
        return V(5), R(0)
    if (w & 0xffe0fc00) == 0x4e001c00:  # ins (gp -> simd element)
        return R(5) + V(0), V(0)
    if (w & 0xbfe0fc00) == 0x0e000c00:  # dup (gp -> simd vector)
        return R(5), V(0)
    if (w & 0xbfe0fc00) == 0x0e000400:  # dup (simd element -> vector)
        return V(5), V(0)
    if (w & 0xffe08400) == 0x6e000400:  # ins (simd element -> simd element)
        return V(5, 0), V(0)
    if (w & 0x9f000400) == 0x0f000400:  # movi / mvni / fmov (vector imm)
        return [], V(0)
    if w & 0xbf200400 == 0x0e200400:  # simd 3-same (incl. mov v.16b)
        return V(5, 16), V(0)
    if w & 0x5f201c00 == 0x1e201000:  # fmov immediate
        return [], V(0)
    return None


def register_mask(w):
    """Bits of w that hold renamable register fields."""
    r = roles(w)
    if r is None:
        return 0
    m = 0
    for _, shift in r[0] + r[1]:
        m |= 31 << shift
    return m


def step(a, b, mask, fixed, forward, backward):
    """Match one instruction pair; update the renaming in place."""
    ra, rb = roles(a), roles(b)
    if ra is None or rb is None:
        return a & mask == b & mask
    if ra != rb:
        return False
    regs = register_mask(a)
    if (a & mask & ~regs) != (b & mask & ~regs):
        return False
    def same(bank, shift, write):
        x, y = (a >> shift) & 31, (b >> shift) & 31
        if bank == GP and (x in fixed or y in fixed):
            return x == y
        key, val = (bank, x), (bank, y)
        if write:
            old = forward.pop(key, None)
            if old is not None:
                backward.pop(old, None)
            prev = backward.pop(val, None)
            if prev is not None:
                forward.pop(prev, None)
            forward[key] = val
            backward[val] = key
            return True
        if key in forward:
            return forward[key] == val
        if val in backward:
            return False
        forward[key] = val
        backward[val] = key
        return True
    if not all(same(bank, s, False) for bank, s in ra[0]):
        return False
    return all(same(bank, s, True) for bank, s in ra[1])


def align_cost(ref, masks, core, data, at, fixed, budget, identity=False):
    """Dynamic-programming indel cost of aligning ref (ref[core] fixed to
    data[at]) under renaming. Each cell keeps the cheapest path's renaming.
    Unmatched target words outside the matched span are free. With
    identity, every value tracked when the core instruction matches must sit in
    the same register as in ref: adapters replay or resume with fixed registers."""
    n, m = len(ref), len(data)
    INF = budget + 1
    cost = [[INF] * (m + 1) for _ in range(n + 1)]
    state = [[None] * (m + 1) for _ in range(n + 1)]
    started = [[False] * (m + 1) for _ in range(n + 1)]
    for j in range(at + 1):
        cost[0][j], state[0][j] = 0, ({}, {})
    for i in range(n + 1):
        for j in range(m + 1):
            c = cost[i][j]
            if c > budget:
                continue
            fw, bw = state[i][j]
            # Core alignment fixes the region each index may occupy.
            if i < n:
                if (i == core) == (j == at) and ((i < core) == (j < at)) and j < m:
                    f, b = dict(fw), dict(bw)
                    ok = step(ref[i], data[j], masks[i], fixed, f, b)
                    if ok and identity and i == core:
                        ok = all(k == v for k, v in f.items())
                    if ok and c < cost[i + 1][j + 1]:
                        cost[i + 1][j + 1], state[i + 1][j + 1], started[i + 1][j + 1] = c, (f, b), True
                if i != core and c + 1 < cost[i + 1][j] and ((i < core) == (j <= at)):
                    cost[i + 1][j], state[i + 1][j], started[i + 1][j] = c + 1, (fw, bw), started[i][j]
            if j < m and not (j == at and i <= core):
                extra = 1 if started[i][j] and i < n else 0
                if c + extra < cost[i][j + 1]:
                    cost[i][j + 1], state[i][j + 1], started[i][j + 1] = c + extra, (fw, bw), started[i][j]
    best = min(cost[n])
    return best if best <= budget else None
