# Datoso Browser

Run the seeds of [datoso](https://github.com/laromicas/datoso), and browse and edit their DATs, in the terminal.

```bash
pip install datoso_plugin_browser
datoso                                       # the seeds: fetch, process, settings
datoso dat                                   # every DAT
datoso dat --find 'settings.status=disabled' # some of them
```

It needs datoso 2.0.0b8. `datoso` alone shows its help when there is no terminal. `datoso dat` still prints when its
output is not a terminal, or with `--output`, `--fields` or `--only-names`.

| Where | Keys |
|---|---|
| Seeds | Enter menu, Space check, `a` check all, `b` fetch and process, `f` fetch, `p` process, `v` preview, `s` settings, `d` DATs, `k` skip or not in `datoso all`, `x` stop after the current DAT, `q` quit |
| Settings of a seed | ←/→ change, Enter change, check or type, Del clear (the default comes back), Ctrl+S save, Esc cancel |
| DATs | `/` filter, Enter or `e` edit, `q` or Esc quit |
| Form | ←/→ change, Enter change, pick or type, `e` type, Del clear, Ctrl+S save, PgDn/PgUp save and open the next/previous, Esc cancel |
| Parents | type to filter, Space check, Enter done |

The runs are for the checked seeds, or the one under the cursor, with the same output as the command line. They go one
after another: `x` and `q` wait for a download that has begun. With `datoso config --set PROCESS.SeedWorkers 2`, two seeds
run at the same time, and `x` also stops the downloads.

The column `In "all"` says if `datoso all` runs the seed; `k` changes it. The settings are saved in your settings file.

The filter is a part of `seed:name`, or a filter of `datoso dat --find` (`settings.status=disabled;seed=redump`).

- If automerge or the parents change, it asks when to build the DAT again: now, or at the next `--process`.
- If the place of the DAT changes, it asks when to move it.
- If another program changed the DAT after you opened it, nothing is saved: you choose to reload it, to use your
  changes on the new record, or to open the form again.
- You can continue while a DAT is built; the title shows the work.

## License

[MIT](LICENSE)
