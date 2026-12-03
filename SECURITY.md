# Security Policy

## Scope

This repository holds small Godot projects that show engine bugs, and Python scripts that run them.
There are no releases. Only the current `main` branch is considered.

Report here:

- A script that reads, writes, sends or downloads something it should not.
- Personal data (names, paths, emails, keys) in the repository or its history.

Some repros crash Godot or delete their own test file on purpose; that is the bug they show. A
security problem in Godot itself goes to the Godot project, not here:
<https://github.com/godotengine/godot/security/policy>.

## How to report

If the repository's **Security** tab shows **Report a vulnerability**, use that private form. If it
does not, open an issue that says only that you have a security report, with no details, and wait
for a private way to send them.

Say what you found and where it is (file and line). Use placeholders instead of real secrets or
other people's data.

## What to expect

Reports are read when time allows. No reply is guaranteed, and no fix or fix date is promised. The
code is free, unpaid and provided "AS IS" under the Apache License 2.0.
