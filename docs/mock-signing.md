# Signing the mock test APKs

Every CI build is normally signed with a throwaway debug key that differs from
run to run, so a new test APK cannot update an installed one, and uninstalling
deletes the saved game. To fix this, CI can sign the **mock** APKs of a main
build again with one fixed key.

That key is for mock test builds only. It is **not** a release key, and it is
never used for the Cafe Bazaar or Myket builds. Nothing is sold in these builds.

## What CI does

- `sign-mock` runs only for a push to `main`, after the APK and emulator jobs
  pass. It re-signs the three mock APKs, checks them and uploads
  `owner-apk-mock-<commit>` (kept 90 days).
- `upgrade` then installs the earlier signed build on an emulator, plays to the
  middle of case 1, installs the new one over it and plays to the end. With no
  earlier build, or after a key change, it says **NOT checked**. A green job with
  that message proves nothing.
- Until you finish the setup, both jobs show as **Skipped**.
- `upgrade-rehearsal` runs on every run, pull requests included: it signs two
  builds of one commit with a key it makes and deletes, and updates one over the
  other on Android 8.1. It shows that the tools work, not that your key or setup
  does.

Anyone who can see the repository's runs can download a signed APK. That gives
them no way to sign their own.

## One-time setup

Environment secrets are free in public repositories.

**1. Make the key.** On your own computer, or a browser shell that is only yours,
with `bash` and `openssl`, from a copy of this repository:

    bash tool/make_mock_key.sh ~/mock-signing-key

The folder must be new and outside any git checkout. The command prints the
certificate fingerprint and no secret.

**2. Make the environment.** On github.com, open the repository, then
**Settings > Environments > New environment**, name it `mock-signing`, then
**Configure environment**:

- under **Deployment branches and tags**, choose **Selected branches and tags**,
  **Add deployment branch or tag rule**, branch name `main`. Add nothing else.
  Do this **before** adding the secrets.

Before step 3, have the `main`-only rule checked independently (by someone other
than whoever set it, or through the GitHub API). The workflow cannot check it,
and without it any branch could read the secrets.

**3. Add the two secrets** on that same environment page, **Environment secrets >
Add environment secret**:

| Name | Value |
|---|---|
| `MOCK_KEYSTORE_BASE64` | the whole content of `keystore.base64` |
| `MOCK_KEYSTORE_PASSWORD` | the whole content of `keystore.password` |

Never add them as repository secrets: every branch could read those.

**4. Add the two variables** under **Settings > Secrets and variables > Actions >
Variables > New repository variable** (repository variables, not environment
ones):

| Name | Value |
|---|---|
| `MOCK_CERT_SHA256` | the fingerprint the script printed (64 characters, as it is) |
| `MOCK_SIGNING` | `on` |

**5. Keep a private backup** of `mock.p12` and `keystore.password`, for example in
a password manager. Then delete the folder. Never put any of it in the
repository, an issue, a chat or an email.

Also protect `main` (**Settings > Rules > Rulesets**, require a pull request):
whatever is merged into `main` can use the key.

The next push to `main` that changes the app or its tools is signed. To turn
signing off, set `MOCK_SIGNING` to anything else.

## The first signed APK

It **cannot** update the debug-signed APK you have now. Android refuses it. The
only way to install it is to uninstall the old copy, which **deletes the saved
game**. Do that only when you accept the loss; nothing does it automatically.
From then on, newer `owner-apk-mock` builds install over older ones.

## Changing the key, or losing it

Losing the key, or suspecting that someone else has it, costs one more reinstall
(and the saved game), nothing else. To change it:

1. run the script again with a new folder;
2. replace both secrets and `MOCK_CERT_SHA256`;
3. if the old key may have leaked, do not install anything signed with it that
   you did not download from this repository's own runs.

The next `upgrade` job says NOT checked, because the old build has the old key.

## If `upgrade` fails

It means the new build may not keep a saved game: do not install it over yours.
Later runs keep comparing with the last fully green build. If a save is broken on
purpose, delete the `owner-apk-mock-*` artifacts of the earlier runs (on each
run's page); the next run then says NOT checked and starts afresh.
