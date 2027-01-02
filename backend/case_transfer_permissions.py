def can_edit_transfer_report(report, user, is_admin: bool, sender_suspended: bool = False) -> bool:
    return report.from_user_id == user.user_id or (
        is_admin and (sender_suspended or report.initiated_by_user_id == user.user_id)
    )


def can_submit_transfer_report(report, user, is_admin: bool, sender_suspended: bool = False) -> bool:
    """Only the sender submits; an administrator stands in when the sender's account is suspended."""
    if is_admin:
        return sender_suspended
    return report.from_user_id == user.user_id
