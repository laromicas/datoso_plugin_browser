"""``datoso`` alone, driven with keys; the runs, the settings file and the DatRoot are real."""
import asyncio
import logging
import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from datoso.api import Datoso, SeedLoadError, Seeds, events
from datoso.api.report import Reporter
from datoso.seed import Export, SeedDefinition, SeedOption, Source
from datoso.settings import config_files, load_settings
from datoso_plugin_browser import PLUGIN, home
from datoso_plugin_browser.home import Home, State, when
from datoso_plugin_browser.screens import Question
from datoso_plugin_browser.seeds import Checks, SeedForm
from textual.widgets import DataTable, Static

from conftest import dat_text, namer

OPTIONS = (SeedOption('--headless/--visible', kind=bool, config='headless', help='No window'),
           SeedOption('--source', choices=('one', 'two'), config='Source', help='From where'),
           SeedOption('--include', kind=list, choices=('A', 'B', 'C'), config='include', help='Only these'))


def fetch_with(name, wait=None):
    """Return a fetch that brings a DAT; ``wait``: an event to wait for."""
    def fetch(ctx):
        ctx.progress('Opening', 1, 3)
        if wait:
            wait.wait(10)
        (ctx.folder() / f'{name}.dat').write_text(dat_text(name, 'ab'))
        (ctx.folder() / f'{name} 2.dat').write_text(dat_text(f'{name} 2', 'cd'))
    return fetch


@pytest.fixture
def gate():
    """Return what the fetch of ``slow`` waits for."""
    return threading.Event()


@pytest.fixture
def app(tmp_path, monkeypatch, gate):
    """Return an application with four seeds, and an empty home."""
    for name in ('HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME'):
        monkeypatch.setenv(name, str(tmp_path / name.lower()))
    for key, folder in {'DATOSOPATH': 'store', 'DOWNLOADPATH': 'down', 'DATPATH': 'root'}.items():
        monkeypatch.setenv(f'DATOSO_PATHS__{key}', str(tmp_path / folder))
    monkeypatch.chdir(tmp_path)

    def seed(name, fetch, **more):
        definition = SeedDefinition(name, name, f'The seed {name}', '1', fetch=fetch, sources=(Source('', namer),),
                                    **more)
        return lambda: definition

    def crash():
        raise ImportError('gone')

    def down(_ctx):
        raise SeedLoadError('the site is down')
    seeds = {'bad': crash, 'down': seed('down', down),
             'one': seed('one', fetch_with('One'), options=OPTIONS, exports=(Export('Cues', '*.cue'),)),
             'slow': seed('slow', fetch_with('Slow', gate)), 'plain': seed('plain', None)}
    return Datoso(load_settings(), seeds=Seeds(seeds), plugins=())


@pytest.fixture
def drive(app):
    """Return a function that opens the list, presses keys, and returns it with what it said and its output."""
    logging.getLogger().setLevel(logging.DEBUG)

    def drive(*keys, state=None, wait=True, result=False):
        async def run():
            shown = Home(app, Reporter(app), state)
            async with shown.run_test(size=(140, 45)) as pilot:
                async def settle(*, wait=wait):
                    await pilot.pause(0)
                    until = time.monotonic() + 10
                    while wait and shown.running and not isinstance(shown.screen, Question):
                        assert time.monotonic() < until, 'the run does not end'
                        await pilot.pause(0.01)
                    await pilot.pause(0)
                for one in keys:
                    if one == 'idle':
                        await settle(wait=True)
                    elif callable(one):
                        one(shown)
                    elif one.startswith('type:'):
                        await pilot.press(*one[5:])
                    else:
                        await pilot.press(one)
                    await settle()
                if not shown._exit:
                    shown.tick()
                    table = shown.query_one('#seeds', DataTable)
                    shown.cells_now = {name: [str(cell) for cell in table.get_row(name)] for name in shown.seeds}
                    shown.at, shown.top = shown.selected, shown.screen
                shown.said = [note.message for note in shown._notifications]
                shown.text = '\n'.join(line.plain for line in shown.state.lines)
            return shown.return_value if result else shown
        return asyncio.run(run())
    return drive


def go(name):
    """Return a step that puts the cursor on a seed."""
    def step(shown):
        table = shown.query_one('#seeds', DataTable)
        table.move_cursor(row=table.get_row_index(name))
    return step


def row(shown, name):
    """Return the row of a seed as text."""
    return shown.cells_now[name]


# ---------------------------------------------------------------------- the list


def test_the_list(drive):
    shown = drive()
    assert list(shown.seeds) == ['bad', 'down', 'one', 'plain', 'slow']
    assert row(shown, 'one') == [' ', 'one', 'yes', '0', 'never', 'never', '']
    assert 'gone' in row(shown, 'bad')[6]
    assert shown.sub_title == '5 seeds'


