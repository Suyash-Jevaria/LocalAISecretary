# Helping out

**Found a bug?** Open an issue with your graphics card, RAM and what happened. Remove names, emails and messages from anything you paste, logs included.

**Tried it on a new card?** That's very useful. Tell us the card, the model (Full or Light), whether it loaded, and the tokens per second shown in Chat.

**Changing code?**
- Keep it small, and say why in the pull request.
- Anything that changes Calendar, Gmail or sends a text must stay behind Approve. Run `py -X utf8 tests\safety.py`.
- After changing setup or engine settings, run `py -X utf8 tests\setup_test.py`. It uses no AI and no internet.
- `Install.bat --demo` (or `py Orbitary.pyw --demo`) opens the app with made-up data, which is handy for page changes.
- `tools\make_release.py` builds the installer and the update file for a release. Both must be attached to it: the Download link and the Update button use them.

One person looks after this for a few hours a week, so replies can take a few days.

## License of your changes

Orbitary uses the [GPL-3.0](LICENSE) license. By sending a change, you agree that it can be shared under that license, and that the project's owner can also use it under other terms.
