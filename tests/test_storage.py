import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from dday_alarm import storage
from dday_alarm.models import (
    AppData,
    Category,
    DisplayMode,
    Milestone,
    MilestoneKind,
    ProgressMode,
    Project,
    ProjectStatus,
    Resource,
    ResourceType,
    Settings,
)

KST = timezone(timedelta(hours=9))


def sample_data() -> AppData:
    return AppData(
        settings=Settings(
            max_visible=5,
            opacity=0.8,
            display_mode=DisplayMode.EDGE,
            position={"screen": "DISPLAY1", "x": 10, "y": 20},
        ),
        projects=[
            Project(
                name="삼성전자 DS 하반기",
                color="#4F7CFF",
                category=Category.JOB,
                status=ProjectStatus.ACTIVE,
                pinned=True,
                progress_mode=ProgressMode.TIME,
                created_at=datetime(2026, 11, 4, 14, 20, tzinfo=KST),
                milestones=[
                    Milestone(
                        kind=MilestoneKind.START,
                        title="서류 마감",
                        due=datetime(2026, 11, 20, 17, 0, tzinfo=KST),
                        done=True,
                        done_at=datetime(2026, 11, 19, 9, 0, tzinfo=KST),
                        note="자소서 3번 문항 확인",
                    )
                ],
                resources=[
                    Resource(type=ResourceType.FOLDER, label="자소서", target="C:\\Users\\삼성DS"),
                    Resource(type=ResourceType.URL, label="공고", target="https://example.com"),
                ],
                memo="메모",
                notify_offsets_hours=[24],
                job={"company": "삼성전자", "position": "회로설계", "result": "pending"},
            ),
            Project(name="기한 없는 프로젝트", color="#2EB8A6"),
        ],
    )


def minimal_file(**overrides) -> dict:
    project = {
        "id": "p1",
        "name": "캡스톤",
        "color": "#4F7CFF",
        "created_at": "2026-11-04T14:20:00+09:00",
    }
    return {"schema_version": 1, "projects": [{**project, **overrides}]}


def write_data_file(text: str) -> Path:
    path = storage.data_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def corrupt_backups() -> list[Path]:
    return sorted(storage.data_dir().glob("data.corrupt-*.json"))


def test_data_dir_uses_env_override(isolated_data_dir):
    assert storage.data_dir() == isolated_data_dir
    assert storage.data_path() == isolated_data_dir / "data.json"


def test_data_dir_defaults_to_appdata(monkeypatch, tmp_path):
    monkeypatch.delenv(storage.DATA_DIR_ENV)
    monkeypatch.setenv("APPDATA", str(tmp_path))

    assert storage.data_dir() == tmp_path / "DdayAlarm"


def test_load_without_file_returns_empty_data_and_creates_nothing():
    result = storage.load()

    assert result.data == AppData()
    assert result.corrupt_backup is None
    assert not storage.data_dir().exists()


def test_save_then_load_round_trips_every_field():
    original = sample_data()

    storage.save(original)
    result = storage.load()

    assert result.data == original
    assert result.corrupt_backup is None


def test_saved_file_is_human_readable_json_with_schema_version():
    storage.save(sample_data())

    text = storage.data_path().read_text(encoding="utf-8")
    assert "삼성전자 DS 하반기" in text
    assert "\n  " in text

    raw = json.loads(text)
    assert list(raw)[0] == "schema_version"
    assert raw["schema_version"] == storage.SCHEMA_VERSION
    assert raw["settings"]["display_mode"] == "edge"
    assert raw["projects"][0]["milestones"][0]["due"] == "2026-11-20T17:00:00+09:00"
    assert raw["projects"][0]["completed_at"] is None


def test_first_save_has_no_backup_and_leaves_no_tmp():
    storage.save(AppData())

    names = {path.name for path in storage.data_dir().iterdir()}
    assert names == {"data.json"}


def test_save_keeps_previous_version_as_bak():
    storage.save(AppData(projects=[Project(name="이전", color="#000000")]))
    previous = storage.data_path().read_text(encoding="utf-8")

    storage.save(AppData(projects=[Project(name="최신", color="#000000")]))

    assert (storage.data_dir() / "data.json.bak").read_text(encoding="utf-8") == previous
    assert storage.load().data.projects[0].name == "최신"


def test_failed_replace_keeps_existing_file_and_removes_tmp(monkeypatch):
    storage.save(AppData(projects=[Project(name="기존", color="#000000")]))
    before = storage.data_path().read_text(encoding="utf-8")

    def fail_replace(src, dst):
        raise PermissionError("다른 프로그램이 파일을 사용 중")

    with monkeypatch.context() as patch:
        patch.setattr(storage.os, "replace", fail_replace)
        with pytest.raises(PermissionError):
            storage.save(AppData())

    assert storage.data_path().read_text(encoding="utf-8") == before
    assert not (storage.data_dir() / "data.json.tmp").exists()


