"""The settings of a seed: which ones there are, how they are shown, and the form that changes them."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar

from rich.text import Text
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import DataTable, Footer, Input, Static

from datoso_plugin_browser.fields import NOTHING, choice
from datoso_plugin_browser.screens import WINDOW, FieldTable, key_at_cursor

if TYPE_CHECKING:
    from collections.abc import Iterable

    from datoso.api import Datoso
    from datoso.seed import SeedDefinition
    from textual.app import ComposeResult


@dataclass(frozen=True)
class Setting:
    """One setting of a seed."""

    section: str
    key: str
    choices: tuple[str, ...] = ()
    many: bool = False  # a comma list
    help: str = ''

    @property
    def name(self) -> str:
        """Its name in the file."""
        return f'{self.section}.{self.key}'

    def step(self, value: str | None, direction: int) -> str | None:
        """Return the next choice; ``None`` is not set."""
        choices = (None, *self.choices)
        now = next((index for index, one in enumerate(choices) if one and value and one.lower() == value.lower()), 0)
        return choices[(now + direction) % len(choices)]

    def shown(self, value: str | None) -> Text:
        """Return the value for the form."""
        if self.choices and not self.many:
            return choice(value or 'not set')
        return Text(value) if value else NOTHING


def settings_of(app: Datoso, definition: SeedDefinition) -> list[Setting]:
    """Return the settings of a seed: its options, its exports, and the others that a file gives it."""
    seed = definition.name.upper()
    found = [Setting((one.section or seed).upper(), one.config, ('true', 'false') if one.kind is bool
                     else tuple(one.choices or ()), one.kind is list, one.help) for one in definition.options]
    found += [Setting(seed, f'Export{one.name}', help=f'a folder: each fetch puts the files {one.files} there')
              for one in definition.exports]
    known = {one.name.lower() for one in found}
    return found + [Setting(seed, key) for key in app.settings.items(seed) if f'{seed}.{key}'.lower() not in known]


class Checks(ModalScreen):
    """Some values to check. Closes with the checked ones, ``None`` with Esc."""

    CSS = f'Checks {{ {WINDOW} }}\nChecks DataTable {{ height: auto; max-height: 30; }}'
    BINDINGS: ClassVar[list] = [
        Binding('space', 'check', 'Check'),
        Binding('enter', 'done', 'Done', priority=True),
        Binding('escape', 'dismiss(None)', 'Cancel'),
    ]

    def __init__(self, title: str, values: Iterable[str], checked: Iterable[str]) -> None:
        """Show ``values``; ``checked`` are the ones that are checked now."""
        super().__init__()
        self.text, self.values = title, tuple(values)
        wanted = {one.lower() for one in checked}
        self.checked = {one for one in self.values if one.lower() in wanted}

    def compose(self) -> ComposeResult:
        """Show the values."""
        with Vertical():
            yield Static(self.text, markup=False)
            yield DataTable(cursor_type='row', show_header=False)
        yield Footer()

    def on_mount(self) -> None:
        """Fill the list."""
        table = self.query_one(DataTable)
        for column in ('mark', 'value'):
            table.add_column(column, key=column)
        for one in self.values:
            table.add_row(self.mark(one), Text(one), key=one)
        table.focus()

    def mark(self, value: str) -> Text:
        """Return the mark of a value."""
        return Text('✓' if value in self.checked else ' ', style='bold green')

    def action_check(self) -> None:
        """Check or uncheck a value."""
        table = self.query_one(DataTable)
        if value := key_at_cursor(table):
            self.checked ^= {value}
            table.update_cell(value, 'mark', self.mark(value))

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Check with a click."""
        event.stop()
        self.action_check()

    def action_done(self) -> None:
        """Take the checked values, in the order of the list."""
        self.dismiss([one for one in self.values if one in self.checked])


