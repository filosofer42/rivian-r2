from datetime import datetime, timedelta, timezone

from r2log.sun import is_down

DENVER = {"lat": 39.7, "lon": -105.0}


def ms(*at, tz=None):
    return int(datetime(*at, tzinfo=tz).timestamp() * 1000)


def test_follows_the_sun_through_the_year():
    # Denver's published times, 15 minutes either side
    for (m, d), offset, rise, down in [((12, 25), -7, (7, 19), (16, 41)), ((6, 21), -6, (5, 32), (20, 31))]:
        tz = timezone(timedelta(hours=offset))
        for (hour, minute), dark_before in ((rise, True), (down, False)):
            at = ms(2026, m, d, hour, minute, tz=tz)
            assert is_down(at - 15 * 60_000, DENVER) is dark_before
            assert is_down(at + 15 * 60_000, DENVER) is not dark_before


def test_uses_the_clock_without_a_place():
    assert [is_down(ms(2026, 12, 25, h), None) for h in (6, 7, 18, 19)] == [True, False, False, True]
