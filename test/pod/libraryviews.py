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


def undo_tests(ctx):
    """Delete View (patch/libraryviews.c lv_commit, patch/undotoast.c): no confirm, the view leaves the list at once and the Undo toast shows; the file is written only when the
    toast ends (its time, a second delete, a row tapped, the page closing), without that view and no other; Undo puts it back in its slot with the file untouched; under the kill
    switch the confirm is asked as before."""
    F = '/mnt/mmc/.m1plus/saved-views'
    DISK = b'M1V1\nA\t\t1990\t1\t0\nB\t\t0\t0\t0\nC\trock\t0\t0\t0\n'
    LABEL = lambda m, i: [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8' and c[1] == m.widgets[f'pod_label{i}']]
    confirms = lambda m: [c[1] for c in m.calls if c[0] == 'confirm']

    def page():
        m = test_card(Machine())
        m.fs[F] = DISK
        for name in ('btn_return', 'btn_backtoplayer', 'label_title', 'pod_scrollview'):
            m.widget(name)
        for i in range(8):
            for stem in ('row', 'label', 'value'):
                m.widget(f'pod_{stem}{i}')
        win = m.alloc(0x80); m.u.mem_write(win, bytes(0x80))
        m.setword(win + 8, 320); m.setword(win + 0xc, 450)
        m.windows = {'m1plus_savedviews': win}
        m.call(PSYMS['libraryviews_open'], count=2000000)
        m.top_main = m.window = win
        return m

    def delete(m, row):
        m.click(f'pod_row{row}')            # its edit page
        m.click('pod_row7', count=8000000)  # Delete View
        return list(m.calls)

    def undo(m):
        view = m.widgets['pod_undotoast']
        x, y = m.word(view) + O['UT_W'] - 40, m.word(view + 4) + 20
        for kind, fn in ((0xff, 'ut_on_down'), (0x103, 'ut_on_up')):
            e = m.alloc(0x30); m.u.mem_write(e, bytes(0x30))
            m.setword(e, kind); m.setword(e + 0x18, x); m.setword(e + 0x1c, y)
            m.call(PSYMS[fn], a0=view, a1=e, count=4000000)
        return list(m.calls)

    m = page()
    calls = delete(m, 2)
    m.calls = calls
    texts = [c[2] for c in calls if c[0] == 'widget_set_text_utf8']
    ctx.expect(not confirms(m) and m.fs[F] == DISK and LABEL(m, 1)[-1:] == ['A'] and LABEL(m, 2)[-1:] == ['C']
               and 'Deleted “B”'.encode().decode('latin-1') in texts and m.wtimers,
               f'Delete View: no confirm, the view leaves the list at once, the file untouched, the toast reads Deleted “B” ({texts})')
    m.run_wtimers(2000, PSYMS['ut_tick'])
    calls = undo(m)
    m.calls = calls
    ctx.expect(m.fs[F] == DISK and LABEL(m, 2)[-1:] == ['B'] and LABEL(m, 3)[-1:] == ['C'] and not m.wtimers,
               'Undo: the view is back in its slot, the file untouched, the toast gone')
    m.run_wtimers(O['UT_MS'] + 100, PSYMS['ut_tick'])
    m.call(PSYMS['ut_flush'], count=3000000)
    ctx.expect(m.fs[F] == DISK, 'after Undo the file is never written')

    delete(m, 2)
    m.run_wtimers(O['UT_MS'] + 100, PSYMS['ut_tick'])
    ctx.expect(m.fs[F] == b'M1V1\nA\t\t1990\t1\t0\nC\trock\t0\t0\t0\n', f'the toast ends: the file loses that view only ({m.fs[F]!r})')
    m.call(PSYMS['ut_flush'], count=3000000)
    ctx.expect(m.fs[F] == b'M1V1\nA\t\t1990\t1\t0\nC\trock\t0\t0\t0\n', 'exactly once')

    m = page()
    delete(m, 1)
    m.fs[F] = b'M1V1\nB\t\t0\t0\t0\nA\t\t1990\t1\t0\nC\trock\t0\t0\t0\n'   # (the file's order changed under the toast: the view is found by its record, not its slot)
    delete(m, 2)   # C (B is in row 1 now): the first delete goes first
    ctx.expect(m.fs[F] == b'M1V1\nB\t\t0\t0\t0\nC\trock\t0\t0\t0\n', f'a second delete commits the first, by its record ({m.fs[F]!r})')
    m.call(PSYMS['ut_closing'], a0=m.window, count=3000000)
    ctx.expect(m.fs[F] == b'M1V1\nB\t\t0\t0\t0\n', f'leaving the page commits the second ({m.fs[F]!r})')

    m = page()
    m.present.add('/mnt/mmc/m1plus-off')
    m.confirm_yes = False
    calls = delete(m, 2)
    m.calls = calls
    ctx.expect(confirms(m) == ['Delete this saved view?'] and m.fs[F] == DISK and 'pod_undotoast' not in m.widgets,
               'kill switch: the confirm is asked as before; No keeps the view')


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


SECTIONS = [saved_view_tests, undo_tests, credit_tests]
