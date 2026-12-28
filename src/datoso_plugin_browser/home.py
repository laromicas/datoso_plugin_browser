"""``datoso`` alone: the seeds, and what can be done with them. A run shows the same output as the command line."""
from __future__ import annotations

import contextlib
import logging
import queue
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, ClassVar

from datoso.api import Action, RenameQuestion
from datoso.api.report import WORDS, line_of
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.screen import ModalScreen
from textual.widgets import DataTable, Footer, Header, RichLog, Static

from datoso_plugin_browser.browser import Browser
from datoso_plugin_browser.screens import Question, key_at_cursor
from datoso_plugin_browser.seeds import SeedForm, Setting

if TYPE_CHECKING:
    from collections.abc import Callable

    from datoso.api import Datoso, SeedQuestion, SeedStatus
    from datoso.api.report import Reporter

logger = logging.getLogger('datoso')
RUNS = {  # the options of ``Datoso.run``
    'both': {'fetch': True, 'process': True}, 'fetch': {'fetch': True}, 'process': {'process': True},
    'preview': {'dry_run': True}}
COLUMNS = {'mark': '', 'seed': 'Seed', 'all': 'In "all"', 'dats': 'DATs', 'fetched': 'Last fetch',
           'processed': 'Last process', 'results': 'Result'}
BUSY = ('menu', 'both', 'fetch', 'process', 'preview', 'settings', 'dats', 'skip')  # not while a run is going
TICK = 0.1  # seconds between two looks at the output


@dataclass
class State:
    """What stays while the DATs of a seed are open."""

    checked: set[str] = field(default_factory=set)
    lines: deque[Text] = field(default_factory=lambda: deque(maxlen=5000))
    seed: str | None = None  # under the cursor


class LineHandler(logging.Handler):
    """Puts the log lines in a queue: they come from any thread."""

    def __init__(self, level: int) -> None:
        """Take the lines from ``level``; the ones of other libraries only from WARNING."""
        super().__init__(level)
        self.lines: queue.SimpleQueue[Text] = queue.SimpleQueue()
        self.addFilter(lambda record: record.name.startswith('datoso') or record.levelno >= logging.WARNING)

    def emit(self, record: logging.LogRecord) -> None:
        """Take one line."""
        self.lines.put(line_of(record, self.format(record)))


def home(app: Datoso, reporter: Reporter) -> None:
    """Show the seeds, and the DATs of one when it is asked for, until the user quits."""
    state = State()
    while seed := Home(app, reporter, state).run():
        SeedDats(app, f'seed={seed}').run()


class SeedDats(Browser):
    """The DATs of a seed, opened from the list of seeds."""

    BINDINGS: ClassVar[list] = [Binding('q', 'back', 'Back to the seeds', key_display='q')]


