"""local-stack 子进程包装器；argv 保留运行器身份，供父进程安全验证。"""
from __future__ import annotations
import argparse, signal, subprocess
import uvicorn

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=["api", "web"])
    parser.add_argument("--marker", required=True)
    parser.add_argument("--worktree-id", required=True)
    parser.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    if args.kind == "api":
        uvicorn.run("app.main:app", host="127.0.0.1", port=args.port, log_level="warning")
        return
    child = subprocess.Popen(["npm", "run", "dev", "--", "--host", "127.0.0.1", "--port", str(args.port)])
    def forward(_: int, __: object) -> None:
        child.terminate()
    signal.signal(signal.SIGTERM, forward); signal.signal(signal.SIGINT, forward)
    raise SystemExit(child.wait())

if __name__ == "__main__": main()
