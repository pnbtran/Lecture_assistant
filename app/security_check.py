"""
security_check.py — tự kiểm tra an toàn cho trợ lý bài giảng (chạy bất cứ lúc nào, khoảng 1 phút).

  Bấm đúp security_check.bat   hoặc   & $env:RA_PYTHON app\\security_check.py

Kiểm tra:
  1. Có đang chạy bằng quyền Administrator không (không nên).
  2. Trợ lý (8765) và Ollama (11434) chỉ mở trong máy (127.0.0.1), không ra mạng.
  3. Biến môi trường nguy hiểm: OLLAMA_HOST, OLLAMA_ORIGINS.
  4. Phiên bản Ollama, Git, Python so với bản mới nhất (lỗ hổng đã biết được vá ở bản mới).
  5. Thư viện Python đang cài: có lỗ hổng đã công bố không (tra PyPI / OSV), pip có cũ không.
  6. Có ghi được vào thư mục dữ liệu không (quyền thư mục).
Chỉ ĐỌC thông tin, không sửa gì. Gửi đi Internet: tên + phiên bản thư viện (tới pypi.org) và
yêu cầu "bản mới nhất là gì" (tới api.github.com, endoflife.date). Không gửi dữ liệu bài giảng.
"""
from __future__ import annotations

import json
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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PORTS = {8765: "trợ lý bài giảng (web)", 8766: "trợ lý luận văn (web)", 11434: "Ollama"}
RESULTS: list[tuple[str, str, str, str]] = []    # (mức, mục, kết quả, việc cần làm)


def add(level: str, item: str, result: str, todo: str = "") -> None:
    RESULTS.append((level, item, result, todo))
    mark = {"OK": "  OK  ", "CANH BAO": "CẢNH BÁO", "NGUY HIEM": "NGUY HIỂM", "?": "  ??  "}[level]
    print(f"[{mark}] {item}: {result}" + (f"\n           -> {todo}" if todo else ""), flush=True)