class Home(App):
    """The seeds of datoso. Closes with the seed whose DATs to open, or ``None``."""

    TITLE = 'datoso'
    ENABLE_COMMAND_PALETTE = False
    CSS = """
    #seeds { height: auto; max-height: 50%; }
    #output { height: 1fr; border-top: solid $accent; padding: 0 1; }
    #live { height: auto; max-height: 40%; }
    """
    BINDINGS: ClassVar[list] = [
        Binding('enter', 'menu', 'Menu'),  # the list takes the key: see on_data_table_row_selected
        Binding('space', 'check', 'Check'),
        Binding('a', 'check_all', 'Check all'),
        Binding('b', 'start("both")', 'Fetch+process'),
        Binding('f', 'start("fetch")', 'Fetch'),
        Binding('p', 'start("process")', 'Process'),
        Binding('v', 'start("preview")', 'Preview'),
        Binding('s', 'settings', 'Settings'),
        Binding('d', 'dats', 'DATs'),
        Binding('k', 'skip', 'Skip in all'),
        Binding('x', 'stop', 'Stop'),
        Binding('q', 'leave', 'Quit'),
        Binding('ctrl+q', 'leave', show=False),
    ]

    def __init__(self, app: Datoso, reporter: Reporter, state: State | None = None) -> None:
        """``state``: what an earlier use left."""
        super().__init__()
        self.datoso, self.reporter, self.state = app, reporter, state or State()
        verbose, quiet = (app.settings.boolean('COMMAND', key) for key in ('Verbose', 'Quiet'))
        self.handler = LineHandler(logging.DEBUG if verbose else logging.WARNING if quiet else logging.INFO)
        self.seeds: dict[str, SeedStatus] = {}
        self.running: threading.Thread | None = None
        self.doing = ''
        self.stopping = self.leaving = False
        self.output, self.live = RichLog(id='output', max_lines=5000), Static(id='live')

    # ------------------------------------------------------------------ the list

    def compose(self) -> ComposeResult:
        """Show the seeds, the output and the live lines."""
        yield Header()
        yield DataTable(id='seeds', cursor_type='row', zebra_stripes=True)
        yield self.output
        yield self.live
        yield Footer()

    def on_mount(self) -> None:
        """Fill the list, and listen to the log."""
        table = self.query_one('#seeds', DataTable)
        for key, label in COLUMNS.items():
            table.add_column(label, key=key)
        self.fill()
        if self.state.seed in self.seeds:
            table.move_cursor(row=table.get_row_index(self.state.seed))
        table.focus()
        for line in self.state.lines:
            self.output.write(line)
        logging.getLogger().addHandler(self.handler)
        self.set_interval(TICK, self.tick)

    def on_unmount(self) -> None:
        """Stop listening."""
        logging.getLogger().removeHandler(self.handler)

    def fill(self) -> None:
        """Read the seeds again and show them. Only when no seed is running, or between two."""
        self.seeds = {one.name: one for one in self.datoso.overview()}
        table = self.query_one('#seeds', DataTable)
        for name, one in self.seeds.items():
            cells = self.cells(one)
            if name in table.rows:
                for column, cell in zip(COLUMNS, cells, strict=True):
                    table.update_cell(name, column, cell, update_width=True)
            else:
                table.add_row(*cells, key=name)
        self.show()

    def cells(self, one: SeedStatus) -> tuple[Text, ...]:
        """Return the row of a seed."""
        if one.error:
            result = Text(one.error.splitlines()[0], style='red')
        else:
            bad = {Action.ERROR.value, Action.CONFLICT.value}
            result = Text(', ').join(Text(f'{number} {WORDS[Action(name)].lower()}', style='red' if name in bad else '')
                                     for name, number in one.results.items())
        fetched = Text(when(one.fetched))
        if one.fetch_result not in ('', 'ok'):
            fetched.append(f' ({one.fetch_result})', style='red')
        return (self.mark(one.name), Text(one.name, style='dim' if one.skipped else ''),
                Text('skipped', style='yellow') if one.skipped else Text('yes'),
                Text(str(one.dats), justify='right'), fetched, Text(when(one.processed)), result)

    def mark(self, name: str) -> Text:
        """Return the mark of a seed."""
        return Text('✓' if name in self.state.checked else ' ', style='bold green')

    def show(self) -> None:
        """Show the title, and the keys that work now."""
        checked = f'{len(self.state.checked)} checked' if self.state.checked else ''
        state = (f'stopping · {self.doing}' if self.stopping else self.doing) if self.running else checked
        self.sub_title = ' · '.join(filter(None, (f'{len(self.seeds)} seeds', state)))
        self.refresh_bindings()

    def tick(self) -> None:
        """Show the new output."""
        output, live = self.output, self.live
        if not (output.is_attached and live.is_attached):  # the program is closing
            return
        while not self.handler.lines.empty():
            line = self.handler.lines.get()
            self.state.lines.append(line)
            output.write(line)
        live.display = self.reporter.active
        if self.reporter.active:
            live.update(self.reporter.view(self.size.width))

    @property
    def selected(self) -> str | None:
        """The seed under the cursor."""
        return key_at_cursor(self.query_one('#seeds', DataTable))

    def targets(self) -> list[str]:
        """Return the checked seeds, else the one under the cursor."""
        return [name for name in self.seeds if name in self.state.checked] or [one for one in [self.selected] if one]

    # ------------------------------------------------------------------ keys

    def check_action(self, action: str, parameters: tuple) -> bool | None:
        """Turn off the keys that do nothing now (``None``: shown, but off)."""
        if isinstance(self.screen, ModalScreen):
            return action not in {one.action.split('(')[0] for one in self.BINDINGS}
        name = parameters[0] if action == 'start' else action
        if name == 'stop':
            return bool(self.running)
        return None if name in BUSY and self.running else True

    def action_check(self) -> None:
        """Check or uncheck a seed."""
        if name := self.selected:
            self.state.checked ^= {name}
            self.query_one('#seeds', DataTable).update_cell(name, 'mark', self.mark(name))
            self.show()

    def action_check_all(self) -> None:
        """Check the seeds of ``datoso all``, or uncheck every seed."""
        wanted = {name for name, one in self.seeds.items() if not one.skipped and not one.error}
        self.state.checked = set() if self.state.checked else wanted
        for name in self.seeds:
            self.query_one('#seeds', DataTable).update_cell(name, 'mark', self.mark(name))
        self.show()

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        """Enter, or a click."""
        event.stop()
        self.action_menu()

    def action_menu(self) -> None:
        """Ask what to do."""
        if self.running or not self.selected:
            return
        names, one = self.targets(), self.selected
        answers = {'both': 'Fetch and process', 'fetch': 'Fetch', 'process': 'Process',
                   'preview': 'Preview: what --process will do'}
        if names == [one]:
            answers |= {'settings': 'Settings', 'dats': 'DATs', 'skip': 'Run it in "all" again'
                        if self.seeds[one].skipped else 'Skip it in "all"'}

        def answered(answer: str | None) -> None:
            if answer in RUNS:
                self.action_start(answer)
            elif answer:
                getattr(self, f'action_{answer}')()
        self.push_screen(Question(', '.join(names), answers), answered)

    def action_dats(self) -> None:
        """Open the DATs of a seed."""
        self.state.seed = self.selected
        self.exit(self.selected)

    def action_leave(self) -> None:
        """Quit; while a run is going, only after its current DAT."""
        if not self.running:
            self.exit()
            return

        def answered(answer: str | None) -> None:
            if answer == 'stop':
                self.leaving = True
                self.action_stop()
        self.push_screen(Question(f'{self.doing}. A download that has begun must end first.', {
            'stop': 'Stop after the current DAT, and quit', 'stay': 'Continue'}), answered)

    # ------------------------------------------------------------------ settings

    def action_settings(self) -> None:
        """Open the settings of a seed."""
        one = self.seeds.get(self.selected or '')
        if one is None or one.definition is None:
            self.notify(one.error if one else 'There is no seed', severity='error', markup=False)
            return

        def closed(changes: dict[Setting, str | None] | None) -> None:
            for setting, value in (changes or {}).items():
                self.save(setting.section, setting.key, value)
            if changes:
                self.fill()
        self.push_screen(SeedForm(self.datoso, one.definition), closed)

    def action_skip(self) -> None:
        """Skip a seed in ``datoso all``, or not any more."""
        name = self.selected
        if name is None:
            return
        names = [one.strip() for one in (self.datoso.settings.get('PROCESS', 'SkipSeeds') or '').split(',')]
        others = [one for one in names if one and one.lower() != name.lower()]
        wanted = not self.seeds[name].skipped
        self.save('PROCESS', 'SkipSeeds', ', '.join([*others, *([name] if wanted else [])]) or None)
        self.fill()
        if self.seeds[name].skipped is not wanted:
            self.notify(f'PROCESS.SeedIgnoreRegEx skips {name}', severity='warning', markup=False)

    def save(self, section: str, key: str, value: str | None) -> None:
        """Save a setting, and say so."""
        try:
            file = self.datoso.save_setting(section, key, value)
        except OSError as exc:
            self.notify(f'Not saved: {exc}', severity='error', markup=False)
            return
        now = self.datoso.settings.get(section, key) or None
        if value is not None and now != value:
            self.notify(f'{section}.{key} is saved in {file}, but the environment, a flag or ./.datosorc gives it '
                        f'another value: {now}', severity='warning', timeout=15, markup=False)
        else:
            self.notify(f'{section}.{key} {"removed from" if value is None else f"= {value} in"} {file}', markup=False)

    # ------------------------------------------------------------------ runs, in another thread

    def action_start(self, what: str) -> None:
        """Run the seeds; ``PROCESS.SeedWorkers`` says how many run at the same time."""
        names = self.targets()
        if self.running or not names:
            return
        self.stopping = False
        self.running = threading.Thread(target=self.work, args=(names, RUNS[what]), name='datoso run', daemon=True)
        self.running.start()

    def action_stop(self) -> None:
        """Stop after the current DAT."""
        self.stopping = True
        self.show()

    def tell(self, call: Callable[..., Any], *args: Any) -> None:  # noqa: ANN401
        """Call something of the screen from the thread of the run; the screen can be gone."""
        if self.is_running:
            with contextlib.suppress(RuntimeError):
                self.call_from_thread(call, *args)

    def work(self, names: list[str], options: dict[str, Any]) -> None:
        """Run some seeds; one that fails does not stop the others."""
        ran = []
        workers = min(len(names), self.datoso.settings.integer('PROCESS', 'SeedWorkers', 1))
        # with one worker, each seed is a group: the title says which one runs
        groups = [names] if workers > 1 else [[name] for name in names]
        for number, group in enumerate(groups, 1):
            if self.stopping:
                break
            self.tell(self.now, f'{group[0]} ({number} of {len(names)})' if len(groups) > 1 or len(names) == 1
                      else f'{len(names)} seeds, {workers} at the same time')
            for name, outcome in self.datoso.run_many(group, lambda: self.stopping, workers=workers, wait=False,
                                                      ask=self.ask, on_output=self.said, **options):
                ran.append(name)
                if isinstance(outcome, Exception):
                    logger.error('%s: %s', name, outcome)
                    logger.debug('Traceback:', exc_info=outcome)
                self.tell(self.fill)
            self.reporter.stop()
        self.reporter.totals([name for name in names if name in ran])
        self.tell(self.ended)

    @staticmethod
    def said(line: str) -> None:
        """Show what a hook of the user prints."""
        logger.info('  %s', line)

    def now(self, doing: str) -> None:
        """Say which seed runs."""
        self.doing = doing
        self.show()

    def ended(self) -> None:
        """Go back to the list."""
        self.running, self.stopping = None, False
        self.tick()
        self.show()
        if self.leaving:
            self.exit()

    def ask(self, question: RenameQuestion | SeedQuestion) -> bool:
        """Ask, and wait for the answer (called in the thread of the run)."""
        answered, answers = threading.Event(), []

        def closed(answer: str | None) -> None:
            answers.append(answer == 'yes')
            answered.set()
        texts = {'yes': 'Yes: keep its settings and its place', 'no': 'No: they are two DATs'}
        if not isinstance(question, RenameQuestion):  # of a seed that fetches
            texts = {'yes': 'Yes', 'no': 'No'}
        order = ('yes', 'no') if question.certain else ('no', 'yes')
        self.call_from_thread(self.push_screen, Question(question.text, {one: texts[one] for one in order}), closed)
        answered.wait()
        return answers[0]


def when(time: datetime | None) -> str:
    """Return a time as a person says it."""
    if time is None:
        return 'never'
    days = (datetime.now().astimezone().date() - time.date()).days
    if days < 7:  # noqa: PLR2004 - a week
        day = {0: 'today', 1: 'yesterday'}.get(days, f'{days} days ago')
        return f'{day} {time:%H:%M}' if days < 2 else day  # noqa: PLR2004 - only the last two days have an hour
    return f'{time:%Y-%m-%d}'
