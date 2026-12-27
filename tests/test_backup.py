"""자동 백업, 내보내기, 가져오기."""

import os
from datetime import datetime, timedelta

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from dday_alarm import storage
from dday_alarm.app import AppController
from dday_alarm.models import AppData, DisplayMode, Project, Settings
from dday_alarm.ui import theme
from dday_alarm.ui.backup_dialog import BackupDialog
from dday_alarm.ui.edge_widget import EdgeWidget


def data_named(*names: str, **settings) -> AppData:
    values = {"default_notify_offsets_hours": [], **settings}
    return AppData(
        settings=Settings(**values),
        projects=[Project(name=name, color="#4F7CFF") for name in names],
    )


def names_in(path) -> list[str]:
    return [project.name for project in storage.read_export(path).projects]


def backup_names(prefix: str = storage.DAILY_BACKUP_PREFIX) -> list[str]:
    return sorted(path.name for path in storage.backup_dir().glob(f"{prefix}*"))


@pytest.fixture
def clock(monkeypatch):
    class Clock(datetime):
        current = datetime(2026, 12, 22, 9, 0)

        @classmethod
        def now(cls, tz=None):
            return cls.current

    monkeypatch.setattr(storage, "datetime", Clock)
    return Clock


# --- 자동 백업


def test_first_save_has_nothing_to_back_up():
    storage.save(data_named("가"))

    assert not storage.backup_dir().exists()


def test_daily_backup_keeps_state_before_first_change_of_the_day(clock):
    storage.save(data_named("어제"))
    storage.save(data_named("오늘 1"))
    storage.save(data_named("오늘 2"))

    assert backup_names() == ["data-20261222.json"]
    assert names_in(storage.backup_dir() / "data-20261222.json") == ["어제"]


def test_new_backup_after_midnight(clock):
    clock.current = datetime(2026, 12, 22, 23, 59, 59)
    storage.save(data_named("1"))
    storage.save(data_named("2"))
    clock.current = datetime(2026, 12, 23, 0, 0)
    storage.save(data_named("3"))

    assert backup_names() == ["data-20261222.json", "data-20261223.json"]
    assert names_in(storage.backup_dir() / "data-20261223.json") == ["2"]


def test_only_recent_backups_are_kept_and_other_files_are_untouched(clock):
    storage.save(data_named("0"))
    storage.backup_dir().mkdir()
    for name in ("data-내가 만든 것.json", "메모.txt", "before-import-20200101-000000.json"):
        (storage.backup_dir() / name).write_text("x", encoding="utf-8")
    for day in range(storage.BACKUP_KEEP + 3):
        clock.current = datetime(2026, 12, 25) + timedelta(days=day)
        storage.save(data_named(str(day)))

    dated = [name for name in backup_names() if name[5].isdigit()]
    assert len(dated) == storage.BACKUP_KEEP
    assert (dated[0], dated[-1]) == ("data-20261228.json", "data-20270106.json")
    assert (storage.backup_dir() / "data-내가 만든 것.json").exists()
    assert (storage.backup_dir() / "메모.txt").exists()
    assert (storage.backup_dir() / "before-import-20200101-000000.json").exists()


def test_backup_failure_does_not_block_saving():
    storage.save(data_named("이전"))
    storage.backup_dir().write_text("폴더 자리에 파일이 있음", encoding="utf-8")

    storage.save(data_named("새 내용"))

    assert names_in(storage.data_path()) == ["새 내용"]


def test_interrupted_backup_is_not_left_as_valid_file(monkeypatch):
    storage.save(data_named("이전"))
    real_replace = os.replace

    def fail_for_backup(source, target):
        if storage.BACKUP_DIR_NAME in str(target):
            raise PermissionError("거부")
        real_replace(source, target)

    monkeypatch.setattr(storage.os, "replace", fail_for_backup)
    storage.save(data_named("새 내용"))

    assert list(storage.backup_dir().iterdir()) == []
    assert names_in(storage.data_path()) == ["새 내용"]


# --- 내보내기, 가져오기 파일


def test_export_and_read_round_trip(tmp_path):
    data = data_named("가", "나", opacity=0.6)
    target = tmp_path / "내보내기.json"

    storage.export_data(data, target)

    assert storage.read_export(target) == data
    assert not storage.data_path().exists()
    assert list(tmp_path.glob("*.tmp")) == []