def vtuple(s: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", s)[:4])


def http_json(url: str, timeout: int = 15):
    import requests
    r = requests.get(url, timeout=timeout, headers={"User-Agent": "lecture-assistant-security-check",
                                                     "Accept": "application/json"})
    r.raise_for_status()
    return r.json()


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
            add("CANH BAO", f"Cổng {p} ({name})", "chế độ điện thoại đang bật: " + ", ".join(addrs),
                "Bình thường nếu bạn vừa mở start_thesis_phone.bat ở mạng riêng. Không bật ở Wi-Fi công cộng.")
        else:
            add("NGUY HIEM", f"Cổng {p} ({name})", "MỞ RA MẠNG: " + ", ".join(addrs),
                "Máy khác cùng Wi-Fi điều khiển được. Xoá biến OLLAMA_HOST / RA_HOST, khởi động lại.")


def check_env() -> None:
    host = os.environ.get("OLLAMA_HOST", "")
    if host and not re.match(r"^(https?://)?(127\.0\.0\.1|localhost|\[?::1\]?)(:\d+)?/?$", host):
        add("NGUY HIEM", "OLLAMA_HOST", host, "Xoá biến này (Ollama mặc định chỉ nghe 127.0.0.1).")
    else:
        add("OK", "OLLAMA_HOST", host or "(mặc định 127.0.0.1)")
    orig = os.environ.get("OLLAMA_ORIGINS", "")
    if "*" in orig:
        add("NGUY HIEM", "OLLAMA_ORIGINS", orig, "Xoá biến này: '*' cho mọi trang web gọi Ollama.")
    else:
        add("OK", "OLLAMA_ORIGINS", orig or "(mặc định)")


def check_ollama() -> None:
    exe = os.environ.get("RA_OLLAMA") or "ollama"
    out = run([exe, "--version"]) or run(["ollama", "--version"])
    m = re.search(r"(\d+\.\d+\.\d+)", out)
    if not m:
        return add("?", "Ollama", "không đọc được phiên bản (Ollama đang tắt?)")
    cur = m.group(1)
    try:
        latest = http_json("https://api.github.com/repos/ollama/ollama/releases/latest")["tag_name"].lstrip("v")
    except Exception:
        return add("?", "Ollama", f"{cur} (không tra được bản mới nhất)")
    if vtuple(cur) >= vtuple(latest):
        add("OK", "Ollama", f"{cur} (mới nhất)")
    else:
        add("CANH BAO", "Ollama", f"{cur}, mới nhất {latest}", "Tải bản mới từ ollama.com (các bản cũ từng có lỗ hổng đọc bộ nhớ, cập nhật không ký số).")


def check_git() -> None:
    out = run(["git", "--version"])
    m = re.search(r"(\d+\.\d+\.\d+)(?:\.windows\.(\d+))?", out)
    if not m:
        return add("?", "Git", "không thấy git")
    cur = m.group(1) + (f".windows.{m.group(2)}" if m.group(2) else "")
    try:
        tag = http_json("https://api.github.com/repos/git-for-windows/git/releases/latest")["tag_name"]
        latest = tag.lstrip("v")
    except Exception:
        return add("?", "Git", f"{cur} (không tra được bản mới nhất)")
    if vtuple(cur) >= vtuple(latest):
        add("OK", "Git", f"{cur} (mới nhất)")
    else:
        add("CANH BAO", "Git", f"{cur}, mới nhất {latest}",
            "Cập nhật: git update-git-for-windows (hoặc tải ở gitforwindows.org). Bản cũ có lỗi chạy mã khi clone repo lạ.")


def check_python() -> None:
    cur = ".".join(map(str, sys.version_info[:3]))
    cycle = ".".join(map(str, sys.version_info[:2]))
    try:
        info = next(x for x in http_json("https://endoflife.date/api/python.json") if x["cycle"] == cycle)
        latest = info["latest"]
    except Exception:
        return add("?", "Python", f"{cur} (không tra được bản mới nhất)")
    if vtuple(cur) >= vtuple(latest):
        add("OK", "Python", f"{cur} (bản vá mới nhất của {cycle})")
    else:
        add("CANH BAO", "Python", f"{cur}, bản vá mới nhất {latest}",
            f"uv python install {cycle} rồi tạo lại runtime\\python_env (xem README mục cập nhật Python).")


def check_packages() -> None:
    from importlib import metadata
    dists = {}
    for d in metadata.distributions():
        name = (d.metadata.get("Name") or "").strip()
        if name:
            dists[name.lower()] = (name, d.version)
    import concurrent.futures as cf

    def query(item):
        name, ver = item
        try:
            d = http_json(f"https://pypi.org/pypi/{name}/{ver}/json", timeout=20)
            vulns = [(v.get("id"), ", ".join(v.get("aliases") or []), ", ".join(v.get("fixed_in") or []))
                     for v in d.get("vulnerabilities", []) if not v.get("withdrawn")]
            return name, ver, vulns, None
        except Exception as e:
            return name, ver, [], str(e)[:60]

    bad, errs = [], 0
    with cf.ThreadPoolExecutor(8) as ex:
        for name, ver, vulns, err in ex.map(query, sorted(dists.values())):
            if err:
                errs += 1
            if vulns:
                seen, uniq = set(), []
                for vid, alias, fixed in vulns:
                    key = alias.split(",")[0] or vid
                    if key not in seen:
                        seen.add(key)
                        uniq.append((vid, alias, fixed))
                bad.append((name, ver, uniq))
    if errs == len(dists):
        return add("?", "Thư viện Python", "không tra được pypi.org (mất mạng?)")
    if not bad:
        add("OK", "Thư viện Python", f"{len(dists)} gói, không có lỗ hổng đã công bố"
            + (f" ({errs} gói không tra được)" if errs else ""))
    for name, ver, vulns in bad:
        fixes = sorted({f for _, _, fx in vulns for f in fx.split(", ") if f}, key=vtuple)
        ids = "; ".join((a.split(",")[0] or v) for v, a, _ in vulns[:4]) + (" …" if len(vulns) > 4 else "")
        add("CANH BAO", f"Thư viện {name} {ver}", f"{len(vulns)} lỗ hổng ({ids})",
            f"Nâng lên ≥ {fixes[-1]}: & $env:RA_PYTHON -m pip install -U \"{name}>={fixes[-1]}\""
            if fixes else "Chưa có bản vá — theo dõi.")


def check_write() -> None:
    probe = ROOT / "index" / ".write_test"
    try:
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok", "utf-8")
        probe.unlink()
        add("OK", "Quyền ghi thư mục", str(ROOT))
    except Exception as e:
        add("CANH BAO", "Quyền ghi thư mục", f"không ghi được ({type(e).__name__})",
            "Chạy một lần (PowerShell admin): icacls \"D:\\research_assistant\" /grant \"%USERDOMAIN%\\%USERNAME%:(OI)(CI)M\" /T /C /Q")


def main() -> None:
    print("=== Kiểm tra an toàn — trợ lý bài giảng + luận văn ===\n", flush=True)
    for fn in (check_admin, check_ports, check_env, check_write, check_ollama, check_git, check_python, check_packages):
        try:
            fn()
        except Exception as e:
            add("?", fn.__name__, f"lỗi khi kiểm tra: {type(e).__name__}: {e}")
    n = {lv: sum(r[0] == lv for r in RESULTS) for lv in ("NGUY HIEM", "CANH BAO", "OK", "?")}
    print(f"\n=== Tóm tắt: {n['NGUY HIEM']} nguy hiểm · {n['CANH BAO']} cảnh báo · {n['OK']} ổn · {n['?']} chưa xác định ===")
    out = ROOT / "index" / "security_check.json"
    try:
        out.write_text(json.dumps([dict(zip(("level", "item", "result", "todo"), r)) for r in RESULTS],
                                  ensure_ascii=False, indent=1), "utf-8")
        print(f"Đã lưu: {out}")
    except Exception:
        pass
    sys.exit(2 if n["NGUY HIEM"] else (1 if n["CANH BAO"] else 0))


if __name__ == "__main__":
    main()