@pytest.mark.parametrize("failures", [1, len(storage.REPLACE_RETRY_DELAYS_S)])
def test_save_retries_when_file_is_briefly_locked(monkeypatch, failures):
    storage.save(AppData())
    real_replace = os.replace
    slept = []
    attempts = []

    def locked_at_first(src, dst):
        attempts.append(dst)
        if len(attempts) <= failures:
            raise PermissionError("다른 프로그램이 파일을 사용 중")
        real_replace(src, dst)

    # 날짜별 백업도 같은 함수를 쓰므로 이미 만들어 둔 상태에서 센다.
    storage.save(AppData())
    monkeypatch.setattr(storage.time, "sleep", slept.append)
    monkeypatch.setattr(storage.os, "replace", locked_at_first)
    storage.save(AppData(projects=[Project(name="새것", color="#000000")]))

    assert [p.name for p in storage.load().data.projects] == ["새것"]
    assert attempts == [storage.data_path()] * (failures + 1)
    assert slept == list(storage.REPLACE_RETRY_DELAYS_S[:failures])
    assert not (storage.data_dir() / "data.json.tmp").exists()


def test_failed_write_keeps_existing_file_untouched(monkeypatch):
    storage.save(AppData(projects=[Project(name="기존", color="#000000")]))
    before = storage.data_path().read_text(encoding="utf-8")

    def fail_fsync(fd):
        raise OSError("디스크 가득 참")

    monkeypatch.setattr(storage.os, "fsync", fail_fsync)
    with pytest.raises(OSError):
        storage.save(AppData())

    assert storage.data_path().read_text(encoding="utf-8") == before
    assert not (storage.data_dir() / "data.json.tmp").exists()
    assert not (storage.data_dir() / "data.json.bak").exists()


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param("{ not json", id="invalid-json"),
        pytest.param("[]", id="not-an-object"),
        pytest.param("{}", id="no-schema-version"),
        pytest.param('{"schema_version": "1"}', id="schema-version-string"),
        pytest.param('{"schema_version": true}', id="schema-version-bool"),
        pytest.param('{"schema_version": 0}', id="schema-version-too-low"),
        pytest.param('{"schema_version": 999}', id="schema-version-newer"),
        pytest.param('{"schema_version": 1, "projects": {}}', id="projects-not-a-list"),
        pytest.param('{"schema_version": 1, "projects": [1]}', id="project-not-an-object"),
        pytest.param('{"schema_version": 1, "settings": []}', id="settings-not-an-object"),
        pytest.param('{"schema_version": 1, "settings": {"opacity": true}}', id="opacity-is-bool"),
        pytest.param(
            '{"schema_version": 1, "settings": {"default_notify_offsets_hours": ["a"]}}',
            id="notify-offset-not-int",
        ),
        pytest.param(
            '{"schema_version": 1, "settings": {"display_mode": "side"}}', id="unknown-display-mode"
        ),
    ],
)
def test_invalid_file_is_set_aside_and_app_starts_empty(text):
    path = write_data_file(text)

    result = storage.load()

    assert result.data == AppData()
    assert result.corrupt_backup == corrupt_backups()[0]
    assert result.corrupt_backup.read_text(encoding="utf-8") == text
    assert not path.exists()


@pytest.mark.parametrize(
    "overrides",
    [
        pytest.param({"name": 123}, id="name-wrong-type"),
        pytest.param({"status": "paused"}, id="unknown-status"),
        pytest.param({"pinned": "yes"}, id="pinned-wrong-type"),
        pytest.param({"created_at": "어제"}, id="bad-datetime"),
        pytest.param({"created_at": None}, id="created-at-null"),
        pytest.param({"milestones": [{"id": "m1"}]}, id="milestone-missing-fields"),
        pytest.param(
            {"milestones": [{"id": "m1", "kind": "goal", "title": "제출", "due": "내일"}]},
            id="milestone-bad-due",
        ),
        pytest.param({"resources": [{"id": "r1", "type": "app", "target": "x"}]}, id="bad-type"),
        pytest.param({"notify_offsets_hours": [True]}, id="notify-offset-bool"),
    ],
)
def test_invalid_project_field_is_treated_as_corrupt(overrides):
    write_data_file(json.dumps(minimal_file(**overrides)))

    result = storage.load()

    assert result.data == AppData()
    assert result.corrupt_backup is not None


def test_missing_required_project_field_is_treated_as_corrupt():
    raw = minimal_file()
    del raw["projects"][0]["name"]
    write_data_file(json.dumps(raw))

    assert storage.load().corrupt_backup is not None


