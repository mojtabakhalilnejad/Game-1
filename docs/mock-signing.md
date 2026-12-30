# Signing the mock test APKs

Every CI build is normally signed with a throwaway debug key that differs from
run to run, so a new test APK cannot update an installed one, and uninstalling
deletes the saved game. To fix this, CI can sign the **mock** APKs of a main
build again with one fixed key.

That key is for mock test builds only. It is **not** a release key, and it is
never used for the Cafe Bazaar or Myket builds. Nothing is sold in these builds.

## What CI does

- `sign-mock` runs only for a push to `main`, or a run started by hand on
  `main`, after the APK, emulator and rehearsal jobs pass. It re-signs the three
  mock APKs, checks them and uploads `owner-apk-mock-<commit>` (kept 90 days).
- `upgrade` then installs the earlier signed build on an emulator, plays to the
  middle of case 1, installs the new one over it and plays to the end. With no
  earlier build, or after a key change, it says **NOT checked**. A green job with
  that message proves nothing.
- At the ending `upgrade` also checks the save format, what the personal record
  says of the game begun on the old build, and that deleting the record empties
  it, keeps the case saves byte for byte and survives a restart. A game begun on
  a build without run ids (save format 1) must not count, so that run deletes a
  record that holds only a nickname the check typed.
- For an update that changes the rubric, `upgrade_check.py run --story finished`
  updates after a scored ending instead: the old result must stay as it was,
  marked as of the older rubric, and a new run with one hint must be added once.
  CI does not run it; it needs two different versions and a step limit of at
  least 40 minutes.
- An expired earlier artifact (after 90 days) counts as no earlier build.
- Until you finish the setup, both jobs show as **Skipped**.
- `upgrade-rehearsal` runs on every run, pull requests included, once each for
  mock, bazaar and myket: it signs two builds of one commit (the second with the
  next version code) with a key it makes and deletes, and updates one over the
  other on Android 8.1. Nothing it signs is uploaded. Store flavors can be signed
  in this rehearsal only. It shows that the tools work and that saves survive an
  update of the same code, not that your key or setup does, and nothing about a
  store's signing or an update from an older version. `sign-mock` waits for all
  three. The rehearsal reads only `REHEARSAL_KEYSTORE_BASE64`, `REHEARSAL_KEYSTORE_PASSWORD`
  and `REHEARSAL_CERT_SHA256`, and refuses the `MOCK_*` variables and the fixed
  mock certificate. Before the first signature `keytool` reads the certificate
  in the keystore; unless it is `REHEARSAL_CERT_SHA256` and not the fixed mock
  one, nothing is signed. Every APK's manifest names its flavor, so a renamed bazaar
  or myket APK is refused.

Anyone who can see the repository's runs can download a signed APK. That gives
them no way to sign their own.

## Which APK to hand out

`owner-apk-mock-<commit>` is uploaded **before** `upgrade` has finished, so the
artifact being there says nothing yet. Hand it out only if **both** hold:

- the **whole run** is green;
- `upgrade` says **PASS** on both Android versions (see the run's summary), not
  **NOT checked**.

The first signed run, and the first one after a key change, have nothing to
upgrade from: they are bootstrap only. Make a second run to get a PASS.

## A second run without a code change

Wait until the earlier run has finished (a new run on `main` cancels one still
in progress). Then, on github.com, open **Actions**, the **android** workflow,
**Run workflow**, branch `main`. The new run has a higher `versionCode` and
upgrades from the earlier one.

**Re-running** an old run is not the same: it keeps its `versionCode` and never
compares with itself. A run started by hand on another branch is never signed.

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

The next push to `main` that changes the app or its tools is signed, or start a
run by hand (above). To turn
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
3. in a pull request, set `MOCK_CERT` in `tool/sign_mock.py` to the same new
   value. Rehearsals and `tool/sign_release.py` use it to recognise the fixed mock
   key and refuse it; until it is changed they only recognise the old one;
4. if the old key may have leaked, do not install anything signed with it that
   you did not download from this repository's own runs.

The next `upgrade` job says NOT checked, because the old build has the old key.
That run is bootstrap only; make a second one.

## If `upgrade` fails

It means the new build may not keep a saved game: do not install it over yours.
Later runs keep comparing with the last fully green build. If a save is broken on
purpose, delete the `owner-apk-mock-*` artifacts of the earlier runs (on each
run's page); the next run then says NOT checked and starts afresh.
