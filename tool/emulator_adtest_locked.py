#!/usr/bin/env python3
"""A real test ad opens a locked case for good, on a running emulator.

Usage: emulator_adtest_locked.py --apk APK --out DIR [--serial emulator-PORT]

APK is the adtest build of tool/build_adtest_locked.py: an invented case, locked
and listed first, and case 1. Like emulator_adtest.py it changes the device, so
it only runs on a verified emulator.

1. Fresh install, network on: the invented case is locked and case 1 is free.
2. Taps the card's watch button, accepts and follows the ad. After a reward the
   card shows the case open, with the start button leading to its introduction.
   The case is not entered yet: a saved game would open it by itself.
3. Force stop, network off, start: still open, no consent sheet and no ad SDK.
   Then the case is entered.

The ad depends on Adivery's server. Without a reward the run prints NOT PROVEN
with the reason and passes, if the case stayed locked, also after the restart.
It fails on a case opened without a reward, a reward that left it locked, an
unlock lost by the restart, a crash or a missing card.
"""

import json
import pathlib
import sys
import time

import emulator_adtest as adtest
import emulator_smoke as smoke
from emulator_play import Screen
from emulator_smoke import SmokeFailure

# Strings of app/lib/ui/strings.dart (checked by the test).
LOCKED = "قفل"
WATCH = "باز کردن با دیدن یک تبلیغ"
UNLOCKED = "پرونده باز شد."
START = "شروع پرونده"
INTRO = "شما کارآگاه این پرونده‌اید"
SKIP = "رد کردن"
EVIDENCE = "مدارک"
# What the card says after an ad -> the name of the result.
CARD_RESULTS = {
    UNLOCKED: "earned",
    "پرونده باز است، ولی این باز شدن ذخیره نشد؛ شاید بعد از بستن برنامه "
    "دوباره تبلیغ بخواهد.": "earned, not stored",
    "تبلیغ تا آخر دیده نشد؛ پرونده هنوز قفل است.": "dismissed",
    "رضایت داده نشد؛ پرونده همچنان قفل است": "declined",
    "الان تبلیغی در دسترس نیست. اینترنت را بررسی کنید و دوباره تلاش کنید.":
        "unavailable",
    "تبلیغ نمایش داده نشد؛ پرونده هنوز قفل است. دوباره تلاش کنید.": "failed",
    adtest.RESTART: "restartNeeded",
}
# Every text of the invented case is this (parity.texts_for).
INVENTED_TEXT = "x"
# StoreAdsImpl.kt: the SDK's screen closed with a reward.
REWARDED = "ad closed: rewarded=true"
CASE_ONE_TEXTS = (
    pathlib.Path(__file__).resolve().parent.parent
    / "scenarios/nilan-folio/locales/fa.json"
)
SWIPES = 8


def case_one_title():
    return json.loads(CASE_ONE_TEXTS.read_text(encoding="utf-8"))["case.title"]


def card_result(xml):
    """The result the locked card shows, or None."""
    for node in Screen(xml).nodes:
        for line in node.lines:
            if line in CARD_RESULTS:
                return CARD_RESULTS[line]
    return None


def locks(node):
    """Whether the node is a mark of a locked card."""
    return any(line in (LOCKED, WATCH, adtest.RESTART) for line in node.lines)


def top_of(node):
    return node.bounds[1]


def read_home(screens, one):
    """What the case list shows, from its screens in order from the top:
    whether a card is locked, and the invented card's start button on the first
    screen. Fails unless the invented card is there and case 1, titled [one],
    is below it with a start button and no lock."""
    locked = invented = free = False
    for screen in screens:
        titles = [top_of(n) for n in screen.nodes if one in n.lines]
        for node in screen.nodes:
            of_case_one = bool(titles) and top_of(node) >= min(titles)
            if locks(node):
                if of_case_one:
                    raise SmokeFailure("case 1 is locked")
                locked = True
            if of_case_one and START in node.lines:
                free = True
            if not of_case_one and INVENTED_TEXT in node.lines:
                invented = True
    if not invented:
        raise SmokeFailure("the card of the invented case is not there")
    if not free:
        raise SmokeFailure("no card of case 1 with a start button")
    return locked, start_button(screens[0], one)


def start_button(screen, one):
    """The start button above case 1, or None."""
    limit = min(
        (top_of(n) for n in screen.nodes if one in n.lines), default=float("inf")
    )
    found = [n for n in screen.nodes if START in n.lines and top_of(n) < limit]
    return min(found, key=top_of) if found else None


