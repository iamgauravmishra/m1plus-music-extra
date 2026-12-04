"""Run Saved Views and contributor sidecar validation on the compiled payload."""
from harness import *  # noqa: F401,F403


def test_card(m):
    m.present.add('/tmp/mmc_add')
    return m


def hash_key(s, seed=2166136261):
    for c in s.encode():
        seed = (seed ^ c) * 16777619 & 0xffffffff
    return f'{seed:08x}'


def saved_view_tests(ctx):
    m = test_card(Machine())
    m.fs['/mnt/mmc/.m1plus/saved-views'] = b'M1V1\n90s FLAC\t\t1990\t1\t0\n'
    for name in ('btn_return', 'btn_backtoplayer', 'label_title', 'pod_scrollview'):
        m.widget(name)
    for i in range(8):
        for stem in ('row', 'label', 'value'):
            m.widget(f'pod_{stem}{i}')
    ret = m.call(PSYMS['libraryviews_open'], count=2000000)
    ctx.expect(ret == 0 and ('window_open', 'm1plus_savedviews') in m.calls
               and ('widget_set_text_utf8', m.widgets['pod_label1'], '90s FLAC') in m.calls,
               'a named saved view reopens from its SD record')
    for raw in (b'M1V1\nBad\t\t1999\t1\t0\n', b'M1V1\nBad\t\t1990\t8\t0\n', b'M1V1\nBad\t\t1990\t1\t0',
                b'M1V1\n\xff\t\t1990\t1\t0\n', b'M1V2\nGood\t\t1990\t1\t0\n'):
        x = test_card(Machine())
        x.fs['/mnt/mmc/.m1plus/saved-views'] = raw
        ctx.expect(x.call(PSYMS['libraryviews_open'], count=2000000) == 0xffffffff and 'window_open' not in x.names(),
                   f'invalid saved view fails closed ({raw!r})')


def credit_tests(ctx):
    m = test_card(Machine())
    rel = 'Album/Song.flac'
    folder = '/mnt/mmc/.m1plus/credits/'
    track_file = folder + 'tracks/' + hash_key(rel)
    out = m.alloc(832)
    path = m.cstr('/mnt/mmc/' + rel)
    m.fs[track_file] = f'M1C1\n{rel}\n0\tGulzar\n1\tProducer\n'.encode()
    n = m.call(PSYMS['credits_read'], a0=path, a1=out, count=2000000)
    ctx.expect(n == 2 and m.word(out) == 0 and m.read_cstr(out + 4) == 'Gulzar'
               and m.word(out + 104) == 1, 'a song exposes the matching credits records and their roles')
    m.fs[track_file] = b'M1C1\nOther.flac\n0\tWrong person\n'
    ctx.expect(m.call(PSYMS['credits_read'], a0=path, a1=out, count=2000000) == 0,
               'a sidecar with a mismatching track identity is rejected')
    r0 = m.record(path='/mnt/mmc/' + rel)
    r1 = m.record(path='/mnt/mmc/Album/Another.flac', rid=2)
    m.showlist = [r0, r1, m.record(path='http://example/Song.flac', rid=3)]
    key = hash_key('Gulzar', 2166136261 * 16777619 & 0xffffffff)
    m.fs[folder + 'people/' + key] = f'M1P1\n0\tGulzar\n{rel}\n'.encode()
    scope = m.record(title='Gulzar', rid=0)
    m.setword(scope + O['REC_TYPE'], 2)
    ci = pod.DATA['CLASSINFO'][0]
    m.setword(ci, 0x314159)
    result = m.call(PSYMS['lv_results'], a1=10, a2=scope, count=4000000)
    rows = m.deques.get(result, [])
    ctx.expect(len(rows) == 1 and m.read_cstr(m.word(rows[0] + O['REC_PATH'])) == '/mnt/mmc/' + rel
               and m.word(ci) == 0x314159, 'credit results use local scanned records and preserve the browsing context')
    scope = m.record(rid=0)
    m.setword(scope + O['REC_TYPE'], 1)
    m.setword(scope + O['REC_ALBUM'], m.cstr(''))
    m.setword(scope + O['REC_DISC'], 1)
    m.setword(scope + O['REC_YEAR'], 1990)
    m.setword(r0 + O['REC_YEAR'], 1995)
    m.setword(r1 + O['REC_YEAR'], 2003)
    result = m.call(PSYMS['lv_results'], a1=10, a2=scope, count=4000000)
    rows = m.deques.get(result, [])
    ctx.expect(len(rows) == 1 and m.read_cstr(m.word(rows[0] + O['REC_PATH'])) == '/mnt/mmc/' + rel,
               'a saved decade and FLAC choice intersect with the current library')


SECTIONS = [saved_view_tests, credit_tests]
