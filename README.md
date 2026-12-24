Lets you pick a SOURCE JSON (the binds you want) and one or more TARGET JSON files (the configs to update).

It removes all "key" fields from each target, then copies the "key" fields from the source for modules that exist in both files.

Saves each result next to its target as `TARGETNAME_mybind.json` (the original files are left untouched). If that file already exists with other content, the old one is kept as `TARGETNAME_mybind.json.bak`. If the name is already the one of the source or of a target, a number is added.

The result area shows, for each file, how many binds were applied, which modules of the source are missing from the config, and which modules no longer have a bind.

## Usage

Needs Python 3 with Tkinter (included in the Windows installer from python.org). Nothing else to install.

```
python mybind.py
```

1. Choose the SOURCE (the last one that worked is already filled in).
2. Add the TARGETS. You can also give them on the command line, or drop them on `mybind.py` in Windows: `python mybind.py config1.json config2.json`
3. Click "Apply binds" or press Enter.

File dialogs open in `%APPDATA%\.minecraft\config\Myau` by default.

The UI language auto-detects (French or English).

To choose the output file or folder yourself, set `ASK_WHERE_TO_SAVE = True` at the top of `mybind.py`. The name of the results is set there too (`OUTPUT_NAME_PATTERN`).

## Tests

```
python -m unittest
```
