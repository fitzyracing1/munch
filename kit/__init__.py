"""Shared Optimus-class chassis used by every specialist robot."""

from .chassis import EchoChassis
from .voice import speak_pcm, Voice

__all__ = ["EchoChassis", "speak_pcm", "Voice"]
