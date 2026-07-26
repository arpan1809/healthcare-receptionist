#
# AI Healthcare Receptionist — Pipecat voice agent
#
# Run locally (browser/WebRTC — no extra accounts needed):
#   python bot.py --transport webrtc
#
# Run with real phone calls (Twilio):
#   python bot.py --transport twilio
#

import os

from dotenv import load_dotenv
from loguru import logger

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.adapters.schemas.tools_schema import ToolsSchema
from pipecat.frames.frames import LLMRunFrame, TranscriptionFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.runner.types import RunnerArguments, WebSocketRunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.services.cartesia.tts import CartesiaTTSService, GenerationConfig
from pipecat.services.groq.llm import GroqLLMService
from pipecat.services.groq.stt import GroqSTTService
from pipecat.services.tts_service import TextAggregationMode
from pipecat.processors.aggregators.llm_text_processor import LLMTextProcessor
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams

from config import settings
from db.local_db import init_db, seed_slots
from db.supabase_client import log_call
from processors.text_aggregators import SpacedSentenceAggregator
from processors.tts_filter import SpokenTextFilter
from state_machine import CallSession
from tools.handlers import create_tools, on_user_turn

load_dotenv(override=True)


class TranscriptTracker(FrameProcessor):
    """Capture user transcriptions to drive the call state machine."""

    def __init__(self, session: CallSession, context_holder: list):
        super().__init__()
        self._session = session
        self._context_holder = context_holder

    async def process_frame(self, frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if isinstance(frame, TranscriptionFrame) and frame.text:
            on_user_turn(self._session, frame.text, self._context_holder)
        await self.push_frame(frame, direction)


transport_params = {
    "webrtc": lambda: TransportParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
    ),
    "twilio": lambda: FastAPIWebsocketParams(
        audio_in_enabled=True,
        audio_out_enabled=True,
    ),
}


def _build_stt():
    if settings.USE_GROQ_STT:
        logger.info("Using Groq STT (free tier)")
        return GroqSTTService(api_key=settings.GROQ_API_KEY)
    logger.info("Using Deepgram STT")
    from pipecat.services.deepgram.stt import DeepgramSTTService
    return DeepgramSTTService(api_key=settings.DEEPGRAM_API_KEY)


async def run_bot(transport, runner_args: RunnerArguments):
    missing = settings.validate_for_voice()
    if missing:
        raise RuntimeError(f"Missing required API keys: {', '.join(missing)}")

    init_db()
    seeded = seed_slots()
    if seeded:
        logger.info(f"Seeded {seeded} appointment slots into local SQLite DB")

    call_sid = "dev"
    if isinstance(runner_args, WebSocketRunnerArguments) and runner_args.body:
        call_sid = runner_args.body.get("call_id", "dev")

    session = CallSession()
    session.call_sid = call_sid

    context_holder: list = []
    llm_holder: list = []
    tool_handlers = create_tools(session, context_holder, llm_holder=llm_holder, call_sid=call_sid)
    tools = ToolsSchema(standard_tools=tool_handlers)
    context = LLMContext(tools=tools)
    context_holder.insert(0, context)

    refresh = context_holder[1] if len(context_holder) > 1 else None
    if callable(refresh):
        refresh()

    stt = _build_stt()
    tts = CartesiaTTSService(
        api_key=settings.CARTESIA_API_KEY,
        settings=CartesiaTTSService.Settings(
            voice=settings.CARTESIA_VOICE_ID,
            generation_config=GenerationConfig(speed=0.92),
        ),
        text_aggregation_mode=TextAggregationMode.SENTENCE,
    )
    llm = GroqLLMService(
        api_key=settings.GROQ_API_KEY,
        settings=GroqLLMService.Settings(
            model=settings.LLM_MODEL,
            system_instruction=session.system_prompt_for_state(),
        ),
    )
    llm_holder.append(llm)
    for tool_handler in tool_handlers:
        llm.register_direct_function(tool_handler)

    tracker = TranscriptTracker(session, context_holder)
    llm_text = LLMTextProcessor(text_aggregator=SpacedSentenceAggregator())
    spoken_filter = SpokenTextFilter()

    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()),
    )

    is_twilio = isinstance(runner_args, WebSocketRunnerArguments)
    task = PipelineTask(
        Pipeline(
            [
                transport.input(),
                stt,
                tracker,
                user_aggregator,
                llm,
                llm_text,
                spoken_filter,
                tts,
                transport.output(),
                assistant_aggregator,
            ]
        ),
        params=PipelineParams(
            audio_in_sample_rate=8000 if is_twilio else 16000,
            audio_out_sample_rate=8000 if is_twilio else 16000,
            enable_metrics=True,
            enable_usage_metrics=True,
        ),
        idle_timeout_secs=runner_args.pipeline_idle_timeout_secs,
    )

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info("Caller connected")
        await task.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Caller disconnected")
        log_call(
            call_sid,
            session.transcript,
            session.state.value,
            session.intent.value if session.intent else None,
        )
        await task.cancel()

    runner = PipelineRunner(handle_sigint=runner_args.handle_sigint)
    await runner.run(task)


async def bot(runner_args: RunnerArguments):
    transport = await create_transport(runner_args, transport_params)
    await run_bot(transport, runner_args)


if __name__ == "__main__":
    from pipecat.runner.run import main

    main()
