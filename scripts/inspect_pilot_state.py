"""Read-only sanitized schema/state inspection for the configured pilots."""
import asyncio
import json
from pathlib import Path

from enterprise.config import ROOT,load
from enterprise.game import Game
from scripts.evidence import scrub


async def main():
    config=load(ROOT/'config.group.json',require_fresh=False)
    for pilot in config['pilots']:
        name=pilot['username']
        print('PILOT:',name,flush=True)
        async with Game(name) as game:
            await game.login()
            status=await game.call('spacemolt','get_status')
            ship=await game.call('spacemolt','get_ship')
            safe=scrub({'pilot':name,'status_type':type(status).__name__,'status':status,'ship':ship})
            target=Path(config['data_dir'])/(name+'_inspection.json')
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps(safe,indent=2),encoding='utf-8')
            from enterprise.text_state import status_identity
            print(json.dumps({'pilot':status_identity(status),'saved_to':str(target)},indent=2),flush=True)


if __name__=='__main__':
    asyncio.run(main())
