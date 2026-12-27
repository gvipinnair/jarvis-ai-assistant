"""Central autonomy and risk policy for JARVIS actions."""
from __future__ import annotations

from enum import Enum


class ActionLevel(str, Enum):
    READ_ONLY = "read_only"
    ROUTINE = "routine"
    CONFIRM = "confirm"
    BLOCKED = "blocked"


class AutonomyPolicy:
    """Default-deny policy: automate low-risk work, confirm consequential actions."""

    LEVELS = {
        "google_search": ActionLevel.READ_ONLY,
        "recall_memory": ActionLevel.READ_ONLY,
        "list_reminders": ActionLevel.READ_ONLY,
        "get_due_reminders": ActionLevel.READ_ONLY,
        "git_status": ActionLevel.READ_ONLY,
        "gmail_list_important": ActionLevel.READ_ONLY,
        "gmail_read_message": ActionLevel.READ_ONLY,
        "read_project_file": ActionLevel.CONFIRM,
        "remember_fact": ActionLevel.ROUTINE,
        "forget_memory": ActionLevel.CONFIRM,
        "send_whatsapp_message": ActionLevel.CONFIRM,
        "list_project_files": ActionLevel.READ_ONLY,
        "search_project_code": ActionLevel.READ_ONLY,
        "get_recent_errors": ActionLevel.READ_ONLY,
        "edit_project_file": ActionLevel.CONFIRM,
        "create_project_file": ActionLevel.CONFIRM,
        "sleep_jarvis": ActionLevel.ROUTINE,
        "publish_changes": ActionLevel.CONFIRM,
        "play_youtube": ActionLevel.ROUTINE,
        "confirm_pending_action": ActionLevel.ROUTINE,
        "create_reminder": ActionLevel.ROUTINE,
        "complete_reminder": ActionLevel.ROUTINE,
        "open_app": ActionLevel.ROUTINE,
        "close_app": ActionLevel.ROUTINE,
        "window_control": ActionLevel.ROUTINE,
        "whatsapp_search": ActionLevel.ROUTINE,
        "open_url": ActionLevel.ROUTINE,
        "scroll_screen": ActionLevel.ROUTINE,
        "capture_screen": ActionLevel.ROUTINE,
        "list_accessible_controls": ActionLevel.ROUTINE,
        "click_accessible_control": ActionLevel.ROUTINE,
        "type_accessible_control": ActionLevel.ROUTINE,
        "click_screen": ActionLevel.ROUTINE,
        "type_text": ActionLevel.ROUTINE,
        "press_key": ActionLevel.ROUTINE,
        "hotkey": ActionLevel.ROUTINE,
        "git_fetch": ActionLevel.CONFIRM,
        "git_pull": ActionLevel.CONFIRM,
        "git_stage_files": ActionLevel.CONFIRM,
        "git_commit_staged": ActionLevel.CONFIRM,
        "git_push": ActionLevel.CONFIRM,
        "apply_code_patch": ActionLevel.CONFIRM,
        "rollback_code_changes": ActionLevel.CONFIRM,
        "run_project_checks": ActionLevel.CONFIRM,
        "send_message": ActionLevel.BLOCKED,
        "send_email": ActionLevel.BLOCKED,
        "delete_file": ActionLevel.BLOCKED,
        "make_purchase": ActionLevel.BLOCKED,
        "payment": ActionLevel.BLOCKED,
    }

    @classmethod
    def level_for(cls, action: str) -> ActionLevel:
        return cls.LEVELS.get(str(action), ActionLevel.BLOCKED)

    @classmethod
    def requires_confirmation(cls, action: str) -> bool:
        return cls.level_for(action) is ActionLevel.CONFIRM

    @classmethod
    def is_allowed(cls, action: str) -> bool:
        return cls.level_for(action) is not ActionLevel.BLOCKED
