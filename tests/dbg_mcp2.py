"""Debug do MCP falso direto (stdio). Uso: python tests/dbg_mcp2.py"""
import select
import subprocess
import sys
import time

p = subprocess.Popen([sys.executable, "tests/fake_mcp.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
p.stdin.write('{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"dbg","version":"1"}}}\n')
p.stdin.flush()
r, _, _ = select.select([p.stdout], [], [], 2)
print("INIT:", r[0].readline()[:200] if r else "nada")
p.stdin.write('{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}\n')
p.stdin.flush()
r, _, _ = select.select([p.stdout], [], [], 2)
print("TOOLS:", (r[0].readline() if r else "nada")[:300])
p.kill()