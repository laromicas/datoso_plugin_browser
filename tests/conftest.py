"""An application with four DATs in a temporary DatRoot, and a function that drives the browser."""
import asyncio
from dataclasses import replace

import pytest
from datoso import ROOT_FOLDER
from datoso.api import Datoso, Seeds
from datoso.seed import NameParts, SeedDefinition, Source
from datoso.settings import load_settings
from datoso_plugin_browser.browser import Browser


def dat_text(name, roms):
    """Return a DAT with a game for each letter."""
    games = ''.join(f'<game name="{one}"><rom name="{one}" size="1" sha1="{one * 40}"/></game>\n' for one in roms)
    return (f'<?xml version="1.0"?>\n<datafile>\n<header><name>{name}</name><version>2026-01-01</version></header>\n'
            f'{games}</datafile>\n')


def namer(info, _ctx):
    """Name a DAT by its header."""
    return NameParts(system=info.name, date=info.header['version'])


@pytest.fixture
def app(tmp_path):
    """Return the application."""
    dats = tmp_path / 'down' / 'x' / 'dats'
    dats.mkdir(parents=True)
    for name, roms in {'Alpha': 'ab', 'Beta': 'a', 'Gamma': 'c', 'Top [1]': 'd'}.items():
        (dats / f'{name}.dat').write_text(dat_text(name, roms))
    values = {'DatosoPath': tmp_path / 'store', 'DownloadPath': tmp_path / 'down', 'DatPath': tmp_path / 'root'}
    settings = load_settings(files=[ROOT_FOLDER / 'datoso.ini'], environ={}, base=tmp_path,
                             cli={('PATHS', key): str(value) for key, value in values.items()})
    seed = SeedDefinition('x', 'x', 'x', '1', fetch=lambda _ctx: None, sources=(Source('', namer),))
    app = Datoso(settings, seeds=Seeds({'x': lambda: seed}), plugins=())
    assert app.run('x', process=True).exit_code == 0
    return app


@pytest.fixture
def drive(app):
    """Return a function that opens the browser, presses keys, and returns it with what it said."""
    def drive(*keys, text='', key=None, check=None):
        async def run():
            browser = Browser(app, text, key)
            async with browser.run_test(size=(140, 45)) as pilot:
                async def settle():
                    await pilot.pause(0)
                    while browser.working:
                        await pilot.pause(0.01)
                    await pilot.pause(0)
                await settle()
                for one in keys:
                    if callable(one):
                        one(browser)
                    elif one.startswith('type:'):
                        await pilot.press(*('space' if letter == ' ' else letter for letter in one[5:]))
                    else:
                        await pilot.press(one)
                    await settle()
                browser.said = [note.message for note in browser._notifications]
                if check:
                    check(browser)
            return browser
        return asyncio.run(run())
    return drive


@pytest.fixture
def edited(app):
    """Return a function that changes a record as another program would."""
    def edited(name, **settings):
        other = type(app.store)(app.store.root).load()
        record = other.get('x', name)
        other.save(replace(record, settings=replace(record.settings, **settings)))
    return edited
