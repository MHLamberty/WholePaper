# Publishing WholePaper on GitHub

For the maintainer. Steps 1 and 4 are needed once.

## 1. Before the repository becomes public

- Search GitHub for "wholepaper" and decide whether to keep the name. On 22 December 2026 it was free on PyPI.
- Put your name in `CITATION.cff` if you want to be cited.
- Look through the commits: they show the name and e-mail address of whoever made them. GitHub can hide your address, under *Settings, Emails*.

## 2. Push a change

```
git add .
git status
git commit -m "What changed"
git push
```

Look at what `git status` lists before you commit. There must be no PDF, EPUB or model file.

## 3. Watch the tests

Open the *Actions* tab. The *Tests* run covers Windows, two kinds of Mac and Linux, and checks two books with EPUBCheck. In a private repository these runs use up the free minutes of your account, and Mac minutes count ten times. Public repositories run them for free.

## 4. Settings

- *Settings, Code security*: turn on private vulnerability reporting, Dependabot alerts and secret scanning.
- *Settings, Rules*: protect `main` and require the *Tests* checks.
- *About* (on the front page): add a description and topics such as `epub`, `pdf`, `e-reader`, `research`.

## 5. Make a release

1. Set the version in `src/wholepaper/__init__.py`, `CITATION.cff` and `CHANGELOG.md`, and write `docs/release-notes.md`.
2. Commit, push, and then:

```
git tag v0.1.0
git push origin v0.1.0
```

3. The *Release* workflow builds the Windows installer, the portable zip and both Mac disk images. It installs and uses each of them, and puts them in a **draft** release.
4. Download the files from the draft and try them on a real computer. Then press *Publish release*.

To build without a release, start the *Release* workflow by hand from the *Actions* tab.

## 6. Signing, later

- **Windows:** the [SignPath Foundation](https://signpath.org) signs open source projects for free under conditions. One of them is that the project has already been released. `Uninstall.exe` is cut out of the setup file, so it needs a signature of its own.
- **macOS:** needs an Apple Developer membership (paid), then signing and notarising in the release workflow.
