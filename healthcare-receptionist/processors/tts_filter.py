"""Strip markup and normalize spacing before text reaches TTS."""

import re

from pipecat.frames.frames import AggregatedTextFrame, Frame, TextFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

_FUNCTION_TAG = re.compile(
    r"<function[^>]*>.*?</function>",
    re.IGNORECASE | re.DOTALL,
)
_FUNCTION_OPEN = re.compile(r"<function[^>]*>.*", re.IGNORECASE | re.DOTALL)
_SSML_TAG = re.compile(r"<[^>]+/>|<[^>]+>.*?</[^>]+>", re.IGNORECASE | re.DOTALL)
_JSON_TOOL = re.compile(r'^\s*\{["\']?\w+["\']?\s*:\s*.*\}\s*$', re.DOTALL)


def normalize_spoken_spacing(text: str) -> str:
    cleaned = re.sub(r"([.!?])([A-Za-z])", r"\1 \2", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _clean_spoken_text(text: str) -> str:
    cleaned = _FUNCTION_TAG.sub("", text)
    cleaned = _FUNCTION_OPEN.sub("", cleaned)
    cleaned = _SSML_TAG.sub("", cleaned)
    cleaned = normalize_spoken_spacing(cleaned)
    if _JSON_TOOL.match(cleaned):
        return ""
    return cleaned


class SpokenTextFilter(FrameProcessor):
    """Remove leaked markup and normalize spacing before TTS."""

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TextFrame) and frame.text:
            cleaned = _clean_spoken_text(frame.text)
            if not cleaned:
                return
            if cleaned != frame.text:
                if isinstance(frame, AggregatedTextFrame):
                    frame = AggregatedTextFrame(
                        text=cleaned,
                        aggregated_by=frame.aggregated_by,
                        context_id=frame.context_id,
                    )
                else:
                    frame = TextFrame(cleaned)
        await self.push_frame(frame, direction)
