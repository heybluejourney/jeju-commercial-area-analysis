import sys
from pathlib import Path

# 어디서 pytest 를 실행해도 `import app` 이 되도록 backend 폴더를 경로에 넣는다.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