def test_non_utf8_file_is_set_aside():
    path = storage.data_path()
    path.parent.mkdir(parents=True)
    path.write_bytes(b'{"schema_version": 1, "memo": "\xff\xfe"}')

    assert storage.load().corrupt_backup is not None
    assert not path.exists()


def test_repeated_corruption_does_not_overwrite_earlier_backup():
    write_data_file("첫 번째")
    storage.load()
    write_data_file("두 번째")
    storage.load()

    contents = {path.read_text(encoding="utf-8") for path in corrupt_backups()}
    assert contents == {"첫 번째", "두 번째"}


def test_save_after_corruption_does_not_touch_corrupt_backup():
    write_data_file("깨진 파일")
    backup = storage.load().corrupt_backup

    storage.save(AppData())

    assert backup.read_text(encoding="utf-8") == "깨진 파일"
    assert storage.load().corrupt_backup is None


def test_read_failure_keeps_file_and_is_not_treated_as_corrupt(monkeypatch):
    path = write_data_file(json.dumps({"schema_version": 1}))

    def fail_read(self, *args, **kwargs):
        raise PermissionError("읽기 거부")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", fail_read)
        with pytest.raises(PermissionError):
            storage.load()

    assert path.exists()
    assert corrupt_backups() == []


def test_missing_optional_fields_use_defaults():
    write_data_file(json.dumps(minimal_file()))

    data = storage.load().data

    assert data.settings == Settings()
    project = data.projects[0]
    assert project.category is Category.GENERAL
    assert project.status is ProjectStatus.ACTIVE
    assert project.pinned is False
    assert project.progress_mode is ProgressMode.STEPS
    assert project.milestones == []
    assert project.resources == []
    assert project.notify_offsets_hours is None


def test_utf8_bom_from_notepad_is_accepted():
    path = storage.data_path()
    path.parent.mkdir(parents=True)
    path.write_bytes(json.dumps(minimal_file()).encode("utf-8-sig"))

    result = storage.load()

    assert result.corrupt_backup is None
    assert result.data.projects[0].name == "캡스톤"


def test_datetime_without_offset_becomes_aware_local_time():
    write_data_file(json.dumps(minimal_file(created_at="2026-11-04T14:20:00")))

    created_at = storage.load().data.projects[0].created_at

    assert created_at.utcoffset() is not None
    assert created_at.replace(tzinfo=None) == datetime(2026, 11, 4, 14, 20)


def test_unknown_fields_are_preserved_at_every_level():
    raw = minimal_file(
        future_project=1,
        milestones=[
            {
                "id": "m1",
                "kind": "goal",
                "title": "제출",
                "due": "2026-11-20T17:00:00+09:00",
                "future_milestone": 2,
            }
        ],
        resources=[{"id": "r1", "type": "url", "target": "https://x", "future_resource": 3}],
    )
    raw["settings"] = {"future_setting": {"nested": [4]}}
    raw["future_top"] = "유지"
    write_data_file(json.dumps(raw))

    storage.save(storage.load().data)

    saved = json.loads(storage.data_path().read_text(encoding="utf-8"))
    assert saved["future_top"] == "유지"
    assert saved["settings"]["future_setting"] == {"nested": [4]}
    assert saved["projects"][0]["future_project"] == 1
    assert saved["projects"][0]["milestones"][0]["future_milestone"] == 2
    assert saved["projects"][0]["resources"][0]["future_resource"] == 3
    assert "extra" not in saved
    assert "extra" not in saved["projects"][0]


def test_migration_runs_in_order_up_to_current_version(monkeypatch):
    monkeypatch.setattr(storage, "SCHEMA_VERSION", 3)
    monkeypatch.setattr(
        storage,
        "MIGRATIONS",
        {
            1: lambda raw: {**raw, "future_top": ["v2"]},
            2: lambda raw: {**raw, "future_top": [*raw["future_top"], "v3"]},
        },
    )
    write_data_file(json.dumps({"schema_version": 1}))

    result = storage.load()

    assert result.corrupt_backup is None
    assert result.data.extra == {"future_top": ["v2", "v3"]}


