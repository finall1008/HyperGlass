"""Resolver cases shared by the host and Android test runners.

The reference launcher must resolve every feature group. Older launchers are
reported for compatibility tracking only and never fail a run.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

H = Path(__file__).resolve().parent
REFS = Path(os.environ.get('HYPERGLASS_REFERENCE_DIR', H.parent / 'fixtures/reference'))
APK_LIB = '!/lib/arm64-v8a/libapp.so'
REFERENCE = REFS / 'launcher-801030308'
ENGINE = REFS / 'launcher-801027722/libhyper_os_flutter.so'
MAML = REFS / 'launcher-801027722/librust_maml_sdk.so'
FULL = 2039
# Fixture mode -> feature groups it must disable on the reference launcher.
# Preview glass (256) follows icon style (1) and is isolated from SF capture (2);
# large icon glass (512) and stretched icon flight glass (1024) follow preview glass.
P = 256 | 512 | 1024
APP_FAILURES = {
    'core-layout': 2, 'scene-view-layout': 2, 'maml-repaint-layout': 2,
    'sf-return-layout': 2, 'material-scene-layout': 2,
    'detached-capture-identity': 2, 'workspace-scroll-layout': 2,
    'widget-layout': 4 | 16 | 64 | 128, 'ambiguous': 2, 'badge-layout': 32,
    'badge-paint-layout': 32, 'icon-layout': 1 | P,
    'render-themed-guard': 1 | P, 'large-icon-clip-layout': 512, 'stretched-icon-layout': 1024,
    'preview-layout': P, 'preview-join-invalid': P, 'sf-owner-mismatch': 2, 'sf-shared-invalid': 2,
}
# Fixture mode -> reference anchor VAs that must resolve to their own address
# after a rebuild-like change that keeps every feature.
APP_MIGRATIONS = {
    'preview-renamed': [0x155ff60, 0x155ff9c, 0x155ffa4],
    'preview-patch-renamed': [],
    'preview-1675-layout': [],
    'preview-pair-skipped': [],
    'badge-stateful': [],
    'preview-frame-grown': [0x155ff0c],
    'sf-helper-split': [0x155ff60, 0x1b482a8, 0x1b482dc, 0x1c89bc8, 0x1c89c1c, 0x1c89c58, 0x1c89e44, 0x1c8a2c0],
    'widget-relabeled': [0x1588534, 0x158853c, 0x1588638, 0x1588730, 0x15888a8],
    'widget-outlined': [0x11b854c, 0x11b8550],
    'sf-shared': [0x1b482c0, 0x1b482dc, 0x1c89c3c, 0x1c89c58, 0x1c89e44],
    'sf-near-return': [0x1c89bc8, 0x1c8a2c0],
    'render-themed-inlined': [0x1a25604],
    'scope-close-relabeled': [0x1c887e4],
    'large-icon-clip-split': [],
    'sf-eligible-spilled': [0xeb9300, 0xeb93a4, 0xeb93a8, 0xeb93b8],
}
ENGINE_FAILURES = ('engine-layout', 'frame-info-layout', 'frame-info-matrix-offset', 'glass-cache-layout', 'engine-hook-signature', 'engine-try-get-non-scalar', 'engine-consensus-conflict')
# Engine fixture mode -> impeller::Context & BlitPass slots the resolver must decode.
ENGINE_MIGRATIONS = {
    'context-slot-shift': [0xc0, 0xe8, 0x20, 0x30],
    'engine-rebuilt': [0xb8, 0xe0, 0x18, 0x28],
    'engine-glass-evolved': [0xb8, 0xe0, 0x18, 0x28],
}
ENGINE_SLOTS = [0xb8, 0xe0, 0x18, 0x28]
# MAML fixture mode -> live target of the replayed prologue call (ELF VA).
MAML_MIGRATIONS = {'maml-outlined-move': 0x5e6a94, 'maml-rebuilt-prologue': 0x5e7230}
MAML_REPLAY_CALL = 0x33c3f8
COMPATIBILITY = [
    ('9239', REFS / 'launcher-801029239/MiuiHome.apk', APK_LIB),
    ('9226', REFS / 'launcher-801029226/MiuiHome.apk', APK_LIB),
    ('7722', REFS / 'launcher-801027722/libapp.so', ''),
]


def run(*arguments, **options):
    return subprocess.run(list(map(str, arguments)), check=True, **options)


def required_cases(out):
    """Generate fixtures in `out`; return (name, file, image index, ready, suffix)."""
    app = REFERENCE / 'libapp.so'
    run(sys.executable, H / 'adaptive/make_future_fixture.py', app, out / 'future.so')
    for mode in (*APP_FAILURES, *APP_MIGRATIONS):
        run(sys.executable, H / 'adaptive/make_failure_fixture.py', app, mode, out / (mode + '.so'))
    for mode in (*ENGINE_FAILURES, *ENGINE_MIGRATIONS):
        run(sys.executable, H / 'adaptive/make_failure_fixture.py', ENGINE, mode, out / (mode + '.so'))
    for mode in MAML_MIGRATIONS:
        run(sys.executable, H / 'adaptive/make_failure_fixture.py', MAML, mode, out / (mode + '.so'))
    cases = [('reference', app, 0, FULL, ''), ('reference-apk', REFERENCE / 'MiuiHome.apk', 0, FULL, APK_LIB),
             ('engine', ENGINE, 1, 2, ''), ('maml', MAML, 2, 8, ''), ('future', out / 'future.so', 0, FULL, '')]
    cases += [(mode, out / (mode + '.so'), 0, FULL & ~groups, '') for mode, groups in APP_FAILURES.items()]
    cases += [(mode, out / (mode + '.so'), 0, FULL, '') for mode in APP_MIGRATIONS]
    cases += [(mode, out / (mode + '.so'), 1, 0, '') for mode in ENGINE_FAILURES]
    cases += [(mode, out / (mode + '.so'), 1, 2, '') for mode in ENGINE_MIGRATIONS]
    cases += [(mode, out / (mode + '.so'), 2, 8, '') for mode in MAML_MIGRATIONS]
    return cases


def check_plan(name, plan):
    if name in APP_FAILURES:
        assert all(not (group & APP_FAILURES[name]) for _, _, group in plan['patches']), name
        if APP_FAILURES[name] & 2:
            patch_vas = {at - plan['base'] for at, _, _ in plan['patches']}
            assert not (patch_vas & {0x1b482dc, 0x1c89c58, 0xeb93a8}), (name, patch_vas & {0x1b482dc, 0x1c89c58, 0xeb93a8})
            assert all(source != 0x200aa00 for source, _, _, _ in plan['adapters']), name
    if name in APP_MIGRATIONS:
        resolved = dict(map(tuple, plan['anchors']))
        assert all(resolved.get(va) == va for va in APP_MIGRATIONS[name]), name
    if name == 'preview-pair-skipped':
        preview_vas = {at - plan['base'] for at, _, group in plan['patches'] if group == 256}
        assert 0x156055c in preview_vas and 0x156014c not in preview_vas, preview_vas
    if name == 'sf-shared':
        anchors = dict(plan['anchors'])
        assert (anchors[0x1b482a8], anchors[0x1c89c1c]) == (0x1b4829c, 0x1c89c18)
        patches = {at - plan['base']: data for at, data, group in plan['patches'] if group == 2}
        assert 0x1c89bc8 not in patches
        assert patches[0x1b482c0] == 'e20301aa' and patches[0x1c89c3c] == '1f2003d5'
        assert 0x1b482cc in patches and 0x1c89c48 in patches
    if name == 'render-themed-inlined':
        resolved = dict(map(tuple, plan['anchors']))
        assert resolved.get(0x1a25618) == 0x1a2561c, resolved.get(0x1a25618)
    if name == 'large-icon-clip-split':
        resolved = dict(map(tuple, plan['anchors']))
        assert all(0xbf6a6c <= resolved.get(va, 0) < 0xbf6a6c + 96 for va in (0x18681e8, 0x1868200, 0x1868204, 0x1868208, 0x186820c, 0x186821c, 0x1868238)), name
    if name in ('sf-helper-split', 'sf-near-return'):
        slots = frame_slot_relocations(plan)
        if name == 'sf-helper-split':
            assert slots == {
                'source_tag_hero': -0x118,
                'preview_context_width': -0x48,
                'preview_context_key': -0x48,
                'preview_capture_layers': -0x20,
                'preview_capture_window': -0x130,
            }, slots
        else:
            assert slots['source_tag_hero'] == -0x30, slots
            assert any(at == plan['base'] + 0x1c89658 and group == 2 and len(raw) == 24 for at, raw, group in plan['patches']), name
    if name in ENGINE_FAILURES:
        assert plan['patches'] == [], name
    if name == 'engine':
        assert plan['virtual_slots'] == ENGINE_SLOTS, name
        # LayerState pointer, its visibility byte and the paint bounds.
        assert plan['overlay_tracker'] == [0x80, 1, 8, 1], name
    if name in ENGINE_MIGRATIONS:
        assert plan['virtual_slots'] == ENGINE_MIGRATIONS[name], name
        assert plan['overlay_tracker'] == [0x80, 1, 8, 1], name
    if name == 'maml':
        assert maml_replay_target(plan) == 0x5e7230, name
    if name in MAML_MIGRATIONS:
        assert maml_replay_target(plan) == MAML_MIGRATIONS[name], name


def maml_replay_target(plan):
    """Return the ELF VA that the relocated prologue replay calls."""
    for source, address, data, _ in plan['adapters']:
        code = bytes.fromhex(data)
        offset = MAML_REPLAY_CALL - source
        if 0 <= offset <= len(code) - 4:
            word = int.from_bytes(code[offset:offset + 4], 'little')
            assert word >> 26 == 0x25, hex(word)
            delta = word & 0x3ffffff
            delta -= (delta & 0x2000000) << 1
            return address + offset + 4 * delta - plan['base']
    raise AssertionError('missing MAML prologue replay')


def report_compatibility(resolve):
    """`resolve(file, suffix)` runs the resolver and returns its stdout."""
    for name, file, suffix in COMPATIBILITY:
        if not file.exists():
            print(f'compatibility {name}: fixture missing')
            continue
        ready = re.search(r'ready=(\d+)', resolve(file, suffix))
        print(f'compatibility {name}: ready={ready.group(1) if ready else "?"} (reference {FULL})')


def frame_slot_relocations(plan):
    """Decode relocated movn x17 frame slots for kind-11 symbols in capture.elf."""
    from elftools.elf.elffile import ELFFile
    with (H.parent / 'adapters/transitions/capture.elf').open('rb') as stream:
        syms = {s.name: s['st_value'] for s in ELFFile(stream).get_section_by_name('.symtab').iter_symbols()}
    names = ('source_tag_hero', 'preview_context_width', 'preview_context_key', 'preview_capture_layers', 'preview_capture_window')
    out = {}
    for sym in names:
        target = syms[sym]
        for source, _, data, _ in plan['adapters']:
            code = bytes.fromhex(data)
            off = target - source
            if 0 <= off <= len(code) - 4:
                word = int.from_bytes(code[off:off + 4], 'little')
                assert (word & 0xffe0001f) == 0x92800011, (sym, hex(word))
                out[sym] = -(1 + ((word >> 5) & 0xffff))
                break
        else:
            raise AssertionError(f'missing relocated frame-slot symbol {sym}')
    return out


def runtime_plan_arguments(plans):
    cases = [('reference', REFERENCE / 'libapp.so'), ('future', plans / 'future.so')]
    cases += [(mode, plans / (mode + '.so')) for mode in ('sf-helper-split', 'sf-near-return', 'preview-patch-renamed', 'preview-1675-layout', 'preview-pair-skipped', 'badge-stateful')]
    cases += [(mode, plans / (mode + '.so')) for mode, groups in APP_FAILURES.items() if not groups & 2]
    return [argument for name, file in cases for argument in (plans / (name + '.json'), file)]
