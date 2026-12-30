# Test the game on your own phone

About 20 to 30 minutes. You need an Android phone with Android 7.0 or newer.

## Install

1. On GitHub, open the repository, then **Actions**, then the latest green
   **android** run. Sign in first.
2. Under **Artifacts**, download **owner-apk-mock-** (the long code after it is
   the commit) and unzip it. The run's summary page shows **Owner test APK**:
   the files, their size and their SHA-256. A newer one of these installs over an
   older one and keeps your saved game ([mock signing](../mock-signing.md)).
   Take it only from a run where every job is green and **upgrade** says PASS,
   not "NOT checked", unless we tell you it is the first signed build.
   If the run has no such artifact, signing is not set up or was skipped:
   **apk-mock-** is then the only one, and it cannot update an installed copy.
3. Most phones need the file with `arm64-v8a` in its name. Older or cheap phones
   need `armeabi-v7a`. If one refuses to install, try the other.
4. Open the file on the phone and allow installing from this source if asked.
5. If the phone says the app can't be updated or conflicts with an installed
   copy, **stop and tell us**. Don't uninstall the old copy: that deletes your
   saved game for good. This will happen once, going from an **apk-mock-** file
   to the first **owner-apk-mock-** one: they are signed with different keys.

## Play

Open **بازدید آزمایشی** (the test app; the store app is «آخرین بازدید»), tap «شروع پرونده», read the three short pages (or «رد کردن»)
and play to the end. Replies are at the bottom of a chat. «منتظر شما» marks the chat where the story goes on. Stuck on a
puzzle? Use the hint button under it.

## Look at these

| What | How | Good |
|---|---|---|
| Letters | Read any message | Persian letters are joined; nothing is cut off |
| Reading order | Messages with times, numbers or dates | They read in the right order; your replies are on the left, others on the right |
| Scrolling | In a long chat, drag up **slowly** from the newest message | The chat scrolls and stays where you leave it |
| Code field | The first puzzle: type a wrong code, then the right one | A keyboard opens, the digits show in Persian, the button can still be reached |
| Back button | Press back in a chat, a puzzle, a picture, the evidence tab | You go one step back; only on the first screen does the app close |
| Closing mid-game | Swipe the app away in the middle of a chat, open it again. Do it again with a puzzle open | The messages, the puzzle and the hints you took are still there. A code you had typed but not sent may be gone |
| Pictures | Open «مدارک», a piece with a picture, «بزرگ‌نمایی تصویر» | Pinch to zoom is smooth and the picture is sharp enough to read |
| Introduction | Tap «شروع پرونده» on a new game; go on and back with the phone's back button | Three pages, nothing cut off; «راهنمای بازی» shows them again later |
| Report card | Finish the case, then close the app and open the ending again | A total out of ۱۰۰ with four parts, the same after reopening |
| Calls | Answer a call | The text is readable to the end; «پایان تماس» works |

**TalkBack (optional).** Turn it on in Settings, Accessibility, and try a chat
and one puzzle. Each message should be read once with the sender's name, and
every button should say what it does. A «پیام بعدی» button moves the story on.

## Send back

Only your answers:

- the phone's model and Android version;
- the commit code from the artifact's name;
- for each row above: fine, or what went wrong and where;
- anything boring, confusing or too hard in the story or the puzzles;
- screenshots of the game if they help.

No personal data: no names, numbers, accounts, or screenshots that show your
notifications.
