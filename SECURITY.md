# Security

## Reporting

Please report a security problem privately: on GitHub choose *Security*, then *Report a vulnerability*. Do not open a public issue for it.

Only the latest release is supported.

## What to expect of the program

- It works on your computer and sends nothing anywhere. The one exception is the layout model: if it did not come with the download, the app fetches it from Hugging Face when you ask, and checks its SHA-256 fingerprint.
- The app's window talks to a small server that listens on 127.0.0.1 only and needs a key made anew at each start. The address that opens it works once and for one minute. On a Mac or Linux computer, another person who is logged in at the same moment could read that address from the list of running programs.
- PDFs come from strangers. Each one is read in a separate process, which protects the app from a crash. It is **not** a sandbox: a flaw in PDFium could still be used by a hostile PDF, as in any PDF reader. Keep WholePaper up to date.
- PDF passwords are used for one conversion and are not saved.
