"""Operator tool to check the AI coach's prompt against the live model:

    python -m app.coach_ai.cli try-turn --athlete ATHLETE_ID [--kind intake|chat]
        [--plan TRAINING_PLAN_ID] --message "…" [--message "…"] [--out FILE.md]

Runs one turn per --message for the athlete (a test athlete, never a real
person's account without their say), with the configured provider
(`AI_COACH_PROVIDER`), and writes what the model saw and did — sports in
the prompt, every tool call with its arguments and answer (the proposals
with their warnings), the replies — to FILE.md (default: stdout).

Nothing is kept: the whole run is one transaction rolled back at the end
(the session commits into savepoints), so no conversation, proposal, profile
answer, lift or usage row stays. The access gate and consent are skipped and
the monthly cap isn't charged, but the tokens are billed by the provider.
"""

import argparse
import asyncio
import json
import sys
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

import app.db.models  # noqa: F401 -- registers all models on Base.metadata
from app.athletes.models import Athlete
from app.coach_ai import context, providers, service
from app.coach_ai.models import AiMessage, ConversationKind
from app.db.session import engine


def _pretty(text: str | None) -> str:
    try:
        return json.dumps(json.loads(text or ""), indent=2, ensure_ascii=False)
    except ValueError:
        return text or ""


def _render(turns: list[tuple[str, list[AiMessage]]], sports: set[str], kind: str) -> str:
    lines = [
        f"# AI coach check — {kind}, {providers.current_provider()} / {providers.current_model()}",
        "",
        f"Sports in the prompt: {', '.join(sorted(sports))}",
    ]
    for number, (text, messages) in enumerate(turns, 1):
        lines += ["", f"## Turn {number}", "", f"**Athlete:** {text}", ""]
        for message in messages:
            if message.role == "user":
                continue
            if message.tool_calls:
                if message.content:
                    lines += [message.content, ""]
                for call in message.tool_calls:
                    function = call["function"]
                    lines += [f"### Tool call: {function['name']}", "", "```json", _pretty(function["arguments"]), "```", ""]
            elif message.role == "tool":
                lines += [f"Answer of {message.name}:", "", "```json", _pretty(message.content)[:4000], "```", ""]
            elif message.content:
                lines += ["**Coach:**", "", message.content, ""]
    return "\n".join(lines) + "\n"


async def _try_turn(args: argparse.Namespace) -> int:
    if not providers.ai_coach_available():
        print(f"No API key for {providers.current_provider()}: set it in the environment.", file=sys.stderr)
        return 1
    client = providers.build_llm_client()
    kind = ConversationKind(args.kind)
    turns: list[tuple[str, list[AiMessage]]] = []
    async with engine.connect() as connection:
        outer = await connection.begin()
        db = AsyncSession(bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint")
        try:
            athlete = await db.get(Athlete, args.athlete)
            if athlete is None:
                print("No such athlete.", file=sys.stderr)
                return 1
            service.check_cap = _no_cap  # an operator check isn't the athlete's usage
            sports = context.prompt_sports(await context.build_brief(db, athlete, locale="fr"))
            conversation = await service.start_conversation(db, athlete, kind, "prompt check", args.plan)
            for text in args.message:
                before = await _seq(db, conversation.id)
                await service.run_turn(db, client, athlete, conversation, user_text=text)
                turns.append((text, await _messages_after(db, conversation.id, before)))
                print(f"turn {len(turns)} done", file=sys.stderr)
        finally:
            await db.close()
            await outer.rollback()
    report = _render(turns, sports, kind.value)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(report)
        print(f"Written to {args.out} (nothing stored).", file=sys.stderr)
    else:
        sys.stdout.write(report)
    return 0


async def _no_cap(db, athlete_id) -> None:
    return None


async def _seq(db: AsyncSession, conversation_id: uuid.UUID) -> int:
    return await db.scalar(select(func.count()).select_from(AiMessage).where(AiMessage.conversation_id == conversation_id)) or 0


async def _messages_after(db: AsyncSession, conversation_id: uuid.UUID, before: int) -> list[AiMessage]:
    rows = await db.scalars(select(AiMessage).where(AiMessage.conversation_id == conversation_id).order_by(AiMessage.seq))
    return list(rows)[before:]


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.coach_ai.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    try_turn = commands.add_parser("try-turn", help="run turns against the live model and roll everything back")
    try_turn.add_argument("--athlete", type=uuid.UUID, required=True)
    try_turn.add_argument("--kind", choices=[ConversationKind.INTAKE.value, ConversationKind.CHAT.value], default="intake")
    try_turn.add_argument("--plan", type=uuid.UUID, default=None, help="an existing training plan to build (intake)")
    try_turn.add_argument("--message", action="append", required=True, help="one per turn, in order")
    try_turn.add_argument("--out", default=None)
    args = parser.parse_args()
    return asyncio.run(_try_turn(args))


if __name__ == "__main__":
    raise SystemExit(main())
