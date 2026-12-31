"""Limits how much of the paid AI credit people without a sign-in can use."""

import time
from collections import Counter

from app.core.config import get_settings


class VisitorLimitError(Exception):
    """A visitor has written too much for now."""


class MessageTooLongError(VisitorLimitError):
    """This message is longer than a visitor may write."""


class VisitorLimits:
    """Counts the messages of each visitor, and of all visitors together.

    The numbers are kept only in this program's memory, so a restart sets them to 0.
    """

    def __init__(self) -> None:
        """Start without any messages."""
        self.hour = 0
        self.day = 0
        self.messages_this_hour: Counter[str] = Counter()
        self.messages_today = 0

    def count_message(self, address: str, text: str) -> None:
        """Count a message, or refuse it before it costs anything.

        Args:
            address: The visitor's network address.
            text: The message.

        Raises:
            MessageTooLongError: If the message is too long.
            VisitorLimitError: If a limit is reached. The text says which one.
        """
        settings = get_settings()
        self.start_new_periods()
        if len(text) > settings.visitor_question_length:
            raise MessageTooLongError(
                "Without signing in, a message can have up to "
                f"{settings.visitor_question_length} characters."
            )
        if self.messages_this_hour[address] >= settings.visitor_questions_per_hour:
            raise VisitorLimitError(
                "You have reached the limit for questions without signing in. "
                "Sign in, or try again in an hour."
            )
        if self.messages_today >= settings.visitor_questions_per_day:
            raise VisitorLimitError(
                "Today's questions without signing in are used up. "
                "Sign in, or try again tomorrow."
            )
        self.messages_this_hour[address] += 1
        self.messages_today += 1

    def start_new_periods(self) -> None:
        """Forget the numbers of the last hour and day."""
        hour = int(time.time()) // 3600
        if hour != self.hour:
            self.hour = hour
            self.messages_this_hour.clear()
        if hour // 24 != self.day:
            self.day = hour // 24
            self.messages_today = 0


visitor_limits = VisitorLimits()
