"""The browser, driven with keys; the records and the DatRoot are real."""
import pytest
from datoso_plugin_browser import PLUGIN, browser
from datoso_plugin_browser.fields import FIELDS
from datoso_plugin_browser.screens import Form, Pick
from textual.widgets import DataTable, Static

SAVE = 'ctrl+s'


def settings(app, name='Alpha'):
    """Return the settings of a record on disk."""
    return type(app.store)(app.store.root).load().get('x', name).settings


def rows(shown):
    """Return the names in the list."""
    table = shown.query_one(DataTable)
    return [str(table.get_row_at(row)[1]) for row in range(table.row_count)]


# ---------------------------------------------------------------------- the list


@pytest.mark.parametrize(('text', 'names'), [
    ('', ['Alpha', 'Beta', 'Gamma', 'Top [1]']), ('ta', ['Beta']), ('X:G', ['Gamma']), ('name=Beta', ['Beta']),
    ('settings.status=enabled;name~=^[AB]', ['Alpha', 'Beta']), ('nothing=', []), ('zzz', [])])
def test_the_filter(drive, text, names):
    drive(text=text, check=lambda shown: rows(shown) == names or pytest.fail(str(rows(shown))))


def test_typing_filters_and_escape_goes_back_then_quits(drive):
    def check(shown):
        assert (rows(shown), shown.query_one(DataTable).has_focus) == (['Gamma'], True)
    drive('slash', 'type:gam', 'escape', check=check)
    assert drive('slash', 'type:q', 'enter', 'q')._exit


def test_a_dat_can_be_opened_at_once(drive):
    """Names with [ ] are only text."""
    def check(shown):
        assert isinstance(shown.screen, Form)
        assert str(shown.screen.query_one('#title', Static).content) == 'x:Top [1]'
        assert 'Top [1]/Top [1].dat' in str(shown.screen.query_one('#info', Static).render())
    drive(key='x:Top [1]', check=check)


def test_a_part_of_a_name_filters(drive):
    """``datoso dat -d x:Gam`` is not the name of a DAT."""
    drive(key='x:Gam', check=lambda shown: rows(shown) == ['Gamma'] or pytest.fail(str(rows(shown))))


def test_the_plugin_opens_it(app, monkeypatch):
    opened = []
    monkeypatch.setattr(browser.Browser, 'run', lambda self: opened.append((self.datoso, self.text, self.key)))
    PLUGIN.browse(app, 'text', None)
    assert opened == [(app, 'text', None)]


# ---------------------------------------------------------------------- the form


def test_disable_a_dat(app, drive):
    """The list shows it, and the next run does the rest."""
    def check(shown):
        assert str(shown.query_one(DataTable).get_cell('x:Alpha', 'settings.status')) == 'disabled'
        assert 'x:Alpha: saved' in shown.said[0]
    drive('enter', 'right', SAVE, check=check)
    assert settings(app).status == 'disabled'


def test_cancel_saves_nothing(app, drive):
    """Esc asks one time if something changed; the row Cancel does not."""
    def open_form(shown):
        assert isinstance(shown.screen, Form)
        assert 'Esc again' in shown.said[0]
    drive('e', 'space', 'escape', check=open_form)
    for keys in (('escape',), ('space', 'escape', 'escape'), ('space', *['down'] * 6, 'enter'), (SAVE,)):
        shown = drive('e', *keys, check=lambda shown: isinstance(shown.screen, Form) and pytest.fail('still open'))
        assert not any('saved' in text for text in shown.said)
    assert settings(app).status is None


def test_the_row_save(app, drive):
    drive('e', 'left', *['down'] * 5, 'enter')
    assert settings(app).status == 'disabled'


def test_a_path_is_typed_and_the_dat_moves(app, drive):
    """It asks when to move."""
    root = app.paths.dat_root
    drive('e', *['down'] * 3, 'enter', 'type:My DATs', 'enter', SAVE, 'enter')
    assert settings(app).path == 'My DATs'
    assert (root / 'My DATs' / 'Alpha.dat').is_file()
    drive('e', *['down'] * 3, 'delete', SAVE, 'down', 'enter')
    assert settings(app).path is None
    assert (root / 'My DATs' / 'Alpha.dat').is_file()
    assert app.pending_moves() == 1


def test_escape_in_the_line_keeps_the_old_value(app, drive):
    drive('e', *['down'] * 4, 'e', 'type:x.dat', 'escape', SAVE)
    assert settings(app).file is None


def test_back_from_a_question_opens_the_form_with_the_changes(app, drive):
    def check(shown):
        assert isinstance(shown.screen, Form)
        assert shown.screen.changes == {'settings.path': 'New'}
    drive('e', *['down'] * 3, 'enter', 'type:New', SAVE, 'escape', check=check)
    assert settings(app).path is None


def test_save_and_go_to_the_next(app, drive):
    """With no changes it only goes; the end of the list says so."""
    def check(shown):
        assert isinstance(shown.screen, Form)
        assert shown.screen.record.name == 'Beta'
    drive('e', 'right', 'ctrl+down', 'ctrl+down', 'right', 'ctrl+up', check=check)
    assert (settings(app).status, settings(app, 'Beta').status, settings(app, 'Gamma').status) == (
        'disabled', None, 'disabled')
    assert 'no more DATs' in drive('e', 'ctrl+up').said[0]


