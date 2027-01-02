# Contributing

Thank you for helping. Small, focused changes are easiest to review.

## Set up

You need Python 3.10 or newer. The app uses only the standard library.

    python cutwillow.pyw                      run it
    python -m unittest discover -s tests      test it

Set `CUTWILLOW_DATA` to a temporary folder while developing, so your own recent files stay out of the way.

## Where things are

| File | Job |
|---|---|
| `cutwillow/history.py` | Versions: save, restore, verify |
| `cutwillow/check.py` | Compares a version with the one before it |
| `cutwillow/rules.py` | The person's rules for a video, and checking them in every version |
| `cutwillow/captions.py`, `cutwillow/styles.py` | Writes down what is said, and puts it on the picture |
| `cutwillow/silence.py` | Finds long pauses, and cuts them into a new version |
| `cutwillow/project.py` | Which project files to keep, and which to leave out |
| `cutwillow/library.py` | Saved requests and templates |
| `cutwillow/setup.py` | The section added to an assistant's instructions |
| `cutwillow/notes.py` | Review notes and stills |
| `cutwillow/update.py` | The message about a new version, and Update now. It shows only the first sentence of the release notes' first point, so make that one short and about what matters most to people |
| `cutwillow/server.py` | The local helper behind the window |
| `cutwillow/cli.py` | Commands, and the guide for assistants |
| `cutwillow/web/` | The window: plain HTML, CSS and JavaScript |
| `packaging/` | The Windows app and installer. `check_old.py` tries an update from an older public version |

## Promises to keep

- Never delete or overwrite a person's video, notes or versions. Bringing back a version may replace project files, but only after keeping a copy.
- Never send anything about the person or their work off the computer. The only thing Cutwillow does online by itself is ask GitHub for the newest version number, and people can turn that off.
- Older notes and versions must keep opening.
- Say problems in plain words and tell the person what to do next.
- A new feature is finished when people can find it: a small tour in `SMALL` and a line in `NEWS`, both in `web/app.js`. The first tour stays at seven steps.
- Ask in an issue before adding a dependency.

## Send a change

1. For anything bigger than a small fix, open an issue first.
2. Add a test that fails without your change.
3. Run the tests, then open a pull request saying what changed for the user and how you checked it.

AI-assisted code is welcome. Read and test it yourself first. By contributing, you agree that your work is under the MIT license.

Please be kind. Harassment or personal attacks aren't welcome, and maintainers may remove them.