def test_a_run_of_one_seed(drive, tmp_path):
    shown = drive(go('one'), 'b')
    assert (tmp_path / 'root/One/One.dat').is_file()
    cells = row(shown, 'one')
    assert (cells[3], cells[4][:5], cells[6]) == ('2', 'today', '2 created')
    for text in ('one: fetching', 'one: processing 2 DATs', 'Created    One', 'one: processed  2 created'):
        assert text in shown.text
    assert (shown.running, 'Seed ' in shown.text) == (None, False)


def test_checked_seeds_run_one_after_another(drive):
    """One that fails does not stop the others, and a table ends the run."""
    shown = drive(go('down'), 'space', go('one'), 'space', go('plain'), 'space', go('bad'), 'f')
    assert shown.sub_title == '5 seeds · 3 checked'
    assert 'the site is down' in shown.text
    assert 'plain has no fetch' in shown.text
    assert 'one: checked    2 to create' in shown.text
    assert [line.split()[:2] for line in shown.text.splitlines()[-5:]] == [
        ['Seed', 'Fetch'], ['down', 'failed'], ['one', 'ok'], ['plain', '-'], ['Total', '2']]
    assert 'To create' in shown.text
    assert '(failed)' in row(shown, 'down')[4]


def test_checked_seeds_at_the_same_time(drive, app, gate, tmp_path):
    """``slow`` waits until ``one`` is processed."""
    app.save_setting('PROCESS', 'SeedWorkers', '3')
    app.on(events.RunFinished, lambda event: gate.set() if event.seed == 'one' else None)
    shown = drive(go('slow'), 'space', go('one'), 'space', go('down'), 'space', 'b')
    assert len(list((tmp_path / 'root').rglob('*.dat'))) == 4
    assert [line.split()[:2] for line in shown.text.splitlines()[-5:]] == [
        ['Seed', 'Fetch'], ['down', 'failed'], ['one', 'ok'], ['slow', 'ok'], ['Total', '4']]


def test_check_all(drive, app):
    app.save_setting('PROCESS', 'SkipSeeds', 'slow')
    shown = drive('a')
    assert shown.state.checked == {'down', 'one', 'plain'}
    assert drive('a', 'a').state.checked == set()


def test_process_and_preview(drive, tmp_path):
    drive(go('one'), 'f')
    assert not (tmp_path / 'root').exists() or not list((tmp_path / 'root').rglob('*.dat'))
    assert '2 to create' in drive(go('one'), 'v').text
    assert '2 created' in drive(go('one'), 'p').text


def test_enter_asks(drive, tmp_path):
    shown = drive(go('one'), 'enter')
    assert list(shown.top.answers) == ['both', 'fetch', 'process', 'preview', 'settings', 'dats', 'skip']
    drive(go('one'), 'enter', 'enter')
    assert (tmp_path / 'root/One/One.dat').is_file()
    assert isinstance(drive(go('one'), 'enter', *['down'] * 4, 'enter').top, SeedForm)
    shown = drive(go('one'), 'space', go('slow'), 'space', 'enter')
    assert (shown.top.text, 'settings' in shown.top.answers) == ('one, slow', False)


# ---------------------------------------------------------------------- while it runs


def test_live_lines_and_keys_during_a_run(drive, gate):
    seen = {}

    def look(shown):
        shown.tick()
        seen['live'] = shown.query_one('#live', Static).display
        seen['keys'] = [shown.check_action('start', ('both',)), shown.check_action('settings', ()),
                        shown.check_action('stop', ()), shown.check_action('check', ())]
        seen['title'] = shown.sub_title
        gate.set()

    def wait_for_the_fetch(shown):
        until = time.monotonic() + 10
        while not shown.reporter.active and time.monotonic() < until:
            time.sleep(0.01)
    drive(go('slow'), 'b', 'pause', wait_for_the_fetch, look, 'idle', wait=False)
    assert seen == {'live': True, 'keys': [None, None, True, True], 'title': '5 seeds · slow (1 of 1)'}


def test_stop_and_quit(drive, gate, tmp_path):
    def finish(_shown):
        gate.set()
    shown = drive(go('one'), 'space', go('slow'), 'space', 'b', 'pause', 'x', finish, 'idle', wait=False)
    assert (shown.running, shown.stopping) == (None, False)
    gate.clear()
    shown = drive(go('slow'), 'b', 'pause', 'q', 'enter', finish, 'idle', wait=False)
    assert shown._exit
    assert not (tmp_path / 'root/Slow').exists()


def test_quit(drive):
    assert drive('q')._exit
    assert drive('ctrl+q')._exit