def test_the_keys_of_the_list_are_off_in_the_form(drive):
    drive('e', 'q', 'slash', check=lambda shown: isinstance(shown.screen, Form) or pytest.fail('closed'))


# ---------------------------------------------------------------------- parents


def test_pick_a_parent_and_build_now(app, drive):
    """Typing filters, space checks; the DAT is built from its original."""
    drive('e', 'down', 'down', 'enter', 'type:beta', 'space', 'enter', SAVE, 'enter')
    assert settings(app).parent == ['x:Beta']
    text = (app.paths.dat_root / 'Alpha' / 'Alpha.dat').read_text()
    assert ('name="a"' in text, 'name="b"' in text) == (False, True)
    drive('e', 'down', 'down', 'delete', SAVE, 'down', 'enter')
    record = type(app.store)(app.store.root).load().get('x', 'Alpha')
    assert (record.settings.parent, record.state.reprocess) == ([], True)


def test_the_picker(drive):
    """The checked ones are first; the DAT itself is not there."""
    def check(shown):
        assert isinstance(shown.screen, Pick)
        table = shown.screen.query_one(DataTable)
        assert [str(table.get_row_at(row)[2]) for row in range(3)] == ['Gamma', 'Beta', 'Top [1]']
        assert list(shown.screen.checked) == ['x:Gamma', 'x:Beta']
    drive('e', 'down', 'down', 'e', 'type:x:Gamma', 'enter', 'enter', 'down', 'space', check=check)

    def cancelled(shown):
        assert shown.screen.changes == {}
    drive('e', 'down', 'down', 'enter', 'space', 'space', 'space', 'escape', check=cancelled)


def test_a_wrong_parent_stays_in_the_form(app, drive):
    """Typed parents are checked by the API."""
    def check(shown):
        assert isinstance(shown.screen, Form)
        assert 'no DAT x:Nobody' in shown.said[0]
    drive('e', 'down', 'down', 'e', 'type:x:Beta; x:Nobody', SAVE, check=check)
    assert settings(app).parent == []


def test_automerge(app, drive):
    drive('e', 'down', 'space', SAVE, 'enter')
    assert settings(app).automerge is True
    assert (app.paths.dat_root / 'Alpha' / 'Alpha.dat.bak').is_file()


# ---------------------------------------------------------------------- problems


def test_an_error_of_the_build_is_shown(app, drive, monkeypatch):
    """Nothing is saved."""
    def broken(*_args, **_options):
        raise ValueError('odd')
    monkeypatch.setattr(app.records, 'set', broken)
    assert 'not saved: ValueError: odd' in drive('e', 'right', SAVE).said[0]


def test_an_edit_that_can_not_be_done(app, drive):
    """The original is gone, so the DAT can not be built."""
    app.store.save(_with_other_source(app))
    said = drive('e', 'down', 'space', SAVE, 'enter').said
    assert 'x:Alpha: not saved: its original file was not found' in said[0]
    assert settings(app).automerge is None


def _with_other_source(app):
    record = app.records.get('x:Alpha')
    record.source.hash = 'sha1:other'
    return record


@pytest.mark.parametrize(('answer', 'path', 'file'), [
    ((), 'Theirs', None), (('down',), 'Mine', 'my.dat'), (('down', 'down'), 'Theirs', 'my.dat')])
def test_another_program_changed_the_dat(app, drive, edited, answer, path, file):
    """Reload, use my values, or use only the ones that do not differ."""
    def other(_shown):
        edited('Alpha', path='Theirs')
    again = (*answer, 'enter', 'down', 'enter') if answer else ('enter',)
    drive('e', *['down'] * 3, 'enter', 'type:Mine', 'enter', 'down', 'enter', 'type:my.dat', 'enter', other, SAVE,
          'down', 'enter', *again)
    assert (settings(app).path, settings(app).file) == (path, file)


def test_the_form_opens_with_my_changes_after_a_conflict(app, drive, edited):
    def check(shown):
        assert isinstance(shown.screen, Form)
        assert (shown.screen.record.settings.automerge, shown.screen.changes) == (True, {'settings.status': 'disabled'})
    drive('e', 'right', lambda _shown: edited('Alpha', automerge=True), SAVE, 'down', 'down', 'enter', check=check)
    assert settings(app).status is None


def test_another_program_deleted_the_dat(app, drive):
    def delete(_shown):
        type(app.store)(app.store.root).load().delete('x', 'Alpha')

    def check(shown):
        assert 'another program deleted it' in shown.said[0]
        assert rows(shown) == ['Beta', 'Gamma', 'Top [1]']
    drive('e', 'right', delete, SAVE, check=check)


def test_quit_while_a_dat_is_built(drive):
    """It warns one time; the DAT can not be opened then."""
    def busy(shown):
        shown.working.append('x:Alpha')
        shown.action_edit()
        shown.action_back()
        assert not shown._exit
        shown.action_back()
        assert shown._exit
        shown.working.clear()

    def check(shown):
        assert not isinstance(shown.screen, Form)
        assert ['wait until' in shown.said[0], 'Again: quit' in shown.said[1]] == [True, True]
    drive(busy, check=check)


def test_the_fields():
    """A status that the form can not set goes to the first choice."""
    status, _, parents, path, _ = FIELDS
    assert status.step('owned_by', 1) == 'enabled'
    assert parents.typed(' x:A ;; x:B') == ['x:A', 'x:B']
    assert (path.typed('  '), path.shown(None).plain, path.shown('A').plain) == (None, '—', 'A')
