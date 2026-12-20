import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from kkpmx.convert import Converter

argv = sys.argv[sys.argv.index('--') + 1:]
source, dest = Path(argv[0]), Path(argv[1])
outfit = int(argv[2]) if len(argv) > 2 else -1
path, report = Converter(source, dest, outfit=outfit).run()
print('KKPMX_OUT', path)
print('KKPMX_REPORT', json.dumps(report, ensure_ascii=False))
