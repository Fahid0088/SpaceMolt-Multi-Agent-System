"""Public configuration only; credentials stay in the OS credential vault."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(path, *, require_fresh=True):
    config = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    pilots = config.get('pilots', [])
    if len(pilots) != 2 or len({p['username'] for p in pilots}) != 2:
        raise ValueError('Configure exactly two distinct pilots')
    if config.get('mode') not in ('practice', 'assessed'):
        raise ValueError('Mode must be practice or assessed')
    match = [re.fullmatch(r'AI26-(G\d+)-([AB])', p['username']) for p in pilots]
    config['assignment_names_match'] = bool(all(match) and match[0][1] == match[1][1]
                                           and {m[2] for m in match} == {'A', 'B'})
    # Account naming is an assessment requirement, not a protocol limitation.
    # Preserve the user's actual identities and disclose any grading mismatch.
    if config['mode'] == 'assessed':
        if require_fresh and not config.get('fresh_nebula_pilots_confirmed'):
            raise ValueError('Confirm these are fresh Nebula assignment pilots in config')
    urls = []
    for pilot in pilots:
        for role in ('mining', 'trading'):
            url = pilot['workers'][role]
            if not re.fullmatch(r'http://127\.0\.0\.1:\d+', url):
                raise ValueError('Workers must use explicit loopback URLs')
            urls.append(url)
    if len(set(urls)) != 4:
        raise ValueError('Each pilot/role worker needs its own port')
    config['data_dir'] = str((ROOT / config.get('data_dir', 'runs/practice')).resolve())
    config.setdefault('model', 'openai/gpt-oss-20b')
    config.setdefault('objective', 'Earn legitimate mining and mission revenue; sell mined surplus to the station exchange; explore safely.')
    defaults = {'min_hull_fraction': 0.7, 'fuel_reserve_fraction': 0.2,
                'max_sale_quantity': 40, 'max_observation_age_seconds': 90,
                'max_actions': 100, 'allow_jump': False}
    defaults.update(config.get('safety', {}))
    if defaults['allow_jump'] is not False:
        raise ValueError('Inter-system jumps are not enabled by this local-mining implementation')
    if not 0 < defaults['min_hull_fraction'] <= 1 or not 0 < defaults['fuel_reserve_fraction'] <= 1:
        raise ValueError('Invalid safety fractions')
    for key in ('max_sale_quantity', 'max_observation_age_seconds', 'max_actions'):
        if isinstance(defaults[key], bool) or not isinstance(defaults[key], int) or defaults[key] < 1:
            raise ValueError('Safety bounds must be positive integers: ' + key)
    config['safety'] = defaults
    return config
