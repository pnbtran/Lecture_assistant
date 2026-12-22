"""Read a single local document in an isolated Python process."""
import json
from pathlib import Path
import sys


def restrict(event, args):
    if event.startswith(("socket.", "subprocess.")) or event in {"os.system", "os.startfile"}:
        raise PermissionError("OFFLINE")
    if event == "open":
        import os
        if args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND):
            raise PermissionError("Read only")


def main():
    sys.addaudithook(restrict)
    sys.path.insert(0, str(Path(__file__).parent))
    import rag
    name, kind = json.loads(sys.stdin.buffer.read(65536))
    path = Path(name)
    if not path.is_absolute() or path.drive.startswith("\\\\"):
        raise ValueError("Local path required")
    functions = {"pdf": rag.chunks_from_pdf, "table": rag.chunks_from_table,
                 "text": rag.read_doc_text, "note": rag.chunks_from_note}
    result = functions[kind](path)
    payload = json.dumps(result, ensure_ascii=False).encode()
    if len(payload) > 32 * 1024**2:
        raise ValueError("Output too large")
    sys.stdout.buffer.write(payload)


if __name__ == "__main__":
    main()