def test_read_export_migrates_old_schema(tmp_path):
    source = tmp_path / "old.json"
    source.write_text('{"schema_version": 1, "settings": {}, "projects": []}', encoding="utf-8")

    assert storage.read_export(source).settings.show_all_projects is False


@pytest.mark.parametrize(
    "content",
    [b"", b"{", b"[]", b"{}", b'{"schema_version": 999}', b"\xff\xfe\x00", b'{"a": 1}'],
)
def test_invalid_file_is_rejected_and_left_alone(tmp_path, content):
    source = tmp_path / "bad.json"
    source.write_bytes(content)

    with pytest.raises(storage.InvalidDataError):
        storage.read_export(source)

    assert source.read_bytes() == content


def test_import_backups_are_limited(clock):
    for minute in range(storage.BACKUP_KEEP + 2):
        clock.current = datetime(2026, 12, 22, 9, minute)
        last = storage.backup_before_import(data_named(str(minute)))

    assert len(backup_names(storage.IMPORT_BACKUP_PREFIX)) == storage.BACKUP_KEEP
    assert names_in(last) == [str(storage.BACKUP_KEEP + 1)]


# --- 앱 동작


@pytest.fixture
def messages(monkeypatch):
    shown = []
    for kind in ("information", "warning"):
        monkeypatch.setattr(
            QMessageBox, kind, lambda _parent, _title, text, kind=kind: shown.append((kind, text))
        )
    return shown


@pytest.fixture
def controller(qapp):
    controller = AppController(data_named("지금"))
    controller.start()
    yield controller
    controller.refresh_timer.stop()
    controller.fullscreen_timer.stop()
    controller.memo_save_timer.stop()
    controller.tray.hide()
    controller.shell.collapse()
    controller.overlay.deleteLater()


@pytest.fixture
def import_file(tmp_path, controller, monkeypatch):
    """가져올 파일을 만들고, 창에서 그 파일을 고르고 확인한 것으로 한다."""
    path = tmp_path / "import.json"

    def make(data: AppData, confirm: bool = True):
        storage.export_data(data, path)
        monkeypatch.setattr(controller, "_choose_import_path", lambda: path)
        monkeypatch.setattr(controller, "_confirm_import", lambda *_args: confirm)
        return path

    return make


def test_export_writes_chosen_file(controller, messages, monkeypatch, tmp_path):
    target = tmp_path / "out.json"
    monkeypatch.setattr(controller, "_choose_export_path", lambda: target)

    controller.export_data()

    assert names_in(target) == ["지금"]
    assert messages[0][0] == "information"


def test_export_failure_is_reported(controller, messages, monkeypatch, tmp_path):
    monkeypatch.setattr(controller, "_choose_export_path", lambda: tmp_path / "없음" / "out.json")

    controller.export_data()

    assert messages[0][0] == "warning"


def test_import_replaces_data_and_applies_settings(controller, messages, import_file):
    project_id = controller._data.projects[0].id
    controller.set_memo(project_id, "아직 저장하지 않은 메모")
    import_file(
        data_named(
            "가",
            "나",
            display_mode=DisplayMode.EDGE,
            always_on_top=False,
            dday_show_minutes=True,
            hide_on_fullscreen=False,
        )
    )

    controller.import_data()

    assert [p.name for p in storage.load().data.projects] == ["가", "나"]
    assert [p.name for p in controller._data.projects] == ["가", "나"]
    assert isinstance(controller.overlay, EdgeWidget)
    assert controller.edge_mode_action.isChecked()
    assert not controller.always_on_top_action.isChecked()
    assert controller.dday_minutes_action.isChecked()
    assert not controller.fullscreen_timer.isActive()
    assert not controller.memo_save_timer.isActive()
    (backup,) = storage.backup_dir().glob("before-import-*.json")
    assert storage.read_export(backup).projects[0].memo == "아직 저장하지 않은 메모"


def test_import_closes_open_panel_of_replaced_project(controller, messages, import_file):
    controller.open_detail(controller._data.projects[0].id)
    import_file(data_named("가"))

    controller.import_data()

    assert controller.shell.panel is None


def test_cancelled_import_changes_nothing(controller, messages, import_file):
    import_file(data_named("가"), confirm=False)

    controller.import_data()

    assert [p.name for p in controller._data.projects] == ["지금"]
    assert not storage.backup_dir().exists()


