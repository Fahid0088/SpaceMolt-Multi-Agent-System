"""Unauthenticated MCP initialization/discovery check. No passwords/gameplay."""
import asyncio

from enterprise.diagnostics import explain_error
from enterprise.game import Game


async def diagnose():
    print('Testing official MCP connection and tool discovery (no login)...',flush=True)
    try:
        async with asyncio.timeout(30):
            async with Game('UNAUTHENTICATED-DIAGNOSTIC') as game:
                print('PASS: initialized MCP; discovered '+str(len(game.schemas))+' tools.')
        return 0
    except Exception as exc:
        print('FAIL: '+explain_error(exc),flush=True)
        return 1


if __name__=='__main__':
    raise SystemExit(asyncio.run(diagnose()))
