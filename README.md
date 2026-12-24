# Datoso Browser

Browse and edit the DATs of [datoso](https://github.com/laromicas/datoso) in the terminal.

```bash
pip install datoso_plugin_browser
datoso dat                                   # every DAT
datoso dat --find 'settings.status=disabled' # some of them
```

It needs datoso 2.0. `datoso dat` still prints when its output is not a terminal, or with `--output`, `--fields` or
`--only-names`.

| Where | Keys |
|---|---|
| List | `/` filter, Enter or `e` edit, `q` or Esc quit |
| Form | ←/→ change, Enter change, pick or type, `e` type, Del clear, Ctrl+S save, PgDn/PgUp save and open the next/previous, Esc cancel |
| Parents | type to filter, Space check, Enter done |

The filter is a part of `seed:name`, or a filter of `datoso dat --find` (`settings.status=disabled;seed=redump`).

- If automerge or the parents change, it asks when to build the DAT again: now, or at the next `--process`.
- If the place of the DAT changes, it asks when to move it.
- If another program changed the DAT after you opened it, nothing is saved: you choose to reload it, to use your
  changes on the new record, or to open the form again.
- You can continue while a DAT is built; the title shows the work.

## License

[MIT](LICENSE)