def test_invalid_import_changes_nothing(controller, messages, monkeypatch, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    monkeypatch.setattr(controller, "_choose_import_path", lambda: bad)

    controller.import_data()

    assert [p.name for p in controller._data.projects] == ["지금"]
    assert messages == [("warning", theme.TEXT_IMPORT_INVALID.format(path=bad))]


@pytest.mark.parametrize("step", ["backup_before_import", "save"])
def test_failed_import_keeps_current_data(controller, messages, import_file, monkeypatch, step):
    import_file(data_named("가"))

    def fail(_data):
        raise PermissionError("거부")

    monkeypatch.setattr(storage, step, fail)
    controller.import_data()

    assert [p.name for p in controller._data.projects] == ["지금"]
    assert messages[0][0] == "warning"


def test_import_is_blocked_while_project_dialog_is_open(controller, messages, import_file):
    import_file(data_named("가"))

    def step() -> None:
        controller.import_data()
        controller._project_dialog.reject()

    QTimer.singleShot(0, step)
    controller.open_new_project()

    assert [p.name for p in controller._data.projects] == ["지금"]
    assert messages == [("warning", theme.TEXT_IMPORT_BUSY)]


def test_settings_buttons_work_and_import_closes_settings(controller, messages, import_file):
    import_file(data_named("가"))
    closed = []

    def step() -> None:
        dialog = controller._settings_dialog
        dialog.import_button.click()
        closed.append(not dialog.isVisible())
        dialog.accept()

    QTimer.singleShot(0, step)
    controller.open_settings()

    assert closed == [True]
    assert [p.name for p in controller._data.projects] == ["가"]


def test_import_confirmation_defaults_to_cancel(controller, tmp_path):
    seen = []

    def step() -> None:
        box = next(w for w in QApplication.topLevelWidgets() if isinstance(w, QMessageBox))
        seen.append((box.defaultButton().text(), box.text()))
        box.defaultButton().click()

    QTimer.singleShot(0, step)
    confirmed = controller._confirm_import(tmp_path / "x.json", data_named("가", "나"))

    assert confirmed is False
    assert seen[0][0] == theme.TEXT_CANCEL
    assert "1개 → 바꾼 뒤 2개" in seen[0][1]


# --- 백업 목록에서 되돌리기


def test_backups_are_listed_newest_first_without_broken_files(clock):
    clock.current = datetime(2026, 12, 21, 9, 0)
    storage.save(data_named("하나"))
    storage.save(data_named("하나", "둘"))
    daily = storage.backup_dir() / "data-20261221.json"
    os.utime(daily, (1_000_000_000, 1_000_000_000))
    imported = storage.backup_before_import(data_named("가", "나", "다"))
    (storage.backup_dir() / "data-20261220.json").write_text("{", encoding="utf-8")
    (storage.backup_dir() / "직접 넣은 파일.json").write_text("{}", encoding="utf-8")

    backups = storage.list_backups()

    assert [(b.path, b.project_count) for b in backups] == [(imported, 3), (daily, 1)]


def test_no_backup_folder_means_empty_list():
    assert storage.list_backups() == []


def choose_first_backup(controller) -> None:
    def step() -> None:
        dialog = next(w for w in QApplication.topLevelWidgets() if isinstance(w, BackupDialog))
        if dialog.restore_buttons:
            dialog.restore_buttons[0].click()
        else:
            dialog.close_button.click()

    QTimer.singleShot(0, step)
    controller.open_backups()


def test_roll_back_replaces_data_and_keeps_current_state(controller, messages, monkeypatch):
    storage.backup_before_claude(data_named("예전"))
    monkeypatch.setattr(controller, "_confirm_import", lambda *_args: True)

    choose_first_backup(controller)

    assert [p.name for p in storage.load().data.projects] == ["예전"]
    (kept,) = storage.backup_dir().glob("before-import-*.json")
    assert names_in(kept) == ["지금"]


def test_roll_back_can_be_cancelled(controller, messages, monkeypatch):
    storage.backup_before_claude(data_named("예전"))
    monkeypatch.setattr(controller, "_confirm_import", lambda *_args: False)

    choose_first_backup(controller)

    assert [p.name for p in controller._data.projects] == ["지금"]


def test_empty_backup_list_can_be_closed(controller, messages):
    choose_first_backup(controller)

    assert [p.name for p in controller._data.projects] == ["지금"]
