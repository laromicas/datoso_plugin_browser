"""Browse and edit the DATs of datoso in the terminal (``datoso dat``), and run the seeds (``datoso``)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from datoso.api import Plugin

if TYPE_CHECKING:
    from datoso.api import Datoso
    from datoso.api.report import Reporter

__version__ = '2.0.0b3'


def browse(app: Datoso, text: str, key: str | None) -> None:
    """Open the browser with a filter, or on the DAT ``key`` (``seed:name``)."""
    from datoso_plugin_browser.browser import Browser  # noqa: PLC0415 - textual is slow to load
    Browser(app, text, key).run()


def run_home(app: Datoso, reporter: Reporter) -> None:
    """Open the list of seeds."""
    from datoso_plugin_browser.home import home  # noqa: PLC0415 - textual is slow to load
    home(app, reporter)


PLUGIN = Plugin('browser', browse=browse, home=run_home)
