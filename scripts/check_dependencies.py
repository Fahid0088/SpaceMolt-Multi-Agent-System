"""Fast local check of exact direct pins; never contacts a package registry."""
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def main():
    requirements=Path(__file__).resolve().parents[1]/'requirements.txt'
    for line in requirements.read_text(encoding='utf-8').splitlines():
        pin=line.split('#',1)[0].strip()
        if not pin:
            continue
        if '==' not in pin:
            return 1
        name,expected=pin.split('==',1)
        try:
            if version(name.strip())!=expected.strip():
                return 1
        except PackageNotFoundError:
            return 1
    print('Dependencies already installed; opening the menu.')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