def test_saving_after_migration_writes_current_version(monkeypatch):
    monkeypatch.setattr(storage, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(storage, "MIGRATIONS", {1: lambda raw: raw})
    write_data_file(json.dumps({"schema_version": 1}))

    storage.save(storage.load().data)

    saved = json.loads(storage.data_path().read_text(encoding="utf-8"))
    assert saved["schema_version"] == 2


def test_missing_migration_sets_file_aside(monkeypatch):
    monkeypatch.setattr(storage, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(storage, "MIGRATIONS", {})
    write_data_file(json.dumps({"schema_version": 1}))

    assert storage.load().corrupt_backup is not None


def test_v1_file_keeps_its_data_and_gains_display_settings():
    raw = minimal_file(memo="그대로")
    raw["settings"] = {"max_visible": 5}
    write_data_file(json.dumps(raw))

    result = storage.load()

    assert result.corrupt_backup is None
    assert result.data.settings.max_visible == 5
    assert result.data.settings.always_on_top is True
    assert result.data.settings.dday_show_minutes is False
    assert result.data.projects[0].memo == "그대로"


def test_v1_file_without_settings_gets_defaults():
    write_data_file(json.dumps(minimal_file()))

    assert storage.load().data.settings == Settings()


def test_v1_file_upgrades_to_current_on_next_save():
    write_data_file(json.dumps(minimal_file()))

    storage.save(storage.load().data)

    saved = json.loads(storage.data_path().read_text(encoding="utf-8"))
    assert saved["schema_version"] == storage.SCHEMA_VERSION
    assert saved["settings"]["always_on_top"] is True
    assert saved["settings"]["dday_show_minutes"] is False


def test_v2_file_gains_empty_notification_record():
    raw = {
        "schema_version": 2,
        "projects": [
            {
                "id": "p1",
                "name": "가",
                "color": "#000000",
                "created_at": "2026-11-04T14:20:00+09:00",
                "milestones": [
                    {
                        "id": "m1",
                        "kind": "goal",
                        "title": "제출",
                        "due": "2026-11-20T17:00:00+09:00",
                    }
                ],
            }
        ],
    }
    write_data_file(json.dumps(raw))

    result = storage.load()

    assert result.corrupt_backup is None
    assert result.data.projects[0].milestones[0].notified_hours == []


def test_notification_record_round_trips():
    milestone = Milestone(title="제출", due=datetime(2026, 11, 20, 17, 0, tzinfo=KST))
    milestone.notified_hours = [72, 24]
    storage.save(AppData(projects=[Project(name="가", color="#000000", milestones=[milestone])]))

    assert storage.load().data.projects[0].milestones[0].notified_hours == [72, 24]


@pytest.mark.parametrize("value", ["72", ["a"], [True], None])
def test_bad_notification_record_is_corrupt(value):
    milestone = {
        "id": "m1",
        "kind": "goal",
        "title": "제출",
        "due": "2026-11-20T17:00:00+09:00",
        "notified_hours": value,
    }
    write_data_file(json.dumps(minimal_file(milestones=[milestone])))

    assert storage.load().corrupt_backup is not None


@pytest.mark.parametrize(
    "projects", [{}, [1], [{"milestones": {}}], [{"milestones": [1]}]], ids=str
)
def test_malformed_v2_file_fails_cleanly_in_migration(projects):
    write_data_file(json.dumps({"schema_version": 2, "projects": projects}))

    assert storage.load().corrupt_backup is not None


def test_display_settings_round_trip():
    storage.save(AppData(settings=Settings(always_on_top=False, dday_show_minutes=True)))

    settings = storage.load().data.settings

    assert settings.always_on_top is False
    assert settings.dday_show_minutes is True


def test_v3_file_keeps_settings_and_starts_with_more_line():
    raw = {"schema_version": 3, "settings": {"max_visible": 6, "always_on_top": False}}
    write_data_file(json.dumps(raw))

    result = storage.load()

    assert result.corrupt_backup is None
    assert result.data.settings.show_all_projects is False
    assert result.data.settings.max_visible == 6
    assert result.data.settings.always_on_top is False


def test_show_all_projects_round_trips():
    storage.save(AppData(settings=Settings(show_all_projects=True, max_visible=4)))

    settings = storage.load().data.settings

    assert settings.show_all_projects is True
    assert settings.max_visible == 4


@pytest.mark.parametrize("field", ["always_on_top", "dday_show_minutes", "show_all_projects"])
def test_display_setting_with_wrong_type_is_corrupt(field):
    write_data_file(json.dumps({"schema_version": 2, "settings": {field: "yes"}}))

    assert storage.load().corrupt_backup is not None


def test_failing_migration_sets_file_aside(monkeypatch):
    def broken(raw):
        return raw["없는 필드"]

    monkeypatch.setattr(storage, "SCHEMA_VERSION", 2)
    monkeypatch.setattr(storage, "MIGRATIONS", {1: broken})
    write_data_file(json.dumps({"schema_version": 1}))

    assert storage.load().corrupt_backup is not None


def test_new_objects_get_distinct_ids_and_aware_created_at():
    first = Project(name="가", color="#000000")
    second = Project(name="나", color="#000000")

    assert first.id != second.id
    assert first.created_at.utcoffset() is not None
