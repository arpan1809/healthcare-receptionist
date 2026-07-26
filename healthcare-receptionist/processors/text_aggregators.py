"""Text aggregators for LLM output before TTS."""

from pipecat.utils.text.simple_text_aggregator import SimpleTextAggregator


class SpacedSentenceAggregator(SimpleTextAggregator):
    """Insert spaces between streamed LLM tokens when the model omits them."""

    async def aggregate(self, text: str):
        if (
            self._text
            and text
            and not text[0].isspace()
            and self._text[-1].isalnum()
            and text[0].isalnum()
        ):
            text = " " + text
        async for aggregation in super().aggregate(text):
            yield aggregation
