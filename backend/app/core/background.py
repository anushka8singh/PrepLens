"""Shared by all work that runs in the background after a request."""

from datetime import timedelta

# A server restart stops background work without a trace, so work that takes
# longer than this counts as failed.
STUCK_AFTER = timedelta(minutes=10)

# These are shown to the user.
STUCK_MESSAGE = "This took too long. Please try again."
LIMIT_MESSAGE = "The AI limit is reached. Please try again in a while."
