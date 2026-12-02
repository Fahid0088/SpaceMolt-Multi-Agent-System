"""SpaceMolt multi-agent enterprise (final solution).

Processes:
  coordinator  - planner; LLM picks the next task per pilot; dispatches over A2A
  mining agent - A2A service; executes mining runs over authenticated MCP v2
  trading agent- A2A service; missions, buying, selling, exploration jumps, observation
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_config(path=None):
    path = Path(path or ROOT / 'mas_config.json')
    config = json.loads(path.read_text(encoding='utf-8-sig'))
    config['data_dir'] = str((ROOT / config.get('data_dir', 'runs/final')).resolve())
    Path(config['data_dir']).mkdir(parents=True, exist_ok=True)
    if len(config['pilots']) != 2 or len(set(config['pilots'])) != 2:
        raise ValueError('Configure exactly two distinct pilots')
    return config
