"""Floor board rules that do not need a database."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.modules.attendance.live_board import (
    BoardPerson,
    DayMark,
    PunchMark,
    WorkShift,
    classify_live_board,
)
from app.modules.devices.service import drift_seconds_between, fleet_status
from edge_agent.install import systemd_unit
from edge_agent.upload import heartbeat_url

IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 12, 16)
NOW = datetime(2026, 12, 16, 10, 0, tzinfo=IST)
START = datetime(2026, 12, 16, 9, 0, tzinfo=IST)


def _person(employee_id: str = "e1") -> BoardPerson:
    return BoardPerson(employee_id, "EMP1", "Asha Rao", "Main Gate", "Spinning")


def test_someone_who_punched_in_after_the_start_is_in_and_late() -> None:
    cards = classify_live_board(
        [_person()],
        [WorkShift("e1", TODAY, START)],
        [PunchMark("e1", START + timedelta(minutes=20), "IN")],
        [],
        set(),
        NOW,
        TODAY,
    )
    buckets = {card.bucket for card in cards}
    assert buckets == {"IN", "LATE"}


def test_an_out_punch_means_they_are_not_still_in() -> None:
    cards = classify_live_board(
        [_person()],
        [WorkShift("e1", TODAY, START)],
        [
            PunchMark("e1", START, "IN"),
            PunchMark("e1", START + timedelta(hours=1), "OUT"),
        ],
        [],
        set(),
        NOW,
        TODAY,
    )
    assert "IN" not in {card.bucket for card in cards}


def test_a_started_shift_with_no_punch_is_missing_unless_excused() -> None:
    missing = classify_live_board([_person()], [WorkShift("e1", TODAY, START)], [], [], set(), NOW, TODAY)
    excused = classify_live_board([_person()], [WorkShift("e1", TODAY, START)], [], [], {"e1"}, NOW, TODAY)
    later = classify_live_board(
        [_person()],
        [WorkShift("e1", TODAY, NOW + timedelta(hours=1))],
        [],
        [],
        set(),
        NOW,
        TODAY,
    )
    assert [card.bucket for card in missing] == ["MISSING"]
    assert excused == []
    assert later == []


def test_three_scheduled_absences_join_the_queue() -> None:
    days = [TODAY - timedelta(days=offset) for offset in (1, 2, 3)]
    cards = classify_live_board(
        [_person()],
        [WorkShift("e1", day, None) for day in days],
        [],
        [DayMark("e1", day, "ABSENT", 0) for day in days],
        set(),
        NOW,
        TODAY,
    )
    assert [card.bucket for card in cards] == ["ABSENT_3_DAY"]
    assert "2026-12-13" in cards[0].detail


def test_an_unscheduled_day_does_not_break_three_absences() -> None:
    scheduled = [date(2026, 12, 15), date(2026, 12, 13), date(2026, 12, 12)]
    cards = classify_live_board(
        [_person()],
        [WorkShift("e1", day, None) for day in scheduled],
        [],
        [DayMark("e1", day, "ABSENT", 0) for day in scheduled],
        set(),
        NOW,
        TODAY,
    )
    assert [card.bucket for card in cards] == ["ABSENT_3_DAY"]


def test_a_present_day_breaks_the_absence_streak() -> None:
    cards = classify_live_board(
        [_person()],
        [
            WorkShift("e1", TODAY - timedelta(days=1), None),
            WorkShift("e1", TODAY - timedelta(days=2), None),
            WorkShift("e1", TODAY - timedelta(days=3), None),
        ],
        [],
        [
            DayMark("e1", TODAY - timedelta(days=1), "PRESENT", 0),
            DayMark("e1", TODAY - timedelta(days=2), "ABSENT", 0),
            DayMark("e1", TODAY - timedelta(days=3), "ABSENT", 0),
        ],
        set(),
        NOW,
        TODAY,
    )
    assert cards == []


def test_a_terminal_is_online_for_fifteen_minutes_and_drift_is_five_minutes() -> None:
    seen = datetime(2026, 12, 16, 10, 0, tzinfo=IST)
    assert fleet_status(seen, seen + timedelta(minutes=14)) == "ONLINE"
    assert fleet_status(seen, seen + timedelta(minutes=16)) == "OFFLINE"
    assert drift_seconds_between(seen, seen + timedelta(minutes=6)) == 360
    assert drift_seconds_between(None, seen) is None


def test_the_installer_keeps_the_token_out_of_the_unit() -> None:
    unit = systemd_unit(
        terminal_host="10.0.0.8",
        terminal_port=4370,
        comm_key=0,
        ingest_url="https://apms.example/api/v1/punches/ingest",
        device_id="gate-1",
        buffer_path="/var/lib/apms/edge-punches.sqlite",
        python_bin="/usr/bin/python3",
    )
    assert "EnvironmentFile=/etc/apms-edge.env" in unit
    assert "APMS_EDGE_TOKEN" not in unit
    assert "--terminal-host 10.0.0.8" in unit
    assert heartbeat_url("https://apms.example/api/v1/punches/ingest") == (
        "https://apms.example/api/v1/devices/heartbeat"
    )


def test_utc_punch_formats_in_ist() -> None:
    utc_punch = datetime(2026, 12, 16, 3, 43, tzinfo=UTC)  # 09:13 IST
    cards = classify_live_board(
        [_person()],
        [WorkShift("e1", TODAY, START)],
        [PunchMark("e1", utc_punch, "IN")],
        [],
        set(),
        NOW,
        TODAY,
    )
    in_card = next(c for c in cards if c.bucket == "IN")
    assert in_card.detail == "Last punch 09:13 IN"
    late_card = next(c for c in cards if c.bucket == "LATE")
    assert "09:13" in late_card.detail