@pytest.mark.parametrize(('keys', 'renamed'), [(('enter',), True), (('down', 'enter'), False), (('escape',), False)])
def test_a_new_name_is_a_question(drive, app, tmp_path, keys, renamed):
    drive(go('one'), 'b')
    file = tmp_path / 'down/one/dats/One.dat'
    file.write_text(file.read_text().replace('<name>One<', '<name>Uno<'))
    drive(go('one'), 'p', *keys)
    assert (app.records.get('one:One').status == 'replaced_by') is renamed


@pytest.mark.parametrize(('keys', 'answer'), [(('enter',), True), (('down', 'enter'), False)])
def test_the_question_of_a_seed(drive, keys, answer):
    """Its answers are only yes and no; the question comes from the thread of the run."""
    answers, shown_texts = [], []

    def ask(shown):
        question = SimpleNamespace(seed='one', text='Close it?', certain=True)
        threading.Thread(target=lambda: answers.append(shown.ask(question)), daemon=True).start()
        time.sleep(0.2)

    def look(shown):
        table = shown.screen.query_one(DataTable)
        shown_texts.extend(str(cell) for number in range(table.row_count) for cell in table.get_row_at(number))
    drive(ask, look, *keys)
    until = time.monotonic() + 5
    while not answers and time.monotonic() < until:
        time.sleep(0.01)
    assert (answers, shown_texts) == ([answer], ['Yes', 'No'])


def test_the_output_of_a_hook(drive, app):
    app.save_setting('one', 'HookAfterProcess', 'echo from the hook')
    assert '  from the hook' in drive(go('one'), 'b').text


# ---------------------------------------------------------------------- settings


def test_the_settings_of_a_seed(drive):
    drive(go('one'), 's', 'right', 'down', 'enter', 'down', 'enter', 'space', 'down', 'space', 'enter', 'down', 'enter',
          'type:/tmp/x', 'enter', 'ctrl+s')
    text = config_files()[2].read_text()
    assert text == '[ONE]\nheadless = true\nSource = one\ninclude = A,B\nExportCues = /tmp/x\n'
    shown = drive(go('one'), 's', 'delete', 'down', 'left', *['down'] * 3, 'enter')
    assert config_files()[2].read_text() == '[ONE]\ninclude = A,B\nExportCues = /tmp/x\n'
    assert any('removed from' in note for note in shown.said)


def test_leaving_the_settings(drive):
    shown = drive(go('one'), 's', 'right', 'escape')
    assert (isinstance(shown.top, SeedForm), 'Esc again' in shown.said[0]) == (True, True)
    assert not isinstance(drive(go('one'), 's', 'right', 'escape', 'escape').top, SeedForm)
    assert not isinstance(drive(go('one'), 's', *['up'] * 1, *['down'] * 5, 'enter').top, SeedForm)
    assert isinstance(drive(go('one'), 's', *['down'] * 3, 'enter', 'type:a', 'escape').top, SeedForm)
    assert isinstance(drive(go('one'), 's', *['down'] * 2, 'enter').top, Checks)
    assert not config_files()[2].exists()
    assert 'gone' in drive(go('bad'), 's').said[0]


def test_a_setting_that_something_else_decides(drive, monkeypatch):
    monkeypatch.setenv('DATOSO_ONE__SOURCE', 'two')
    shown = drive(go('one'), 's', 'down', 'right', 'ctrl+s')
    assert 'gives it another value: two' in shown.said[0]


def test_skip(drive, app):
    shown = drive(go('one'), 'k')
    assert (row(shown, 'one')[2], app.skipped()) == ('skipped', ['one'])
    drive(go('slow'), 'k')
    assert app.settings.get('PROCESS', 'SkipSeeds') == 'one, slow'
    drive(go('one'), 'k')
    assert app.skipped() == ['slow']
    app.save_setting('PROCESS', 'SeedIgnoreRegEx', 'sl')
    assert 'SeedIgnoreRegEx skips slow' in drive(go('slow'), 'k').said[-1]


# ---------------------------------------------------------------------- the DATs of a seed


def test_the_dats_and_back(drive, app, monkeypatch):
    state = State(checked={'one'})
    assert drive(go('slow'), 'd', state=state, result=True) == 'slow'
    shown = drive(state=state)
    assert (shown.at, shown.state.checked) == ('slow', {'one'})
    opened, answers = [], iter(['slow', None])
    monkeypatch.setattr(home.Home, 'run', lambda _self: next(answers))
    monkeypatch.setattr(home.SeedDats, 'run', lambda self: opened.append(self.text))
    PLUGIN.home(app, Reporter(app))
    assert opened == ['seed=slow']


def test_when():
    now = datetime.now().astimezone()
    assert (when(None), when(now)[:6], when(now - timedelta(days=1))[:9]) == ('never', 'today ', 'yesterday')
    assert when(now - timedelta(days=3)) == '3 days ago'
    assert when(datetime(2020, 1, 2).astimezone()) == '2020-01-02'
