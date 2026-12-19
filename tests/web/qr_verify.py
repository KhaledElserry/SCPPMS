"""Independent QR reader used only by the tests: reads the format info, removes the mask, collects the
codewords, checks every Reed-Solomon block and returns the text. It shares no code with static/qr.js."""
"""Independent QR check: read format info, unmask, collect codewords, check Reed-Solomon syndromes, parse text."""
import json
EXP=[0]*512; LOG=[0]*256; x=1
for i in range(255):
    EXP[i]=x; LOG[x]=i; x<<=1
    if x&256: x^=0x11d
for i in range(255,512): EXP[i]=EXP[i-255]
def gm(a,b): return EXP[LOG[a]+LOG[b]] if a and b else 0
BL={1:(10,[(1,16)]),2:(16,[(1,28)]),3:(26,[(1,44)]),4:(18,[(2,32)]),5:(24,[(2,43)]),6:(16,[(4,27)]),7:(18,[(4,31)]),8:(22,[(2,38),(2,39)]),9:(22,[(3,36),(2,37)]),10:(26,[(4,43),(1,44)])}
AL={1:[],2:[6,18],3:[6,22],4:[6,26],5:[6,30],6:[6,34],7:[6,22,38],8:[6,24,42],9:[6,26,46],10:[6,28,50]}
MASK=[lambda r,c:(r+c)%2==0,lambda r,c:r%2==0,lambda r,c:c%3==0,lambda r,c:(r+c)%3==0,lambda r,c:(r//2+c//3)%2==0,lambda r,c:(r*c)%2+(r*c)%3==0,lambda r,c:((r*c)%2+(r*c)%3)%2==0,lambda r,c:((r+c)%2+(r*c)%3)%2==0]
def valid_formats():
    out={}
    for d in range(32):
        rem=d<<10
        for i in range(14,9,-1):
            if rem>>i&1: rem^=0x537<<(i-10)
        out[((d<<10)|rem)^0x5412]=d
    return out
FMT=valid_formats()
def verify(m):
    n=len(m); v=(n-17)//4
    # format copy 1 and copy 2 must agree and be valid
    bits1=[m[i][8] for i in range(6)]+[m[7][8],m[8][8],m[8][7]]+[m[8][14-i] for i in range(9,15)]
    f1=sum(b<<i for i,b in enumerate(bits1))
    bits2=[m[8][n-1-i] for i in range(8)]+[m[n-15+i][8] for i in range(8,15)]
    f2=sum(b<<i for i,b in enumerate(bits2))
    assert f1==f2 and f1 in FMT,"format"
    d=FMT[f1]; assert d>>3==0,"EC level"; mask=d&7
    fn=[[False]*n for _ in range(n)]
    def box(r0,c0,h,w):
        for r in range(r0,r0+h):
            for c in range(c0,c0+w):
                if 0<=r<n and 0<=c<n: fn[r][c]=True
    box(0,0,9,9); box(0,n-8,9,8); box(n-8,0,8,9)
    for i in range(n): fn[6][i]=fn[i][6]=True
    for r in AL[v]:
        for c in AL[v]:
            if (r==6 and c==6) or (r==6 and c==n-7) or (r==n-7 and c==6): continue
            box(r-2,c-2,5,5)
    if v>=7: box(0,n-11,6,3); box(n-11,0,3,6)
    bits=[];up=True;col=n-1
    while col>0:
        if col==6: col=5
        for i in range(n):
            r=n-1-i if up else i
            for c in (col,col-1):
                if fn[r][c]: continue
                bits.append(m[r][c]^(1 if MASK[mask](r,c) else 0))
        up=not up; col-=2
    cw=[int("".join(map(str,bits[i:i+8])),2) for i in range(0,len(bits)-len(bits)%8,8)]
    ec,groups=BL[v]; blocks=[]; 
    sizes=[k for cnt,k in groups for _ in range(cnt)]
    total=sum(sizes)+ec*len(sizes); cw=cw[:total]
    data_blocks=[[] for _ in sizes]; pos=0
    for i in range(max(sizes)):
        for b,k in enumerate(sizes):
            if i<k: data_blocks[b].append(cw[pos]); pos+=1
    ecb=[[] for _ in sizes]
    for i in range(ec):
        for b in range(len(sizes)): ecb[b].append(cw[pos]); pos+=1
    for b in range(len(sizes)):
        word=data_blocks[b]+ecb[b]
        for j in range(ec):                       # syndromes S_j = word(alpha^j) must all be 0
            s=0
            for c in word: s=gm(s,EXP[j])^c
            assert s==0,f"RS syndrome block {b}"
    stream="".join(f"{c:08b}" for blk in data_blocks for c in blk)
    assert stream[:4]=="0100","mode"
    cnt_len=8 if v<10 else 16; L=int(stream[4:4+cnt_len],2)
    body=stream[4+cnt_len:4+cnt_len+8*L]
    return bytes(int(body[i:i+8],2) for i in range(0,len(body),8)).decode()
