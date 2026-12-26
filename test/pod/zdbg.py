from harness import *  # noqa
P = sibling('pulldown')
def run(ctx):
    m = P.world(b'1023456j\n', True); P.settle(m)
    steps = [('d', 100, 300, 0)] + [('m', 100, 300 - 12 * i) for i in range(1, 16)] + [('u', 100, 120, 400)]
    for s in steps[:-1]: m.pointer(s[0], s[1], s[2], *s[3:])
    print('before up', m.yoff(), 'vh', m.vh(), 'svh', m.word(m.sv+0xc))
    m.pointer(*steps[-1])
    print('after up', m.yoff(), [c for c in m.calls if 'scroll' in str(c[0])][:5])
SECTIONS = [run]