def judge(rewarded, result, open_now, open_after):
    """The verdict line. [rewarded] is what the SDK said, [result] what the
    card said, [open_now] and [open_after] whether the case was open after the
    ad and after the restart. Raises on anything that must fail the run."""
    said = f"(card: {result or 'no result'}, SDK reward: {rewarded})"
    if not rewarded and open_now:
        raise SmokeFailure(f"wrong unlock: open without a reward {said}")
    if not rewarded and open_after:
        raise SmokeFailure(f"wrong unlock: open after the restart {said}")
    if rewarded and not open_now:
        raise SmokeFailure(f"rewarded, but the case stayed locked {said}")
    if rewarded and not open_after:
        raise SmokeFailure(f"unlock lost after the restart {said}")
    if rewarded:
        return f"PROVEN: the ad opened the case, also after a restart {said}"
    return f"NOT PROVEN: no reward, the case stayed locked {said}"


def swipe(screen, down):
    areas = screen.scrollables()
    if not areas:
        return
    left, top, right, bottom = max(
        (a.bounds for a in areas), key=lambda b: (b[2] - b[0]) * (b[3] - b[1])
    )
    x, height = (left + right) // 2, bottom - top
    low, high = top + height * 4 // 5, top + height // 5
    start, end = (low, high) if down else (high, low)
    smoke.shell("input", "swipe", str(x), str(start), str(x), str(end), "600")
    time.sleep(1)


def home(phone):
    """read_home of the whole list; leaves it at its top."""
    one = case_one_title()
    # The cards are read and drawn after the first frame.
    adtest.wait_until(lambda: shows_invented(phone), adtest.RESULT_SECONDS)
    time.sleep(adtest.SETTLE_SECONDS)
    screens = [Screen(phone.dump())]
    for _ in range(SWIPES):
        swipe(screens[-1], down=True)
        screen = Screen(phone.dump())
        if screen.signature() == screens[-1].signature():
            break
        screens.append(screen)
    for _ in screens[1:]:
        swipe(Screen(phone.dump()), down=False)
    phone.check_alive()
    return read_home(screens, one)


def shows_invented(phone):
    phone.check_alive()
    return any(INVENTED_TEXT in n.lines for n in Screen(phone.dump()).nodes)


def open_intro(phone, button):
    if button is None:
        raise SmokeFailure("open, but no start button on the invented card")
    phone.tap(button.center)
    phone.wait_for(INTRO)


def start(phone, what):
    phone.force_stop()
    phone.new_launch()
    smoke.start_app(phone, what)
    phone.wait_for(adtest.AD_TEST)


def watch(phone):
    """Taps the card's button and follows the ad; what the card then says."""
    before = len(adtest.ad_messages(phone.read_log()))
    phone.tap(phone.wait_for(WATCH))
    accept = phone.wait_for(adtest.ACCEPT)
    # The sheet ignores a tap that comes at once.
    time.sleep(1)
    phone.tap(accept)
    try:
        result = adtest.wait_for_result(phone, ad_screen=True, read=card_result)
        if result == "ad shown":
            result = adtest.follow_ad(phone, before, read=card_result)
    except SmokeFailure as failure:
        # A dead app fails here again; anything else is the service's.
        phone.check_alive()
        print(f"ADTEST| locked case: no result: {failure}")
        result = None
    phone.screenshot("locked-after-ad.png")
    return before, result


def drive(phone, apk):
    adtest.install_fresh(phone, apk)
    adtest.set_network(True)
    start(phone, "the start with a locked case")
    locked, _ = home(phone)
    if not locked:
        raise SmokeFailure("wrong unlock: open before any ad")
    phone.screenshot("locked-before.png")
    print("ADTEST| locked case: locked, case 1 free")

    before, result = watch(phone)
    # An ad that never closed is still in front; the restart removes it.
    open_now = False
    if not adtest.ad_in_front():
        locked, button = home(phone)
        open_now = not locked
        if open_now:
            open_intro(phone, button)
            smoke.shell("input", "keyevent", "4")
            phone.wait_for(START)

    adtest.set_network(False)
    configured = adtest.ad_messages(phone.read_log()).count(adtest.CONFIGURE_TEXT)
    start(phone, "the start with no network")
    locked, button = home(phone)
    phone.screenshot("locked-after-restart.png")
    consent = smoke.find_center(phone.dump(), adtest.ACCEPT) is not None
    if consent or adtest.ad_in_front():
        raise SmokeFailure("a consent sheet or an ad after the restart")
    messages = adtest.ad_messages(phone.read_log())
    if messages.count(adtest.CONFIGURE_TEXT) != configured:
        raise SmokeFailure("the ad SDK was configured after the restart")
    if not locked:
        open_intro(phone, button)
        phone.tap(phone.wait_for(SKIP))
        phone.wait_for(EVIDENCE)
        phone.screenshot("locked-entered.png")
        phone.check_alive()

    rewarded = any(m.startswith(REWARDED) for m in messages[before:])
    line = judge(rewarded, result, open_now, not locked)
    print(f"ADTEST| locked case: {line}")
    if not rewarded:
        print(f"::warning::locked case unlock {line}")


if __name__ == "__main__":
    sys.exit(adtest.main(
        steps=drive, description="A locked case and the adtest ad on an emulator."
    ))
