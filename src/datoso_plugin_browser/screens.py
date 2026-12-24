"""The windows over the list: the form of a DAT, the list to pick DATs from, and a question."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from datoso.api import QueryError
from datoso.api.query import value_of
from rich.markup import escape
from rich.text import Text
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Footer, Input, Static

from datoso_plugin_browser.fields import FIELDS, Field

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

    from datoso.api import Record
    from textual.app import ComposeResult

DETAILS = ('source.full_name', 'source.stamp.date', 'source.stamp.version', 'calculated.company', 'calculated.system',
           'calculated.system_type', 'calculated.path', 'placement.full_path', 'settings.owner', 'settings.replaced_by',
           'state.missing_since')
WINDOW = """
    align: center middle;
    & > Vertical { width: 90%; max-width: 110; height: auto; max-height: 85%; border: thick $accent; padding: 0 1;
                   background: $surface; }
"""


def details(record: Record, root: Any = None) -> str:  # noqa: ANN401
    """Return what datoso knows of a DAT, as markup."""
    values = ((name, value_of(record, name, root)) for name in DETAILS)
    return '\n'.join(f'[b]{name}[/b]: {escape(str(value))}' for name, value in values if value is not None)


def key_at_cursor(table: DataTable) -> str | None:
    """Return the key of the row under the cursor."""
    return table.coordinate_to_cell_key(table.cursor_coordinate).row_key.value if table.row_count else None


class Question(ModalScreen):
    """Some answers to choose from; closes with the key of one, or ``None`` with Esc."""

    CSS = f'Question {{ {WINDOW} }}\nQuestion Static {{ margin-bottom: 1; }}\nQuestion DataTable {{ height: auto; }}'
    BINDINGS: ClassVar[list] = [Binding('escape', 'dismiss(None)', 'Back')]

    def __init__(self, text: str, answers: Mapping[str, str]) -> None:
        """``answers``: the text of each key; the first one is the default."""
        super().__init__()
        self.text, self.answers = text, answers

    def compose(self) -> ComposeResult:
        """Show the text and the answers."""
        with Vertical():
            yield Static(self.text, markup=False)
            yield DataTable(cursor_type='row', show_header=False)
        yield Footer()

    def on_mount(self) -> None:
        """Fill the answers."""
        table = self.query_one(DataTable)
        table.add_column('answer')
        for key, text in self.answers.items():
            table.add_row(Text(text), key=key)
        table.focus()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Enter chooses."""
        event.stop()
        self.dismiss(event.row_key.value)


class PickFilter(Input):
    """A filter that leaves space to the list."""

    def check_consume_key(self, key: str, character: str | None) -> bool:
        """Do not type a space."""
        return key != 'space' and super().check_consume_key(key, character)


