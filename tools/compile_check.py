#!/usr/bin/env python3
"""Compile every payload source without the stock firmware (`make compile-check`, docs/workflow.md).

What only the stock files give (demo's import slots and image end, the built font's metrics) is a stand-in here, so nothing
is linked and no package can come from this. A warning is an error, as in the build. It proves that the code compiles; the
pins and the behaviour are checked by the full tests."""
import concurrent.futures, os, pathlib, subprocess, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pod, pod_ui


def stand_ins():
    """Answer the stock reads of pod.gen_stock_h: the pinned addresses as they are, the rest with values of the right shape."""
    syms = {name: addr for name, (_, _, addr) in pod.FUNCTIONS.items()} | {sym: addr for addr, sym in pod.DATA.values() if sym}
    pod.dynsym = lambda path: syms
    pod.got_slots = lambda path, names: dict.fromkeys(names, 0x1000)
    pod.check_libcstl = lambda path: pod.BASE
    pod.check_gpio_lib = lambda path: None
    pod_ui.rail_metrics = lambda path: (24, [0] * 27)


def main():
    stand_ins()
    with tempfile.TemporaryDirectory(prefix='compile-check-') as tmp:
        out = pathlib.Path(tmp)
        slots = pod.gen_stock_h(out, 'no-stock/bin/demo')
        pod.gen_scroll_h(out)
        pod.gen_asm(out, slots)
        cmds = {src: pod.compile_cmd(out, src, out / (src + '.o')) for src in pod.SOURCES}
        cmds['pod_asm.S'] = [pod.CLANG, *pod.FLAGS, '-c', str(out / 'pod_asm.S'), '-o', str(out / 'pod_asm.o')]
        with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 4) as pool:
            done = list(pool.map(lambda c: subprocess.run(c, stderr=subprocess.PIPE, text=True), cmds.values()))
    for r in done: sys.stderr.write(r.stderr)
    failed = [src for src, r in zip(cmds, done) if r.returncode]
    print(f'compile-check: {len(cmds)} sources, {len(failed)} failed' + (': ' + ', '.join(failed) if failed else ''))
    return bool(failed)


if __name__ == '__main__':
    sys.exit(main())
