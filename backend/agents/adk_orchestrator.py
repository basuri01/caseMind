"""Google ADK orchestrator (ORCHESTRATOR=adk). Imported only in that mode.

What ADK does here: it sequences CaseMind's stages. Each stage is a custom ADK agent (`CaseMindStage`, a BaseAgent
subclass) that calls the existing stage function from agents/orchestrator.py, unchanged. The agents are nodes of an
ADK `Workflow` graph, ADK 2.x's deterministic graph engine (it supersedes the deprecated SequentialAgent and
ParallelAgent):

    START -> (extract_<file>, extract_<file>, ...) -> all_files_extracted (JoinNode)
          -> entities -> timeline -> correlation -> verification

The extract agents fan out in parallel, at most GEMINI_CONCURRENCY at a time (Workflow.max_concurrency); the join
waits for every file before the entity stage. The graph is run by an ADK Runner with an in-memory session.

What ADK does not do here: there are no LlmAgents, no tools and no model-driven routing, so ADK makes no Gemini
calls. Every Gemini call still goes through gemini_client (cache, retries, rate-limit status, usage counter), from
inside the same stage functions the Python orchestrator calls. Status rows, error handling and officer-decision
carry-over are those functions' job, so results are the same in both modes.
"""
from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncGenerator, Callable
from functools import partial

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.version import __version__ as ADK_VERSION
from google.adk.workflow import START, JoinNode, Workflow
from google.genai import types

from agents import orchestrator
from config import settings
from gemini_client import GeminiClient

APP_NAME = "casemind"
USER_ID = "casemind-pipeline"
JOIN_NAME = "all_files_extracted"


def describe() -> str:
    return (f"Google ADK {ADK_VERSION}: Workflow graph of custom agents (extract per file in parallel, "
            "then entities -> timeline -> correlation -> verification); no LLM agents, no model routing")


class CaseMindStage(BaseAgent):
    """A custom ADK agent wrapping one existing CaseMind stage function. It calls no model itself; the step runs in a
    worker thread (the stage functions are blocking: database, files, Gemini with backoff)."""

    step: Callable[[], None]

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        await asyncio.to_thread(self.step)
        yield Event(author=self.name)


def extract_agent_name(file_id: str) -> str:
    return f"extract_{file_id}"  # file ids are 32 hex chars, so this is a valid, unique agent name


def build_workflow(req: orchestrator.RunRequest, client: GeminiClient, file_ids: list[str]) -> Workflow:
    extract = tuple(
        CaseMindStage(name=extract_agent_name(fid), description="Extract events and entities from one evidence file",
                      step=partial(orchestrator._process_file, req, fid, client))
        for fid in file_ids)
    post = [CaseMindStage(name=name, description=f"CaseMind {name} stage", step=step)
            for name, step in orchestrator.post_stage_steps(req, client)]
    chain = (START, extract, JoinNode(name=JOIN_NAME), *post) if extract else (START, *post)
    return Workflow(name="casemind_pipeline", description="CaseMind analysis pipeline", edges=[chain],
                    max_concurrency=max(1, settings.gemini_concurrency))


def run_stages(req: orchestrator.RunRequest, client: GeminiClient, file_ids: list[str]) -> list[str]:
    """Run the pipeline graph to completion. Returns the agent names in the order they finished.
    An exception from a stage (the stage functions record their own errors, so only a crash) propagates."""
    workflow = build_workflow(req, client, file_ids)
    runner = Runner(node=workflow, app_name=APP_NAME, session_service=InMemorySessionService(),
                    auto_create_session=True)
    stage_names = {extract_agent_name(f) for f in file_ids} | set(orchestrator.POST_STAGES)
    finished: list[str] = []

    async def go() -> None:
        message = types.Content(role="user", parts=[types.Part(text=f"Run pipeline {req.run_id}")])
        async for event in runner.run_async(user_id=USER_ID, session_id=req.run_id, new_message=message):
            if event.author in stage_names:
                finished.append(event.author)

    _run_coroutine(go())
    return finished


def _run_coroutine(coro) -> None:
    """asyncio.run, also when the calling thread already has a running event loop (then in a helper thread)."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(coro)
        return
    errors: list[BaseException] = []

    def target() -> None:
        try:
            asyncio.run(coro)
        except BaseException as e:  # re-raised in the caller's thread
            errors.append(e)

    t = threading.Thread(target=target, name="adk-pipeline")
    t.start()
    t.join()
    if errors:
        raise errors[0]