class Pick(ModalScreen):
    """The DATs to pick from: typing filters, space checks one. Closes with the checked ones, ``None`` with Esc."""

    CSS = f'Pick {{ {WINDOW} }}\nPick > Vertical {{ height: 85%; }}\nPick DataTable {{ height: 1fr; }}'
    BINDINGS: ClassVar[list] = [
        Binding('escape', 'dismiss(None)', 'Cancel'),
        Binding('space', 'check', 'Check', priority=True),
        Binding('enter', 'done', 'Done', priority=True),
        *(Binding(key, f"move('{action}')", show=False, priority=True) for key, action in (
            ('up', 'cursor_up'), ('down', 'cursor_down'), ('pageup', 'page_up'), ('pagedown', 'page_down'))),
    ]

    def __init__(self, find: Callable[[str], list[Record]], without: str, checked: Iterable[str]) -> None:
        """``find`` returns the DATs of a filter; ``without`` is the ``seed:name`` that can not be picked."""
        super().__init__()
        self.find, self.without, self.checked = find, without, dict.fromkeys(checked)

    def compose(self) -> ComposeResult:
        """Show the filter and the list."""
        with Vertical():
            yield PickFilter(placeholder='Type to filter')
            yield DataTable(cursor_type='row', zebra_stripes=True)
        yield Footer()

    def on_mount(self) -> None:
        """Fill the list."""
        table = self.query_one(DataTable)
        for name in ('mark', 'seed', 'name'):
            table.add_column('' if name == 'mark' else name, key=name)
        self.fill('')
        self.query_one(Input).focus()

    def fill(self, text: str) -> None:
        """Show the DATs of a filter; the checked ones are first."""
        table = self.query_one(DataTable)
        table.clear()
        found = [one for one in self.find(text) if one.key != self.without]
        for one in sorted(found, key=lambda one: one.key not in self.checked):
            table.add_row(self.mark(one.key), Text(one.seed), Text(one.name), key=one.key)

    def mark(self, key: str) -> Text:
        """Return the mark of a DAT."""
        return Text('✓' if key in self.checked else ' ', style='bold green')

    def on_input_changed(self, event: Input.Changed) -> None:
        """Filter."""
        event.stop()
        self.fill(event.value)

    def action_check(self) -> None:
        """Check or uncheck a DAT."""
        table = self.query_one(DataTable)
        if key := key_at_cursor(table):
            if key in self.checked:
                del self.checked[key]
            else:
                self.checked[key] = None
            table.update_cell(key, 'mark', self.mark(key))

    def action_move(self, action: str) -> None:
        """Move in the list while the filter has the keys."""
        getattr(self.query_one(DataTable), f'action_{action}')()

    def action_done(self) -> None:
        """Take the checked DATs."""
        self.dismiss(list(self.checked))

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Check with a click."""
        event.stop()
        self.action_check()


class FieldTable(DataTable):
    """The settings of the form, one in each row; its keys are for the one under the cursor."""

    BINDINGS: ClassVar[list] = [
        Binding('left', 'screen.step(-1)', show=False),
        Binding('right,space', 'screen.step(1)', 'Change', key_display='←→'),
        Binding('e', 'screen.type', 'Type'),
        Binding('delete,backspace', 'screen.clear', 'Clear'),
    ]


class Form(ModalScreen):
    """The settings of a DAT. Closes with ``(changes, walk)``: ``walk`` -1 or 1 opens the DAT before or after it."""

    CSS = f"""
    Form {{ {WINDOW} }}
    #title {{ text-style: bold; }}
    #info {{ color: $text-muted; margin-bottom: 1; }}
    Form DataTable {{ height: auto; max-height: 14; }}
    #editor {{ display: none; }}
    #editor.editing {{ display: block; }}
    """
    BINDINGS: ClassVar[list] = [
        Binding('ctrl+s', 'save(0)', 'Save'),
        Binding('ctrl+down,pagedown', 'save(1)', 'Save, next', priority=True),
        Binding('ctrl+up,pageup', 'save(-1)', 'Save, previous', priority=True),
        Binding('escape', 'cancel', 'Cancel'),
    ]

    def __init__(self, record: Record, find: Callable[[str], list[Record]],
                 check: Callable[[Record, dict[str, Any]], Any], root: Any, changes: dict[str, Any]) -> None:  # noqa: ANN401
        """``check`` raises ``QueryError`` for a wrong value; ``changes`` were made before."""
        super().__init__()
        self.record, self.find, self.check, self.root = record, find, check, root
        self.values = {one.name: changes.get(one.name, one.current(record)) for one in FIELDS}
        self.typing: Field | None = None
        self.warned = False

    def compose(self) -> ComposeResult:
        """Show the DAT, its settings and the line to type in."""
        with Vertical():
            yield Static(self.record.key, id='title', markup=False)
            yield Static(details(self.record, self.root), id='info')
            yield FieldTable(cursor_type='row', show_header=False)
            yield Input(id='editor')
        yield Footer()

    def on_mount(self) -> None:
        """Fill the settings."""
        table = self.query_one(FieldTable)
        for column in ('mark', 'label', 'value', 'help'):
            table.add_column(column, key=column)
        for one in FIELDS:
            table.add_row(*self.cells(one), key=one.name)
        for key, text, style in (('save', 'Save', 'bold green'), ('cancel', 'Cancel', 'bold red')):
            table.add_row('', Text(text, style=style), '', '', key=key)
        table.focus()

    def cells(self, field: Field) -> tuple[Text, ...]:
        """Return the row of a setting."""
        value = self.values[field.name]
        changed = value != field.current(self.record)
        return (Text('●' if changed else ' ', style='yellow'), Text(field.label), field.shown(value),
                Text(field.help, style='dim'))

    @property
    def field(self) -> Field | None:
        """The setting under the cursor."""
        key = key_at_cursor(self.query_one(FieldTable))
        return next((one for one in FIELDS if one.name == key), None)

    @property
    def changes(self) -> dict[str, Any]:
        """The settings that are not as in the record."""
        return {one.name: self.values[one.name] for one in FIELDS
                if self.values[one.name] != one.current(self.record)}

    def change(self, field: Field, value: Any) -> None:  # noqa: ANN401
        """Give a setting a new value, not saved yet."""
        self.values[field.name], self.warned = value, False
        table = self.query_one(FieldTable)
        for column, cell in zip(('mark', 'label', 'value', 'help'), self.cells(field), strict=True):
            table.update_cell(field.name, column, cell, update_width=True)

    # ------------------------------------------------------------------ keys

    def action_step(self, direction: int) -> None:
        """Change a choice."""
        if (field := self.field) and field.kind == 'choice':
            self.change(field, field.step(self.values[field.name], direction))

    def action_clear(self) -> None:
        """Clear a setting."""
        if field := self.field:
            self.change(field, field.empty)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Enter: change, pick, type, or one of the last rows."""
        event.stop()
        field = self.field
        if field is None:
            if event.row_key.value == 'save':
                self.action_save(0)
            else:
                self.dismiss(({}, 0))
        elif field.kind == 'choice':
            self.action_step(1)
        elif field.kind == 'dats':
            def picked(keys: list[str] | None) -> None:
                if keys is not None:
                    self.change(field, keys)
            self.app.push_screen(Pick(self.find, self.record.key, self.values[field.name]), picked)
        else:
            self.action_type()

    def action_type(self) -> None:
        """Type the value of a setting."""
        field = self.field
        if field is None or field.kind == 'choice':
            return
        self.typing, editor = field, self.query_one('#editor', Input)
        value = self.values[field.name]
        editor.value = '; '.join(value) if field.kind == 'dats' else value or ''
        editor.placeholder = f'{field.label}: Enter keeps it, Esc does not'
        editor.add_class('editing')
        editor.focus()

    def stop_typing(self, *, keep: bool) -> None:
        """Close the line."""
        editor = self.query_one('#editor', Input)
        if self.typing and keep:
            self.change(self.typing, self.typing.typed(editor.value))
        self.typing = None
        editor.remove_class('editing')
        self.query_one(FieldTable).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Keep what was typed."""
        event.stop()
        self.stop_typing(keep=True)

    def action_save(self, walk: int) -> None:
        """Close with the changes, if they are right."""
        self.stop_typing(keep=True)
        try:
            self.check(self.record, self.changes)
        except QueryError as exc:
            self.notify(str(exc), severity='error', markup=False)
            return
        self.dismiss((self.changes, walk))

    def action_cancel(self) -> None:
        """Close the line, or the form; changes need a second Esc."""
        if self.typing:
            self.stop_typing(keep=False)
        elif self.changes and not self.warned:
            self.warned = True
            self.notify('Esc again: discard the changes. Ctrl+S: save them', severity='warning')
        else:
            self.dismiss(({}, 0))
