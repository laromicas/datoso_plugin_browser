"""The list of DATs. Every change goes through ``datoso.api``: this package has no rules of its own."""
from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from datoso.api import DatosoError, QueryError
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.screen import ModalScreen
from textual.widgets import DataTable, Footer, Header, Input, Static

from datoso_plugin_browser.fields import FIELDS
from datoso_plugin_browser.screens import Form, Question, details, key_at_cursor

if TYPE_CHECKING:
    from datoso.api import Datoso, EditReport, Record

COLUMNS = tuple(one for one in FIELDS if one.in_list)


@dataclass(frozen=True)
class Save:
    """An edit to save."""

    record: Record  # as the form read it
    changes: dict[str, Any]
    follow_up: str | None = None
    move: bool = False


class Browser(App):
    """The DATs of datoso."""

    TITLE = 'datoso'
    CSS = '#details { dock: bottom; height: auto; max-height: 14; padding: 0 1; border-top: solid $accent; }'
    BINDINGS: ClassVar[list] = [
        Binding('e', 'edit', 'Edit', key_display='enter'),
        Binding('slash', 'filter', 'Filter', key_display='/'),
        Binding('escape', 'back', show=False),
        Binding('q', 'back', 'Quit', key_display='q'),
    ]

    def __init__(self, app: Datoso, text: str = '', key: str | None = None) -> None:
        """``text``: the filter; ``key``: the DAT to open."""
        super().__init__()
        known = any(one.key == key for one in app.records.all())
        self.datoso, self.text, self.key = app, text if known else text or key or '', key if known else None
        self.jobs: queue.SimpleQueue[Save] = queue.SimpleQueue()
        self.working: list[str] = []
        self.shown = ''
        self.warned = False

    # ------------------------------------------------------------------ the list

    def compose(self) -> ComposeResult:
        """Show the filter, the list and the details of one DAT."""
        yield Header()
        yield Input(self.text, placeholder='Filter: a part of seed:name, or settings.status=disabled;seed=redump')
        yield DataTable(cursor_type='row', zebra_stripes=True)
        yield Static(id='details')
        yield Footer()

    def on_mount(self) -> None:
        """Fill the list, and start the thread that saves."""
        table = self.query_one(DataTable)
        for name in ('seed', 'name'):
            table.add_column(name, key=name)
        for one in COLUMNS:
            table.add_column(one.label, key=one.name)
        self.fill(self.text)
        table.focus()
        threading.Thread(target=self.work, name='datoso browser', daemon=True).start()
        if self.key:
            table.move_cursor(row=table.get_row_index(self.key))
            self.call_after_refresh(self.action_edit)

    def find(self, text: str) -> list[Record]:
        """Return the DATs of a filter; none if it is not a whole filter yet."""
        records = self.datoso.records
        if '=' in text:
            try:
                return records.find(text)
            except QueryError:
                return []
        return [one for one in records.all() if text.strip().casefold() in one.key.casefold()]

    def fill(self, text: str) -> None:
        """Show the DATs of a filter."""
        self.text, table = text, self.query_one(DataTable)
        table.clear()
        for one in self.find(text):
            table.add_row(one.seed, one.name, *(field.cell(one) for field in COLUMNS), key=one.key)
        self.shown = f'{table.row_count} of {len(self.datoso.records.all())} DATs'
        self.show()

    def show(self) -> None:
        """Show the title and the details of the DAT under the cursor."""
        working = f' · working on {", ".join(self.working)}' if self.working else ''
        self.sub_title = self.shown + working
        record = self.selected()
        self.query_one('#details', Static).update(
            details(record, self.datoso.paths.dat_root) if record else 'No DAT meets the filter')

    def selected(self) -> Record | None:
        """Return the DAT under the cursor."""
        key = key_at_cursor(self.query_one(DataTable))
        return self.datoso.records.get(key) if key else None

    def on_input_changed(self, event: Input.Changed) -> None:
        """Filter while typing."""
        if event.value != self.text:
            self.fill(event.value)

    def on_input_submitted(self) -> None:
        """Go to the list."""
        self.query_one(DataTable).focus()

    def on_data_table_row_highlighted(self) -> None:
        """Show the DAT under the cursor."""
        self.show()

    def on_data_table_row_selected(self) -> None:
        """Edit with Enter."""
        self.action_edit()

    # ------------------------------------------------------------------ keys

    def check_action(self, action: str, parameters: tuple) -> bool | None:  # noqa: ARG002
        """Turn off the keys of the list under a window."""
        return not (action in ('edit', 'filter', 'back') and isinstance(self.screen, ModalScreen))

    def action_filter(self) -> None:
        """Go to the filter."""
        self.query_one(Input).focus()

    def action_back(self) -> None:
        """Go from the filter to the list, or quit."""
        if self.query_one(Input).has_focus:
            self.query_one(DataTable).focus()
        elif self.working and not self.warned:
            self.warned = True
            self.notify('A DAT is being built. It keeps its last whole copy if you quit now, but the change is not '
                        'saved. Again: quit', severity='warning')
        else:
            self.exit()

    def action_edit(self) -> None:
        """Open the form of the DAT under the cursor."""
        if record := self.selected():
            self.open(record, {})

    # ------------------------------------------------------------------ an edit: form, questions, save

    def open(self, record: Record, changes: dict[str, Any]) -> None:
        """Open the form of a DAT; ``changes`` were made before."""
        if record.key in self.working:
            self.notify(f'{record.key} is being built: wait until it is done', severity='warning', markup=False)
            return

        def closed(result: tuple[dict[str, Any], int] | None) -> None:
            changes, walk = result or ({}, 0)
            if changes:
                self.ask_follow_up(record, changes, walk)
            elif walk:
                self.walk(walk)
        self.push_screen(Form(record, self.find, self.needs, self.datoso.paths.dat_root, changes), closed)

    def needs(self, record: Record, changes: dict[str, Any]) -> Any:  # noqa: ANN401
        """Check an edit, and say what it needs."""
        return self.datoso.records.preview([record], changes)

    def ask_follow_up(self, record: Record, changes: dict[str, Any], walk: int) -> None:
        """Ask when to build the DAT again, if that is needed."""
        def answered(answer: str | None) -> None:
            if answer is None:
                self.open(record, changes)
            else:
                self.ask_move(record, changes, walk, answer)
        if self.needs(record, changes).rebuild:
            self.push_screen(Question(
                f'{record.key}\nAutomerge or the parents change, so its DAT must be built again from its original.',
                {'now': 'Build it now', 'next': 'Build it at the next --process'}), answered)
        else:
            self.ask_move(record, changes, walk, None)

    def ask_move(self, record: Record, changes: dict[str, Any], walk: int, follow_up: str | None) -> None:
        """Ask when to move the DAT, if its place changes."""
        def answered(answer: str | None) -> None:
            if answer is None:
                self.open(record, changes)
                return
            self.start(Save(record, changes, follow_up, answer == 'now'))
            if walk:
                self.walk(walk)
        moves = self.needs(record, changes).moves
        if not moves:
            answered('no')
            return
        _, old, new = moves[0]
        self.push_screen(Question(f'{record.key}\nIts place changes:\n  {old}\n  → {new}', {
            'now': 'Move it now', 'next': 'Save without moving: the next --process moves it'}), answered)

    def walk(self, step: int) -> None:
        """Open the DAT before or after this one."""
        table = self.query_one(DataTable)
        row = table.cursor_row + step
        if 0 <= row < table.row_count:
            table.move_cursor(row=row)
            self.action_edit()
        else:
            self.notify('There are no more DATs in this list')

    # ------------------------------------------------------------------ saving, in another thread

    def start(self, job: Save) -> None:
        """Save an edit; they are done one at a time."""
        self.working.append(job.record.key)
        self.show()
        self.jobs.put(job)

    def work(self) -> None:
        """Do the edits (in their own thread: to build a DAT can take a minute)."""
        while True:
            job = self.jobs.get()
            report, error = None, ''
            try:
                report = self.datoso.records.set([job.record], job.changes, follow_up=job.follow_up, move=job.move)
            except (DatosoError, OSError) as exc:
                error = str(exc)
            except Exception as exc:  # noqa: BLE001 - the list must not stop
                error = f'{type(exc).__name__}: {exc}'
            self.call_from_thread(self.done, job, report, error)

    def done(self, job: Save, report: EditReport | None, error: str) -> None:
        """Show how an edit ended."""
        key = job.record.key
        self.working.remove(key)
        self.warned = False
        result = report.results[0] if report and report.results else None
        if result and result.conflict:
            self.conflict(job)
        elif error or (result and not result.saved):
            self.notify(f'{key}: not saved: {error or result.error}', severity='error', timeout=15, markup=False)
        elif result:
            notes = [f'{key}: saved', *([str(result.done)] if result.done else []),
                     *(['the next --process does the rest'] if result.pending else []),
                     *([f'built again at their next run: {", ".join(report.marked)}'] if report.marked else [])]
            self.notify(', '.join(notes), markup=False)
        self.update_row(key)
        self.show()

    def update_row(self, key: str) -> None:
        """Show a DAT as it is now."""
        table = self.query_one(DataTable)
        if key not in table.rows:
            return
        try:
            record = self.datoso.records.get(key)
        except QueryError:  # another program deleted it
            table.remove_row(key)
            return
        for field in COLUMNS:
            table.update_cell(key, field.name, field.cell(record))

    def conflict(self, job: Save) -> None:
        """Ask what to do with an edit of a record that another program changed (decision 2d.2)."""
        key = job.record.key
        try:
            now = self.datoso.records.get(key)
        except QueryError:
            self.notify(f'{key}: not saved: another program deleted it', severity='error', markup=False)
            return
        both = [one for one in FIELDS if one.name in job.changes and one.current(now) != one.current(job.record)
                and one.current(now) != job.changes[one.name]]
        others = {name: value for name, value in job.changes.items() if name not in {one.name for one in both}}
        text = [f'{key}\nAnother program changed this DAT. Nothing was saved.']
        text += [f'{one.label}: now {one.shown(one.current(now)).plain}, yours {one.shown(job.changes[one.name]).plain}'
                 for one in both]
        answers = {'reload': 'Reload, and discard my changes', 'mine': 'Use my changes on the new record'}
        if both and others:
            answers['others'] = f'Use my changes, but not {", ".join(one.label for one in both)}'
        answers['form'] = 'Open the form with my changes'

        def answered(answer: str | None) -> None:
            if answer == 'form':
                self.open(now, job.changes)
            elif answer in ('mine', 'others'):
                self.ask_follow_up(now, job.changes if answer == 'mine' else others, 0)
        self.push_screen(Question('\n'.join(text), answers), answered)
