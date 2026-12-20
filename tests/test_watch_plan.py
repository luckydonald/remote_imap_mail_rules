"""Which folders are live and which are scheduled."""

from remote_imap_mail_rules.watch_plan import AUTO_LIVE_FOLDERS, FolderPlan, Reason, WatchMode, plan_watch


def folders(count: int) -> list[str]:
    return ["INBOX", *(f"Lists/{number:02}" for number in range(1, count))]
# end def


def live(plans: list[FolderPlan]) -> list[str]:
    return [plan.folder for plan in plans if plan.live]
# end def


def test_auto_keeps_few_folders_live() -> None:
    plans = plan_watch(folders(AUTO_LIVE_FOLDERS), WatchMode.auto, {}, live_max=11)
    assert live(plans) == folders(10)
    assert {plan.reason for plan in plans} == {Reason.few_folders}
# end def


def test_auto_with_many_folders_keeps_only_the_inbox_live() -> None:
    plans = plan_watch(folders(11), WatchMode.auto, {}, live_max=11)
    assert live(plans) == ["INBOX"]
    assert [plan.reason for plan in plans[:2]] == [Reason.inbox, Reason.many_folders]
# end def


def test_main_setting_live_and_scheduled() -> None:
    assert live(plan_watch(folders(11), WatchMode.live, {}, live_max=20)) == folders(11)
    assert live(plan_watch(folders(3), WatchMode.scheduled, {}, live_max=20)) == ["INBOX"]
# end def


def test_folder_settings_win_over_the_main_setting() -> None:
    overrides = {"INBOX": WatchMode.scheduled, "Lists/05": WatchMode.live}
    plans = plan_watch(folders(11), WatchMode.auto, overrides, live_max=11)
    assert live(plans) == ["Lists/05"]
    assert {plan.reason for plan in plans if plan.folder in overrides} == {Reason.folder_setting}
# end def


def test_the_limit_takes_the_inbox_then_forced_folders_then_the_rest_by_name() -> None:
    plans = plan_watch(folders(5), WatchMode.live, {"Lists/04": WatchMode.live}, live_max=3)
    assert live(plans) == ["INBOX", "Lists/04", "Lists/01"]
    assert [(plan.folder, plan.reason) for plan in plans if not plan.live] == [("Lists/02", Reason.over_limit), ("Lists/03", Reason.over_limit)]
# end def


def test_no_folder_is_live_without_idle() -> None:
    plans = plan_watch(folders(3), WatchMode.live, {}, live_max=11, idle=False)
    assert live(plans) == []
    assert {plan.reason for plan in plans} == {Reason.no_idle}
# end def
