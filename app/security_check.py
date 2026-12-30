"""Kiểm tra cục bộ, không gọi Internet hoặc ghi báo cáo."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

for _st in (sys.stdout, sys.stderr):
    try:
        _st.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

PORTS = {8765: "trợ lý bài giảng (web)", 8766: "trợ lý luận văn (web)", 11434: "Ollama"}
RESULTS: list[tuple[str, str, str, str]] = []    # (mức, mục, kết quả, việc cần làm)


def add(level: str, item: str, result: str, todo: str = "") -> None:
    RESULTS.append((level, item, result, todo))
    mark = {"OK": "  OK  ", "CANH BAO": "CẢNH BÁO", "NGUY HIEM": "NGUY HIỂM", "?": "  ??  "}[level]
    print(f"[{mark}] {item}: {result}" + (f"\n           -> {todo}" if todo else ""), flush=True)


def run(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20,
                              encoding="utf-8", errors="replace").stdout.strip()
    except Exception:
        return ""


# --------------------------------------------------------------------------- #

def check_admin() -> None:
    if os.name != "nt":
        return
    try:
        import ctypes
        admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return add("?", "Quyền chạy", "không xác định được")
    if admin:
        add("NGUY HIEM", "Quyền chạy", "đang chạy bằng quyền Administrator",
            "Đóng cửa sổ này, mở PowerShell / start_assistant.bat bằng quyền thường (không Run as administrator).")
    else:
        add("OK", "Quyền chạy", "quyền thường")


def check_ports() -> None:
    out = run(["netstat", "-ano"]) if os.name == "nt" else run(["ss", "-ltn"])
    if not out:
        return add("?", "Cổng", "Không đọc được thông tin cục bộ")
    seen = {p: [] for p in PORTS}
    for line in out.splitlines():
        if os.name == "nt" and "LISTENING" not in line.upper():
            continue
        for p in PORTS:
            m = re.search(rf"(\S+):{p}\s", line + " ")
            if m:
                seen[p].append(m.group(1).strip("[]"))
    for p, name in PORTS.items():
        addrs = sorted(set(seen[p]))
        if not addrs:
            add("?", f"Cổng {p} ({name})", "không chạy lúc kiểm tra",
                {8765: "Mở start_assistant.bat", 8766: "Mở start_thesis.bat"}.get(p, "Mở Ollama")
                + " rồi chạy lại để kiểm tra phần này.")
        elif all(a in ("127.0.0.1", "::1") for a in addrs):
            add("OK", f"Cổng {p} ({name})", "chỉ mở trong máy (" + ", ".join(addrs) + ")")
        elif p == 8766 and "0.0.0.0" not in addrs and "::" not in addrs:
            add("CANH BAO", f"Cổng {p} ({name})", "có địa chỉ ngoài loopback",
                "Bình thường nếu bạn vừa mở start_thesis_phone.bat ở mạng riêng. Không bật ở Wi-Fi công cộng.")
        else:
            add("NGUY HIEM", f"Cổng {p} ({name})", "MỞ RA MẠNG",
                "Máy khác cùng Wi-Fi điều khiển được. Xoá biến OLLAMA_HOST / RA_HOST, khởi động lại.")


def check_env():
    import offline
    try:
        offline.host()
    except ValueError:
        add("NGUY HIEM", "OLLAMA_HOST", "ngoài danh sách cho phép")
    else:
        add("OK", "OLLAMA_HOST", "loopback")
    if os.getenv("OLLAMA_ORIGINS"):
        add("CANH BAO", "OLLAMA_ORIGINS", "có cấu hình tùy chỉnh")
    add("?", "OFFLINE", "Chưa kiểm tra daemon, ACL, CVE, nguồn gói và bản cập nhật.")


def allowed_staged(name):
    """Only allow code, tests and reviewed documentation by default."""
    return bool(re.fullmatch(
        r"(?:app/[a-zA-Z0-9_]+\.py|tests/(?:test_[a-zA-Z0-9_]+|_helpers)\.py|"
        r"docs/(?:security/)?[A-Z0-9_]+\.md|(?:README|AGENTS|CHANGELOG)\.md|"
        r"app/ui/(?:index\.html|style\.css|(?:core|reader|math|study|quiz|dates)\.js)|"
        r"\.github/workflows/tests\.yml|\.github/pull_request_template\.md|requirements(?:-lock)?\.txt|\.gitignore|setup\.ps1|"
        r"(?:start_assistant|do_phien_am|on_thi|phien_am|tu_dong_phien_am|goi_y_thuat_ngu|security_check)\.bat)", name))


def check_staged():
    root = Path(__file__).resolve().parents[1]
    try:
        output = subprocess.run(
            ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "diff",
             "--cached", "--no-ext-diff", "--name-only", "-z", "--diff-filter=ACMRT"],
            cwd=root, check=True, capture_output=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return add("CANH BAO", "Git", "Không kiểm tra được staging")
    blocked = sum(not allowed_staged(os.fsdecode(name)) for name in output.split(b"\0") if name)
    add("NGUY HIEM" if blocked else "OK", "Git staging", f"{blocked} đường dẫn ngoài danh sách")


# Heuristic only. Check every outgoing commit, including a secret later removed.
_SECRET = re.compile(
    r"(?i)(?:\b(?:sk-|gh[pousr]_|github_pat_)[\w-]{12,}|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|"
    r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|bearer\s+[\w.-]{12,}|"
    r"""(?:api[_-]?key|password|secret|token)["']?\s*[:=]\s*["']?[\w./+=-]{12,})""")


def scan_outgoing(base):
    """Use the verified full base SHA. Never echo matching lines or Git diagnostics."""
    if not re.fullmatch("[0-9a-f]{40}", base):
        return 2

    def git(*args):
        return subprocess.run(["git", "--no-pager", "-c", "core.fsmonitor=false", *args],
                              cwd=Path(__file__).resolve().parents[1], capture_output=True,
                              check=True, timeout=30).stdout
    try:
        git("merge-base", "--is-ancestor", base, "HEAD")
        changes = git("log", "--format=%B", "--diff-merges=first-parent", "--no-ext-diff",
                      "--no-textconv", "--no-renames", "--no-color", "-U0", "-p", base + "..HEAD", "--")
        for line in changes.decode("utf-8").splitlines():
            if line.startswith("Binary files ") or _SECRET.search(line):
                return 1
    except (OSError, UnicodeError, subprocess.SubprocessError):
        return 2
    return 0


def main() -> None:
    print("=== Kiểm tra an toàn — trợ lý bài giảng + luận văn ===\n", flush=True)
    for fn in (check_admin, check_ports, check_env, check_staged):
        try:
            fn()
        except Exception as e:
            add("?", fn.__name__, f"lỗi khi kiểm tra: {type(e).__name__}")
    n = {lv: sum(r[0] == lv for r in RESULTS) for lv in ("NGUY HIEM", "CANH BAO", "OK", "?")}
    print(f"\n=== Tóm tắt: {n['NGUY HIEM']} nguy hiểm · {n['CANH BAO']} cảnh báo · {n['OK']} ổn · {n['?']} chưa xác định ===")
    sys.exit(2 if n["NGUY HIEM"] else (1 if n["CANH BAO"] else 0))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--outgoing"]:
        code = scan_outgoing(sys.argv[2]) if len(sys.argv) == 3 else 2
        print(("Scan passed", "Review required", "Scan incomplete")[code])
        sys.exit(code)
    main()
