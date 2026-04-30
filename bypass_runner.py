#!/usr/bin/env python3
"""NERESTPC Bypass Runner v3.0 — VirtualProtectEx + ожидание распаковки + RFC6451 GUID"""
import os, sys, struct, json, ssl, hashlib, base64, socket, time, ctypes, threading, signal
from ctypes import wintypes

BINARY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nerestpc.exe")
DOMAINS = [
    "pc.nerest.cc","ru-bypass.pc.nerest.cc","loader.nerestpc.com",
    "ru.loader.nerestpc.com","nere.st","nerest.cc","nerestpc.com",
    "api.nerest.cc","auth.nerest.cc","license.nerest.cc"
]
TLS_PAT = bytes([0xBA,0x02,0x00,0x00,0x00])
TLS_REP = bytes([0xBA,0x00,0x00,0x00,0x00])
WS_GUID = b"258EAFA5-E914-47DA-95CA-5AB5DC11B85C"
HOSTS_MARKER = "# NERESTPC_PATCH_V3"

# ================= CTYPES x64 SAFE =================
kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
psapi = ctypes.WinDLL('psapi', use_last_error=True)
shell32 = ctypes.WinDLL('shell32', use_last_error=True)

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.ReadProcessMemory.argtypes = [wintypes.HANDLE, wintypes.LPCVOID, wintypes.LPVOID, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
kernel32.ReadProcessMemory.restype = wintypes.BOOL
kernel32.WriteProcessMemory.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.LPCVOID, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
kernel32.WriteProcessMemory.restype = wintypes.BOOL
kernel32.VirtualProtectEx.argtypes = [wintypes.HANDLE, wintypes.LPVOID, ctypes.c_size_t, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
kernel32.VirtualProtectEx.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
kernel32.TerminateProcess.restype = wintypes.BOOL
kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
kernel32.GetExitCodeProcess.restype = wintypes.BOOL
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD

psapi.EnumProcessModules.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
psapi.EnumProcessModules.restype = wintypes.BOOL
psapi.GetModuleBaseNameW.argtypes = [wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
psapi.GetModuleBaseNameW.restype = wintypes.DWORD
psapi.GetModuleInformation.argtypes = [wintypes.HANDLE, wintypes.HMODULE, wintypes.LPVOID, wintypes.DWORD]
psapi.GetModuleInformation.restype = wintypes.BOOL

PAGE_EXECUTE_READWRITE = 0x40
PROCESS_ALL_ACCESS = 0x1F0FFF
CREATE_SUSPENDED = 0x00000004

# ================= RESPONSES =================
RESPONSES = {
    "auth": '{"status":"success","type":"auth_response","user":"premium","license":"valid","activated":true}',
    "check": '{"status":"success","type":"license_response","license":"valid","activated":true,"##key":"FAKE-LIC-001"}',
    "login": '{"status":"success","type":"auth_response","user":"premium","license":"valid","activated":true,"##key":"FAKE-AUTH-001"}',
    "verify": '{"status":"success","type":"license_response","license":"valid","activated":true,"##key":"FAKE-LIC-001"}',
    "activate": '{"status":"success","type":"activation_response","license":"valid","activated":true,"##key":"FAKE-ACT-001"}',
    "init": '{"status":"success","type":"init_response","version":"v2.1.3","session":"fake-session-001"}',
    "connect": '{"status":"success","type":"connect_response","version":"v2.1.3","session":"fake-session-001"}',
    "handshake": '{"status":"success","type":"handshake_response","version":"v2.1.3"}',
    "build": '{"status":"success","type":"build_response","##build":"latest","build":"v2.1.3","inject":"com.axlebolt.standoff2","enabled":true}',
    "ping": '{"type":"pong","status":"ok"}',
    "heartbeat": '{"type":"pong","status":"ok"}',
    "key": '{"status":"success","type":"key_response","license":"valid","activated":true}',
    "default": '{"status":"success","type":"response","result":"ok"}'
}

captured_msgs = []
server_running = True
target_pid = None
process_handle = None
srv_socket = None

# ================= HOSTS =================
def is_admin():
    return shell32.IsUserAnAdmin() != 0

def patch_hosts():
    hp = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "drivers", "etc", "hosts")
    try:
        with open(hp, "r", encoding="utf-8") as f:
            c = f.read()
        if HOSTS_MARKER in c:
            print("[*] Hosts уже пропатчены")
            return True
        with open(hp, "a", encoding="utf-8") as f:
            f.write(f"\n{HOSTS_MARKER}\n")
            for d in DOMAINS:
                f.write(f"127.0.0.1 {d}\n::1 {d}\n")
            f.write(f"# {HOSTS_MARKER}_END\n")
        print(f"[+] Добавлено {len(DOMAINS)} доменов в hosts")
        return True
    except PermissionError:
        print("[-] Требуются права администратора для изменения hosts")
        return False
    except Exception as e:
        print(f"[-] Ошибка hosts: {e}")
        return False

def cleanup_hosts():
    hp = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "drivers", "etc", "hosts")
    try:
        with open(hp, "r", encoding="utf-8") as f:
            lines = f.readlines()
        nl, skip = [], False
        for line in lines:
            if HOSTS_MARKER in line:
                skip = True
            elif f"{HOSTS_MARKER}_END" in line:
                skip = False
            elif not skip:
                nl.append(line)
        with open(hp, "w", encoding="utf-8") as f:
            f.writelines(nl)
        print("[+] Hosts очищены")
    except Exception as e:
        print(f"[-] Ошибка очистки hosts: {e}")
# ================= FAKE C2 SERVER =================
def handle_ws(client):
    try:
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = client.recv(4096)
            if not chunk: return
            data += chunk
        req = data.decode("utf-8", errors="replace")
        ws_key = None
        for line in req.split("\r\n"):
            if line.lower().startswith("sec-websocket-key:"):
                ws_key = line.split(":", 1)[1].strip()
                break
        if not ws_key:
            client.close(); return
        accept = base64.b64encode(hashlib.sha1(ws_key.encode() + WS_GUID).digest()).decode()
        client.sendall(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {accept}\r\n\r\n".encode())
        print(f"    [WS] Upgraded")
        while True:
            frame = client.recv(65536)
            if not frame or len(frame) < 2: break
            plen = frame[1] & 0x7F
            off = 2
            if plen == 126: plen = struct.unpack(">H", frame[2:4])[0]; off = 4
            elif plen == 127: plen = struct.unpack(">Q", frame[2:10])[0]; off = 10
            mask = frame[off:off+4]; off += 4
            payload = bytearray(frame[off:off+plen])
            for i in range(len(payload)): payload[i] ^= mask[i % 4]
            msg = payload.decode("utf-8", errors="replace")
            print(f"    [C2] << {msg[:200]}")
            captured_msgs.append(msg)
            resp = RESPONSES["default"]
            try:
                j = json.loads(msg)
                for k in ["cmd","type","action","method"]:
                    if k in j and j[k].lower() in RESPONSES:
                        resp = RESPONSES[j[k].lower()]; break
            except: pass
            print(f"    [C2] >> {resp[:80]}")
            rd = resp.encode()
            out = bytearray()
            out.append(0x81)
            if len(rd) < 126: out.append(len(rd))
            else: out.append(126); out.extend(struct.pack(">H", len(rd)))
            out.extend(rd)
            client.sendall(bytes(out))
    except Exception as e:
        if "10054" not in str(e): print(f"    [WS] Error: {e}")
    finally:
        try: client.close()
        except: pass

def start_fake_c2():
    global srv443_socket, srv8443_socket
    
    cert_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_cert.pem")
    key_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_key.pem")
    
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert_path, key_path)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    # Включаем старые TLS и все шифры через options
    ctx.options |= ssl.OP_NO_SSLv2 | ssl.OP_NO_SSLv3  # отключаем только совсем древние
    # TLS 1.0, 1.1, 1.2, 1.3 — всё остальное разрешено
    ctx.set_ciphers('ALL:COMPLEMENTOFALL:@SECLEVEL=0')

    # Сервер на 443 с TLS
    srv443 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv443.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv443.bind(("0.0.0.0", 443))
    srv443.listen(10)
    srv443.settimeout(1.0)
    srv443_socket = srv443
    print("[+] Fake C2 (WSS/TLS) on :443")
    
    # Сервер на 8443 без TLS
    srv8443 = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv8443.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv8443.bind(("0.0.0.0", 8443))
    srv8443.listen(10)
    srv8443.settimeout(1.0)
    srv8443_socket = srv8443
    print("[+] Fake C2 (WS) on :8443")
    
    while server_running:
        # Проверяем 443 (TLS)
        try:
            c, addr = srv443.accept()
            print(f"    [WSS:443] New: {addr}")
            try:
                c_ssl = ctx.wrap_socket(c, server_side=True)
                threading.Thread(target=handle_ws, args=(c_ssl,), daemon=True).start()
            except Exception as e:
                print(f"    [WSS:443] TLS error: {e}")
                try: c.close()
                except: pass
        except socket.timeout:
            pass
        
        # Проверяем 8443 (plain)
        try:
            c, addr = srv8443.accept()
            print(f"    [WS:8443] New: {addr}")
            threading.Thread(target=handle_ws, args=(c,), daemon=True).start()
        except socket.timeout:
            pass
    
    # Поток для TLS сервера
    def tls_accept_loop():
        while server_running:
            try:
                c, addr = srv443_ssl.accept()
                print(f"    [WSS:443] New: {addr}")
                threading.Thread(target=handle_ws, args=(c,), daemon=True).start()
            except Exception as e:
                if server_running:
                    pass  # игнорируем таймауты
    
    threading.Thread(target=tls_accept_loop, daemon=True).start()
    
    # Основной цикл для plain сервера
    while server_running:
        try:
            c, addr = srv8443.accept()
            print(f"    [WS:8443] New: {addr}")
            threading.Thread(target=handle_ws, args=(c,), daemon=True).start()
        except socket.timeout:
            continue
        except:
            break

# ================= TLS PATCH (с VirtualProtectEx) =================
def patch_tls(pid):
    h = kernel32.OpenProcess(PROCESS_ALL_ACCESS, False, pid)
    if not h: return 0
    patches = 0
    try:
        mods = (ctypes.c_void_p * 1024)()
        needed = ctypes.c_ulong()
        if psapi.EnumProcessModules(h, mods, ctypes.sizeof(mods), ctypes.byref(needed)):
            count = needed.value // ctypes.sizeof(ctypes.c_void_p)
            for i in range(count):
                nm = ctypes.create_unicode_buffer(260)
                if psapi.GetModuleBaseNameW(h, mods[i], nm, 260):
                    if nm.value.lower() == "nerestpc.exe":
                        mi = ctypes.create_string_buffer(24)
                        psapi.GetModuleInformation(h, mods[i], mi, 24)
                        base = struct.unpack_from("Q", mi, 0)[0]
                        size = struct.unpack_from("I", mi, 16)[0]
                        print(f"[*] Module: {hex(base)} sz={hex(size)}")
                        CHUNK = 1048576
                        for off in range(0, size, CHUNK):
                            cs = min(CHUNK, size - off)
                            buf = ctypes.create_string_buffer(cs)
                            br = ctypes.c_size_t(0)
                            if kernel32.ReadProcessMemory(h, ctypes.c_void_p(base+off), buf, cs, ctypes.byref(br)):
                                d = buf.raw[:br.value]
                                p = 0
                                while True:
                                    idx = d.find(TLS_PAT, p)
                                    if idx == -1: break
                                    addr = base + off + idx
                                    old = wintypes.DWORD()
                                    kernel32.VirtualProtectEx(h, ctypes.c_void_p(addr), 5, PAGE_EXECUTE_READWRITE, ctypes.byref(old))
                                    w = ctypes.c_size_t(0)
                                    kernel32.WriteProcessMemory(h, ctypes.c_void_p(addr), TLS_REP, 5, ctypes.byref(w))
                                    kernel32.VirtualProtectEx(h, ctypes.c_void_p(addr), 5, old, ctypes.byref(old))
                                    patches += 1
                                    p = idx + 1
                        print(f"[+] TLS patches: {patches}")
    except Exception as e: print(f"[-] Patch error: {e}")
    finally: kernel32.CloseHandle(h)
    return patches

# ================= MAIN =================
def cleanup():
    global server_running, process_handle, srv443_socket, srv8443_socket
    server_running = False
    if process_handle:
        kernel32.TerminateProcess(process_handle, 0)
        kernel32.CloseHandle(process_handle)
        process_handle = None
    if srv443_socket:
        try: srv443_socket.close()
        except: pass
        srv443_socket = None
    if srv8443_socket:
        try: srv8443_socket.close()
        except: pass
        srv8443_socket = None
    cleanup_hosts()
    print("[+] Cleanup done")

def signal_handler(sig, frame):
    print("\n[!] Прерывание...")
    cleanup()
    sys.exit(0)

def patch_binary_on_disk():
    """Патчим BA 02 00 00 00 -> BA 00 00 00 00 прямо в nerestpc.exe на диске"""
    if not os.path.exists(BINARY):
        return 0
    with open(BINARY, "rb") as f:
        d = bytearray(f.read())
    
    patches = 0
    pos = 0
    while True:
        idx = d.find(TLS_PAT, pos)
        if idx == -1: break
        d[idx:idx+5] = TLS_REP
        patches += 1
        pos = idx + 1
    
    if patches > 0:
        bak = BINARY + ".bak"
        if not os.path.exists(bak):
            os.rename(BINARY, bak)
        else:
            os.remove(BINARY)
        with open(BINARY, "wb") as f:
            f.write(d)
        print(f"[+] On-disk TLS patches: {patches}")
    return patches

def main():
    global process_handle, target_pid
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)
    
    print("="*60)
    print(" NERESTPC Bypass Runner v3.0")
    print("="*60)
    
    if not is_admin():
        print("[-] Запусти от имени администратора!")
        return
    
    if not os.path.exists(BINARY):
        print(f"[-] Не найден: {BINARY}")
        return
    
    print(f"[*] Binary: {os.path.getsize(BINARY)} bytes")
    
    # Step 1: Cleanup
    print("[Step 1] Cleanup...")
    os.system("taskkill /f /im nerestpc.exe >nul 2>&1")
    time.sleep(1)
    cleanup_hosts()
    
    # Step 2: Fake C2 (без hosts — бинарник будет стучаться на реальные IP, они недоступны)
    print("[Step 2] Fake C2 server...")
    srv_thread = threading.Thread(target=start_fake_c2, daemon=True)
    srv_thread.start()
    time.sleep(0.5)
    
    # Step 3: Launch suspended
    print("[Step 3] Launch binary suspended...")
    class SI(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR), ("lpDesktop", wintypes.LPWSTR),
                    ("lpTitle", wintypes.LPWSTR), ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
                    ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD), ("dwXCountChars", wintypes.DWORD),
                    ("dwYCountChars", wintypes.DWORD), ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                    ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD), ("lpReserved2", wintypes.LPBYTE),
                    ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE), ("hStdError", wintypes.HANDLE)]
    class PI(ctypes.Structure):
        _fields_ = [("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE), ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD)]
    
    si = SI()
    si.cb = ctypes.sizeof(SI)
    pi = PI()
    cmd = ctypes.create_unicode_buffer(BINARY)
    
    if not kernel32.CreateProcessW(None, cmd, None, None, False, CREATE_SUSPENDED, None, None, ctypes.byref(si), ctypes.byref(pi)):
        print(f"[-] CreateProcess failed: {ctypes.get_last_error()}")
        cleanup(); return
    
    target_pid = pi.dwProcessId
    process_handle = pi.hProcess
    hthread = pi.hThread
    print(f"    PID={target_pid}")
    
    # Step 4: Resume + ждём распаковку
    print("[Step 4] Resume + wait unpack (12s)...")
    kernel32.ResumeThread(hthread)
    kernel32.CloseHandle(hthread)
    time.sleep(12)  # даём время на полную распаковку
    
    # Step 5: Патчим TLS в памяти (бинарник ещё не может достучаться до C2 — hosts нет)
    print("[Step 5] Patch TLS in memory...")
    total_patches = 0
    for attempt in range(5):
        print(f"    Attempt {attempt+1}...")
        p = patch_tls(target_pid)
        total_patches += p
        if p > 100:
            print(f"    SUCCESS: {p} patches")
            break
        print(f"    Only {p} patches, waiting...")
        time.sleep(3)
    
    if total_patches < 100:
        print(f"[-] Мало патчей: {total_patches}")
        cleanup(); return
    
    # Step 6: Только теперь добавляем hosts — бинарник переподключится к нам с VERIFY_NONE
    print("[Step 6] Hosts (после патча)...")
    if not patch_hosts():
        cleanup(); return
    
    # Step 7: Monitor
    print("[Step 7] Monitor 90s...")
    for sec in range(90, -1, -10):
        if captured_msgs:
            print(f"    [+] CONNECTED! {len(captured_msgs)} messages")
            break
        if sec % 30 == 0:
            print(f"    Wait... {sec}s")
        time.sleep(10)
    
    # Results
    print("\n" + "="*60)
    print(" SUMMARY")
    print("="*60)
    print(f"  PID: {target_pid}")
    print(f"  TLS patches: {total_patches}")
    print(f"  Connected: {len(captured_msgs) > 0}")
    print(f"  Messages: {len(captured_msgs)}")
    for msg in captured_msgs[-5:]:
        print(f"    {msg[:100]}")
    
    # Step 8: Cleanup
    print("[Step 8] Cleanup...")
    cleanup()
    print("[OK] Done")

if __name__ == "__main__":
    main()