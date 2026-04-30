#!/usr/bin/env python3
"""NERESTPC License Extract - extract license data from nerestpc.exe"""
import os, sys, struct, re
from datetime import datetime

BIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nerestpc.exe")
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "extracted")
DOMS = ["pc.nerest.cc","ru-bypass.pc.nerest.cc","loader.nerestpc.com","ru.loader.nerestpc.com","nere.st","nerest.cc","nerestpc.com","api.nerest.cc","auth.nerest.cc","license.nerest.cc"]
TLS_P = "ba02000000"
TLS_R = "ba00000000"
WSG = "258EAFA5-E914-47DA-95CA-5AB5DC11B85C"

def main():
    print("="*60)
    print(" NERESTPC License Extractor v2.0")
    print("="*60)
    if not os.path.exists(BIN):
        print(f"[-] Not found: {BIN}"); return
    with open(BIN, "rb") as f:
        d = bytearray(f.read())
    print(f"[+] Loaded {len(d)} bytes")
    os.makedirs(OUT, exist_ok=True)
    
    # Parse PE
    lfanew = struct.unpack("<I", d[0x3C:0x40])[0]
    if d[lfanew:lfanew+2] != b"PE": print("[-] Bad PE"); return
    nsec = struct.unpack("<H", d[lfanew+6:lfanew+8])[0]
    optsz = struct.unpack("<H", d[lfanew+20:lfanew+22])[0]
    sbase = lfanew + 24 + optsz
    
    secs = []
    for i in range(nsec):
        ss = sbase + i*40
        nm = d[ss:ss+8].rstrip(b"\x00").decode("ascii", errors="replace")
        vs = struct.unpack("<I", d[ss+8:ss+12])[0]
        va = struct.unpack("<I", d[ss+12:ss+16])[0]
        rs = struct.unpack("<I", d[ss+16:ss+20])[0]
        ro = struct.unpack("<I", d[ss+20:ss+24])[0]
        secs.append((nm, va, vs, ro, rs))
        fl = "DATA" if ro > 0 else "NONE"
        print(f"  [{i}] {nm:8s} VA={hex(va):10s} VSz={hex(vs):10s} RO={hex(ro):8s} RSz={hex(rs):8s} {fl}")
    
    # ASCII strings
    print("\n[*] ASCII strings...")
    strs = []
    cur = bytearray()
    for b in d:
        if 0x20 <= b <= 0x7E: cur.append(b)
        else:
            if len(cur) >= 6: strs.append(cur.decode("ascii", errors="replace"))
            cur = bytearray()
    if len(cur) >= 6: strs.append(cur.decode("ascii", errors="replace"))
    with open(os.path.join(OUT, "strings_ascii.txt"), "w", encoding="utf-8") as f:
        for s in strs: f.write(s + "\n")
    print(f"  {len(strs)} strings")
    
    # License-related
    print("\n[*] License-related ASCII strings:")
    for s in strs:
        sl = s.lower()
        if any(k in sl for k in ["license","lic","key","auth","token","hwid","nerest","pem","cert"]):
            if len(s) < 500: print(f"    {s}")
    
    # UTF-16
    print("\n[*] UTF-16LE strings...")
    u16 = []
    i = 0
    while i < len(d) - 1:
        if d[i+1] == 0 and 0x20 <= d[i] <= 0x7E:
            st = i
            while i < len(d)-1 and d[i+1]==0 and 0x20<=d[i]<=0x7E: i+=2
            if (i-st)//2 >= 4: u16.append(d[st:i].decode("utf-16le", errors="ignore"))
        else: i+=1
    with open(os.path.join(OUT, "strings_utf16.txt"), "w", encoding="utf-8") as f:
        for s in u16: f.write(s + "\n")
    print(f"  {len(u16)} strings")
    
    # Raw patterns
    print("\n[*] Pattern search:")
    for pn, pp in [("nerest",b"nerest"),("license",b"license"),("verify",b"verify"),
                   ("tls_pat",bytes([0xBA,0x02,0,0,0])),("MZ",b"MZ")]:
        cnt=0; pos=0
        while True:
            idx = bytes(d).find(pp, pos)
            if idx == -1: break
            if cnt < 3:
                ctx = bytes(d[max(0,idx-12):idx+len(pp)+24])
                asc = "".join(chr(b) if 0x20<=b<=0x7E else "." for b in ctx)
                print(f"  {pn} @ {hex(idx)}: {asc}")
            cnt+=1; pos=idx+1
        print(f"    Total: {cnt}")
    
    # Extract sections
    print("\n[*] Sections with data:")
    for nm, va, vs, ro, rs in secs:
        if ro > 0 and rs > 0:
            sd = d[ro:ro+rs]
            op = os.path.join(OUT, f"sec_{nm.strip()}.bin")
            with open(op, "wb") as f: f.write(sd)
            strs2 = re.findall(rb"[\x20-\x7E]{6,}", sd)
            ks = [x.decode("ascii") for x in strs2 if any(k in x.decode("ascii",errors="ignore").lower() for k in ["license","key","lic","auth","token","hwid","nerest","pem","verify","nerest"])]
            print(f"  {nm}: {rs} bytes -> {os.path.basename(op)}" + (f"  K={ks[:5]}" if ks else ""))
    
    # Report
    with open(os.path.join(OUT, "report.txt"), "w") as f:
        f.write(f"NERESTPC Report\n{datetime.now()}\n{'='*60}\n\n")
        f.write(f"Binary: {len(d)} bytes\n\nSections:\n")
        for n,v,vs,r,rs in secs: f.write(f"  {n}: VA={hex(v)} VSize={hex(vs)} RawOff={hex(r)} RawSize={hex(rs)}\n")
        f.write(f"\nASCII: {len(strs)}\nUTF16: {len(u16)}\n\nC2 Domains:\n")
        for dm in DOMS: f.write(f"  {dm}\n")
        f.write(f"\nTLS Patch: {TLS_P} -> {TLS_R}\nWS GUID: {WSG}\n")
        f.write(f"\nBypass:\n")
        f.write(f"  1. Admin CMD\n")
        f.write(f"  2. python bypass_runner.py\n")
    
    print(f"\n[OK] Report: {os.path.join(OUT, 'report.txt')}")
    print(f"[OK] Output: {OUT}")

if __name__ == "__main__": main()

