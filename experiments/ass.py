"""One line of words -> ASS, the way Cutwillow would write it."""
def t(s):
    c=round(s*100);return f"{c//360000}:{c//6000%60:02d}:{c//100%60:02d}.{c%100:02d}"
def col(h): return f"&H{h[5:7]}{h[3:5]}{h[1:3]}&".upper().replace("&H","&H")
MOVE={"none":"","fade":r"\fad(140,100)","pop":r"\fscx70\fscy70\t(0,90,\fscx106\fscy106)\t(90,160,\fscx100\fscy100)\fad(50,0)","slide":None}
def ass(lines,W,H,s):
    big=round(min(W,H)*s["size"]); al={"bottom":2,"middle":5,"top":8}[s.get("place","bottom")]; mv=round(H*(.07 if W>H else .16)); bw=s.get("outline",.07)*big
    band=s.get("band"); up=(lambda x:x.upper()) if s.get("caps") else (lambda x:x)
    st=lambda n,bs,out,sh,oc:f"Style: {n},{s['font']},{big},{'&H00'+col(s['color'])[2:-1]},&H00FFFFFF,{oc},&H00000000,0,0,0,0,100,100,0,0,{bs},{out:.1f},{sh:.1f},{al},{W//16},{W//16},{mv},-1\n"
    o=("[Script Info]\nScriptType: v4.00+\n"f"PlayResX: {W}\nPlayResY: {H}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
       +st("C",1,bw,big*s.get("shadow",.03),"&H00000000")+st("B",3,big*.1,0,"&H00"+col(s.get("accent","#a9d46f"))[2:-1])+st("K",3,big*.16,0,"&H50101010")
       +"\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    ev=lambda l,a,b,sty,x:f"Dialogue: {l},{t(a)},{t(b)},{sty},,0,0,0,,{x}\n"
    A,C=col(s.get("accent","#a9d46f")),col(s["color"]); how=s["words"]
    for ws in lines:
        a,b=ws[0][1],ws[-1][2]; ms=lambda x:round((x-a)*1000); nxt=[w[1] for w in ws[1:]]+[b]
        en=MOVE[s.get("move","none")]
        if en is None: en=rf"\move({W//2},{H-mv+big//2},{W//2},{H-mv},0,130)\fad(110,80)"
        en="{"+en+"}" if en else ""
        if how=="one":
            for w,e in zip(ws,nxt): o+=ev(1,w[1],min(e,w[2]+.25),"C",en+up(w[0]))
            continue
        if band: o+=ev(0,a,b,"K",en+r"{\1a&HFF&}"+up(" ".join(w[0] for w in ws)))
        if how=="box": o+=ev(0,a,b,"B",en+r"{\1a&HFF&\3a&HFF&}"+" ".join(rf"{{\3a&HFF&\t({ms(w[1])},{ms(w[1])+1},\3a&H00&)\t({ms(e)},{ms(e)+1},\3a&HFF&)}}{up(w[0])}{{\3a&HFF&}}" for w,e in zip(ws,nxt)))
        if how=="color": x=" ".join(rf"{{\1c{C}\t({ms(w[1])},{ms(w[1])+50},\1c{A})\t({ms(e)},{ms(e)+50},\1c{C})}}{up(w[0])}" for w,e in zip(ws,nxt))
        elif how=="build": x=" ".join(rf"{{\alpha&HFF&\t({ms(w[1])},{ms(w[1])+70},\alpha&H00&)}}{up(w[0])}" for w in ws)
        else: x=up(" ".join(w[0] for w in ws))
        o+=ev(1,a,b,"C",en+x)
    return o
STYLES={
 "Plain":dict(font="Segoe UI",color="#ffffff",size=.076,words="line",move="none"),
 "Calm":dict(font="CW Poppins",color="#ffffff",size=.066,words="line",move="fade",band=1,outline=0,shadow=0),
 "Highlight":dict(font="CW Montserrat",color="#ffffff",accent="#ffd84d",size=.082,words="color",move="none"),
 "Box":dict(font="CW Montserrat",color="#ffffff",accent="#2f8f5b",size=.078,words="box",move="none",outline=.05),
 "One word":dict(font="CW Anton",color="#ffffff",size=.15,words="one",move="pop",caps=1,place="middle"),
 "Build up":dict(font="CW Baloo",color="#ffffff",size=.096,words="build",move="none"),
}
SAY=[[("We",.3,.5),("left",.5,.8),("the",.8,.95),("harbour",.95,1.5),("before",1.6,2.0),("sunset.",2.0,2.7)],[("The",3.0,3.2),("water",3.2,3.6),("was",3.6,3.8),("so",3.8,4.15),("still.",4.15,4.9)]]
AR=[[("غادرنا",.3,.8),("الميناء",.8,1.5),("قبل",1.5,1.9),("الغروب.",1.9,2.7)],[("كان",3,3.4),("الماء",3.4,4),("هادئا.",4,4.9)]]
