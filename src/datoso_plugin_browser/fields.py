"""The settings of a DAT that the form edits, and how each one is shown."""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal

from rich.text import Text

if TYPE_CHECKING:
    from datoso.api import Record

NOTHING = Text('—', style='dim')


@dataclass(frozen=True)
class Field:
    """One setting. ``choice``: ←/→ change it; ``text``: typed; ``dats``: DATs picked from the list."""

    name: str  # as in ``datoso dat --set``
    label: str
    kind: Literal['choice', 'text', 'dats']
    choices: tuple = ()
    in_list: bool = True  # also a column of the list
    help: str = ''

    def current(self, record: Record) -> Any:  # noqa: ANN401
        """Return the value of a record."""
        if self.name == 'settings.status':
            return record.status
        value = getattr(record.settings, self.name.split('.')[1])
        if self.kind == 'dats':
            return list(value)
        return bool(value) if self.choices == (False, True) else value

    @property
    def empty(self) -> Any:  # noqa: ANN401
        """The value of a setting that is not set."""
        return [] if self.kind == 'dats' else self.choices[0] if self.choices else None

    def step(self, value: Any, direction: int) -> Any:  # noqa: ANN401
        """Return the next choice."""
        index = self.choices.index(value) + direction if value in self.choices else 0
        return self.choices[index % len(self.choices)]

    def cell(self, record: Record) -> Text:
        """Return the value for the list."""
        value = self.current(record)
        if self.kind == 'dats':
            more = f' +{len(value) - 1}' if len(value) > 1 else ''
            return Text(f'{value[0]}{more}' if value else '')
        if value is True or value is False:
            return Text('✓' if value else '', style='green')
        return Text(value or '', style='green' if value == self.empty else 'red')

    def shown(self, value: Any) -> Text:  # noqa: ANN401
        """Return the value for the form."""
        if self.kind == 'choice':
            return choice({True: 'yes', False: 'no'}.get(value, value))
        if self.kind == 'dats':
            value = '; '.join(value)
        return Text(value) if value else NOTHING

    def typed(self, text: str) -> Any:  # noqa: ANN401
        """Return the value of a typed text (DATs are separated by ``;``)."""
        if self.kind == 'dats':
            return [one.strip() for one in text.split(';') if one.strip()]
        return text.strip() or None


def choice(text: str) -> Text:
    """Return a value that ←/→ change."""
    return Text.assemble(('◀ ', 'dim'), (text, 'bold'), (' ▶', 'dim'))


FIELDS = (
    Field('settings.status', 'Status', 'choice', ('enabled', 'disabled'),
          help='disabled: the next --process removes it from the DatRoot'),
    Field('settings.automerge', 'Automerge', 'choice', (False, True), help='remove the roms that it has two times'),
    Field('settings.parent', 'Parents', 'dats', help='remove the roms that these DATs have'),
    Field('settings.path', 'Path', 'text', in_list=False, help='your folder in the DatRoot, not the calculated one'),
    Field('settings.file', 'File name', 'text', in_list=False, help='your file name, not the calculated one'),
)
