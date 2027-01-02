# Security

Please don't report a security problem in a public issue. Use **Report a vulnerability** on this repository's Security tab.

Cutwillow runs a small server that accepts connections only from your own computer (127.0.0.1), and only with a random secret made each time it starts. Reports about getting around that, reading files it shouldn't serve, or damaging saved versions are especially useful.

When it opens, the window asks `api.github.com` for the newest release. Its content policy allows no other outside address.
When you press **Update now**, the helper asks the same address for the newest version number, size and SHA-256, downloads the installer from this repository's releases over HTTPS, and runs it only if the size and SHA-256 match. The address of the installer is fixed; no address from the answer is used. This proves that the file is the one published on this page. The installer isn't signed yet, so it can't prove who published it: someone who took over this repository could publish a file that passes. The **Download** button opens the same fixed address in your browser instead.


For captions in some languages, a button offers a larger speech model. When you press it, the helper downloads one fixed file from `huggingface.co` over HTTPS and keeps it only if its size and SHA-256 are the ones written in the app.

Only the newest release gets fixes.