class SeedForm(ModalScreen):
    """The settings of a seed. Closes with the ones that changed (``None``: remove it from the file)."""

    CSS = f"""
    SeedForm {{ {WINDOW} }}
    #title {{ text-style: bold; }}
    #info {{ color: $text-muted; margin-bottom: 1; }}
    SeedForm DataTable {{ height: auto; max-height: 20; }}
    #editor {{ display: none; }}
    #editor.editing {{ display: block; }}
    """
    BINDINGS: ClassVar[list] = [Binding('ctrl+s', 'save', 'Save'), Binding('escape', 'cancel', 'Cancel')]

    def __init__(self, app: Datoso, definition: SeedDefinition) -> None:
        """Read the settings as they are now."""
        super().__init__()
        self.definition = definition
        self.settings = {one.name: one for one in settings_of(app, definition)}
        self.before = {name: app.settings.get(one.section, one.key) or None for name, one in self.settings.items()}
        self.values = dict(self.before)
        self.typing: Setting | None = None
        self.warned = False

    def compose(self) -> ComposeResult:
        """Show the seed, its settings and the line to type in."""
        with Vertical():
            yield Static(f'{self.definition.name} {self.definition.version}', id='title', markup=False)
            yield Static(self.definition.description if self.settings else 'This seed has no settings', id='info',
                         markup=False)
            yield FieldTable(cursor_type='row', show_header=False)
            yield Input(id='editor')
        yield Footer()

    def on_mount(self) -> None:
        """Fill the settings."""
        table = self.query_one(FieldTable)
        for column in ('mark', 'label', 'value', 'help'):
            table.add_column(column, key=column)
        for one in self.settings.values():
            table.add_row(*self.cells(one), key=one.name)
        for key, text, style in (('save', 'Save', 'bold green'), ('cancel', 'Cancel', 'bold red')):
            table.add_row('', Text(text, style=style), '', '', key=key)
        table.focus()

    def cells(self, one: Setting) -> tuple[Text, ...]:
        """Return the row of a setting."""
        value = self.values[one.name]
        return (Text('●' if value != self.before[one.name] else ' ', style='yellow'), Text(one.key), one.shown(value),
                Text(one.help, style='dim'))

    @property
    def setting(self) -> Setting | None:
        """The setting under the cursor."""
        return self.settings.get(key_at_cursor(self.query_one(FieldTable)) or '')

    @property
    def changes(self) -> dict[Setting, str | None]:
        """The settings with a new value."""
        return {self.settings[name]: value for name, value in self.values.items() if value != self.before[name]}

    def change(self, one: Setting, value: str | None) -> None:
        """Give a setting a new value, not saved yet."""
        self.values[one.name], self.warned = value or None, False
        table = self.query_one(FieldTable)
        for column, cell in zip(('mark', 'label', 'value', 'help'), self.cells(one), strict=True):
            table.update_cell(one.name, column, cell, update_width=True)

    # ------------------------------------------------------------------ keys

    def action_step(self, direction: int) -> None:
        """Change a choice."""
        if (one := self.setting) and one.choices and not one.many:
            self.change(one, one.step(self.values[one.name], direction))

    def action_clear(self) -> None:
        """Remove a setting: its default comes back."""
        if one := self.setting:
            self.change(one, None)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Enter: change, check, type, or one of the last rows."""
        event.stop()
        one = self.setting
        if one is None:
            if event.row_key.value == 'save':
                self.action_save()
            else:
                self.dismiss({})
        elif not one.choices:
            self.action_type()
        elif one.many:
            def checked(values: list[str] | None) -> None:
                if values is not None:
                    self.change(one, ','.join(values))
            now = (self.values[one.name] or '').split(',')
            self.app.push_screen(Checks(f'{one.key}: {one.help}', one.choices, map(str.strip, now)), checked)
        else:
            self.action_step(1)

    def action_type(self) -> None:
        """Type the value of a setting."""
        one = self.setting
        if one is None or one.choices:
            return
        self.typing, editor = one, self.query_one('#editor', Input)
        editor.value = self.values[one.name] or ''
        editor.placeholder = f'{one.key}: Enter keeps it, Esc does not'
        editor.add_class('editing')
        editor.focus()

    def stop_typing(self, *, keep: bool) -> None:
        """Close the line."""
        editor = self.query_one('#editor', Input)
        if self.typing and keep:
            self.change(self.typing, editor.value.strip())
        self.typing = None
        editor.remove_class('editing')
        self.query_one(FieldTable).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """Keep what was typed."""
        event.stop()
        self.stop_typing(keep=True)

    def action_save(self) -> None:
        """Close with the changes."""
        self.stop_typing(keep=True)
        self.dismiss(self.changes)

    def action_cancel(self) -> None:
        """Close the line, or the form; changes need a second Esc."""
        if self.typing:
            self.stop_typing(keep=False)
        elif self.changes and not self.warned:
            self.warned = True
            self.notify('Esc again: discard the changes. Ctrl+S: save them', severity='warning')
        else:
            self.dismiss({})
