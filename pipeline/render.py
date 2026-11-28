# render.py v7（2026-11-19 留存改版）— 舊版 v6 在 render_v6.py
# 用法：python3 pipeline/render.py <job 資料夾>    （COVER_ONLY=1 只輸出 cover.jpg）
# twinfo-reels（GitHub Actions）版：字型、logo、背景音樂都在 repo 的 assets/；系列集數只讀 meta.json 的 series（不讀 posted.json）
# v7 重點：
#  - 沒有靜態封面卡開場：第 0 幀就在動（照片快速推近＋鉤子大字砸進畫面＋震動），鉤子語音從 0 秒開始。
#  - 每 2–3 秒一次畫面變化（推近／平移／反向推拉＋閃切），段落之間快速橫移轉場。
#  - 字幕關鍵字反白強調（script 段落可加 "kw":["…"]；數字自動強調）。
#  - 片尾二選一壓在 2 秒內，最後 0.3 秒漸變回第 0 幀，可無縫循環。
#  - 固定 CTA 結尾段（追蹤 Taiwan INFO）2026-11-19 使用者要求預設保留；meta.json "end_cta": false 才略過。
#  - 片長目標 15–25 秒；超過 30 秒會印 WARNING（應在腳本階段砍）。
#  - 輸出 render_info.json（thumb_offset_ms：IG 封面幀位置，zernio_post.py 會讀）。
import os, sys, json, subprocess, re, math
from PIL import Image, ImageDraw, ImageFont, ImageFilter
W,H,FPS=1080,1920,30
BG=(245,243,239); FG=(36,36,36)
LIGHT=BG; DIM=(205,203,197)
HERE=os.path.dirname(os.path.abspath(__file__))
ASSETS=os.path.join(HERE,'..','assets')
SANS=ASSETS+'/fonts/NotoSansTC.ttf'; SERIF=ASSETS+'/fonts/NotoSerifTC.ttf'
_fc={}
def font(path,size,wght):
    k=(path,size,wght)
    if k not in _fc:
        f=ImageFont.truetype(path,size)
        try: f.set_variation_by_axes([wght])
        except Exception: pass
        _fc[k]=f
    return _fc[k]
F_sub=font(SANS,44,500); F_tag=font(SANS,36,700); F_small=font(SANS,28,400); F_date=font(SANS,32,500)
F_end1=font(SANS,64,700); F_end2=font(SANS,44,400)
os.chdir(sys.argv[1])
meta=json.load(open('meta.json'))
s_all=json.load(open('script.json'))
credit=meta.get('credits',{})
EN=meta.get('lang')=='en'
logo=Image.open(ASSETS+'/taiwaninfo_logo_official.png').convert('RGB')
isl=logo.crop((720,170,1200,970)).convert('L')
mask=isl.point(lambda v:255 if v<120 else 0)
def island(h,alpha,col=FG):
    m=mask.resize((int(mask.width*h/mask.height),h),Image.LANCZOS)
    return Image.new('RGB',m.size,col),m.point(lambda v:int(v*alpha))
wm,wma=island(1500,0.05)
wmL,wmLa=island(1500,0.06,LIGHT)
_lm=logo.convert('L').point(lambda v:255 if v<128 else 0)
_llc={}
def logo_light(sz):
    if sz not in _llc: _llc[sz]=(Image.new('RGB',(sz,sz),BG),_lm.resize((sz,sz),Image.LANCZOS))
    return _llc[sz]

# ---------- 系列集數 ----------
SERIES_NAME={'新聞':'今日焦點','科技':'台灣科技','歷史':'台灣歷史','history':'台灣歷史','冷知識':'台灣冷知識','trivia':'台灣冷知識'}
def series_label():
    # Actions 版：集數由 Hark 寫進 meta.json 的 series（例如「台灣冷知識 #11」）；run_job.py 會先檢查
    if meta.get('series'): return meta['series']
    print('WARNING: meta.json 沒有 series，右上角只顯示系列名')
    return 'Discover Taiwan' if EN else SERIES_NAME.get(meta.get('category','新聞'),'Discover Taiwan')
SERIES=series_label()

# ---------- 小工具 ----------
def ease(v): v=min(max(v,0),1); return 1-(1-v)**3
def back(v):
    v=min(max(v,0),1); c1=1.70158; c3=c1+1; return 1+c3*(v-1)**3+c1*(v-1)**2
def rounded(img,r):
    m=Image.new('L',img.size,0);ImageDraw.Draw(m).rounded_rectangle((0,0)+img.size,r,fill=255);return m
def fade_paste(c,layer,pos,alpha,mask=None):
    if alpha<=0: return
    m=mask if mask is not None else Image.new('L',layer.size,255)
    if alpha<1: m=m.point(lambda v:int(v*alpha))
    c.paste(layer,pos,m)
TOK=r"[A-Za-z0-9'’\-.,!?%$:;&/]+\s*|."
def wrap(text,f,maxw,d):
    lines=[];cur=''
    for ch in re.findall(TOK,text):
        if d.textlength(cur+ch,font=f)>maxw and cur:
            if ch.strip() and ch[0] in '，。、！？：；」）』,.!?' and len(cur)>1:
                lines.append(cur[:-1].rstrip());cur=cur[-1]+ch
            else:
                lines.append(cur.rstrip());cur=ch.lstrip()
        else: cur+=ch
    if cur: lines.append(cur)
    return lines
def fit_lines(text,path,sizes,maxw,maxlines,d,w=900):
    m=re.search(r'[，、：；]',text)
    if maxlines==2 and m and 3<=m.end()<len(text)-2:   # 有標點就先在標點後換行（避免把「還是」拆開）
        a,b=text[:m.end()],text[m.end():].strip()
        for sz in sizes:
            f=font(path,sz,w)
            if d.textlength(a,font=f)<=maxw and d.textlength(b,font=f)<=maxw: return f,sz,[a,b]
    for sz in sizes:
        f=font(path,sz,w); ls=wrap(text,f,maxw,d)
        if len(ls)<=maxlines and not (len(ls)>1 and len(ls[-1].strip())<2): return f,sz,ls
    return f,sz,ls[:maxlines]
_bgcache={}
def darkbg(n):
    if n not in _bgcache:
        im=Image.open('img/'+n).convert('RGB'); r=max(W/im.width,H/im.height)
        im=im.resize((int(im.width*r)+2,int(im.height*r)+2),Image.LANCZOS)
        im=im.crop(((im.width-W)//2,(im.height-H)//2,(im.width-W)//2+W,(im.height-H)//2+H))
        im=im.filter(ImageFilter.GaussianBlur(30))
        _bgcache[n]=Image.blend(im,Image.new('RGB',(W,H),FG),0.74)
    return _bgcache[n].copy()
BX,BY,BW,BH=0,600,1080,840   # 照片區
_src={}
def src(n):
    if n not in _src:
        im=Image.open('img/'+n).convert('RGB'); r=max(BW/im.width,BH/im.height)*1.02
        _src[n]=(im,r)
    return _src[n]
def photo(n,z,px=0.0,py=0.0):
    """z>=1 推近倍率，px/py 為平移（-1..1，受可移動範圍限制）"""
    im,r=src(n); cw,ch=BW/(r*z),BH/(r*z)
    mx,my=(im.width-cw)/2,(im.height-ch)/2
    cx=im.width/2+px*mx; cy=im.height/2+py*my
    box=(cx-cw/2,cy-ch/2,cx+cw/2,cy+ch/2)
    return im.resize((BW,BH),Image.BILINEAR,box=box)

# ---------- 段落與音訊 ----------
END_CTA=bool(meta.get('end_cta', True))  # 2026-11-19 使用者要求預設保留
s=[x for x in s_all if x.get('img') or x.get('poll') or END_CTA]
def probe(f): return float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',f]).strip())
os.makedirs('audio',exist_ok=True)
TRIM='silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.03,areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.08,areverse'
POLL_MAX=1.75
dur=[]
for x in s:
    a=f'audio/s{x["id"]}.wav'; b=f'audio/v7_{x["id"]}.wav'
    subprocess.run(['ffmpeg','-v','error','-y','-i',a,'-af',TRIM,'-ar','44100','-ac','1',b],check=True)
    d_=probe(b)
    if x.get('poll') and d_>POLL_MAX:
        tempo=min(d_/POLL_MAX,1.3)
        subprocess.run(['ffmpeg','-v','error','-y','-i',a,'-af',TRIM+f',atempo={tempo:.3f}','-ar','44100','-ac','1',b],check=True)
        d_=probe(b)
        if d_>POLL_MAX+0.05: print(f'WARNING: 二選一旁白 {d_:.2f}s 太長，請把 say 縮到 12 字內（英文約 6 個字）')
    dur.append(d_)
GAP=0.2; LOOP=0.3
seg=[]
for k,x in enumerate(s):
    if x.get('poll'): seg.append(min(max(dur[k]+0.2,1.6),2.0) if dur[k]<=1.8 else dur[k]+0.2)
    elif not x.get('img'): seg.append(dur[k]+0.6)
    else: seg.append(dur[k]+GAP)
COVER=float(meta.get('cover_sec',0))   # v7 預設 0：不再放靜態封面卡
_short=float(meta.get('min_sec',15.0))-sum(seg)   # 不到 15 秒：平均拉長內容段的停頓
_ix=[k for k,x in enumerate(s) if x.get('img')]
if _short>0 and _ix:
    for k in _ix: seg[k]+=_short/len(_ix)
total=sum(seg)
if total+COVER>30: print(f'WARNING: 片長 {total+COVER:.1f}s 超過 30 秒，請在腳本階段刪字（目標 15–25 秒）')
starts=[sum(seg[:k]) for k in range(len(seg))]

# ---------- 文字 ----------
def chunks(text):
    if EN:
        parts=[p.strip() for p in re.split(r'(?<=[,.!?;:])\s+',text) if p.strip()]
        out=[]
        for p in parts:
            cur=''
            for w in p.split():
                if len(cur)+len(w)+1>26 and cur: out.append(cur); cur=w
                else: cur=(cur+' '+w).strip()
            if cur: out.append(cur)
        return out
    parts=[p for p in re.split(r'(?<=[，。！？、])',text) if p]
    out=[];cur=''
    for p in parts:
        if len(cur)+len(p)<=12: cur+=p
        else:
            if cur: out.append(cur)
            cur=p
    if cur: out.append(cur)
    res=[]
    for q in out:   # 單一子句太長再切
        while len(q)>14: res.append(q[:12]); q=q[12:]
        res.append(q)
    return res
NUM=re.compile(r"(?:US\$|NT\$|\$)?[0-9][0-9,\.]*\s*(?:%|％|B|M|K|billion|million)?|[零〇一二兩三四五六七八九十百千萬億兆點]{2,}[%％倍億萬元年歲人家座]*")
def emph_mask(text,kws):
    m=[False]*len(text)
    for kw in kws or []:
        for mm in re.finditer(re.escape(kw),text):
            for j in range(mm.start(),mm.end()): m[j]=True
    for mm in NUM.finditer(text):
        if len(mm.group().strip())>=2:
            for j in range(mm.start(),mm.end()): m[j]=True
    return m
def caption_img(text,kws):
    """淺色字幕條（#F5F3EF 底、#242424 字），關鍵字反白（深底淺字）。回傳 image"""
    text=text.rstrip('，。、！？,.!?;:')
    Fc=font(SANS,60 if not EN else 56,900)
    d=ImageDraw.Draw(Image.new('RGB',(1,1)))
    em=emph_mask(text,kws); maxw=W-220
    toks=[(mm.start(),mm.group()) for mm in re.finditer(TOK,text)]
    lines=[[]]; cw=0
    for st,tk in toks:
        tw=d.textlength(tk,font=Fc)
        if cw+tw>maxw and lines[-1]:
            if tk[0] in '，。、！？：；」）』,.!?' and len(lines[-1])>1:
                last=lines[-1].pop(); lines.append([last]); cw=d.textlength(last[1],font=Fc)
            else: lines.append([]); cw=0
            if not tk.strip(): continue
        lines[-1].append((st,tk)); cw+=tw
    lh=88; bw=W-120; bh=len(lines)*lh+44; PAD=10
    im=Image.new('RGB',(bw,bh),LIGHT); dd=ImageDraw.Draw(im)
    y=22
    for ln in lines:
        ems=[any(em[st:st+len(tk.rstrip())] or [False]) for st,tk in ln]
        runs=[]   # (是否強調, [tokens])
        for e,tk in zip(ems,ln):
            if runs and runs[-1][0]==e: runs[-1][1].append(tk)
            else: runs.append((e,[tk]))
        lw=sum(d.textlength(tk,font=Fc) for _,tk in ln)+sum(2*PAD for e,_ in runs if e)
        x=(bw-lw)/2
        for e,toks_ in runs:
            txt=''.join(tk for _,tk in toks_).rstrip(); rw=d.textlength(''.join(tk for _,tk in toks_),font=Fc)
            if e:
                dd.rounded_rectangle((x,y+6,x+d.textlength(txt,font=Fc)+2*PAD,y+lh-6),10,fill=FG)
                dd.text((x+PAD,y+lh/2),txt,font=Fc,fill=LIGHT,anchor='lm'); x+=rw+2*PAD
            else:
                dd.text((x,y+lh/2),txt,font=Fc,fill=FG,anchor='lm'); x+=rw
        y+=lh
    return im
_capc={}
def caption_cached(k,text,kws):
    key=(k,text)
    if key not in _capc: _capc[key]=caption_img(text,kws)
    return _capc[key]
def hook_word(x):
    if x.get('hook'): return x['hook']
    if meta.get('hook'): return meta['hook']
    for t in (x.get('sub',''),x.get('title','')):
        mm=re.search(r"[0-9][0-9,\.]*\s*(?:%|％|倍|萬|億|兆|年|歲|人|元|座|家)*",t or '')
        if mm and len(mm.group())>=2: return mm.group().strip()
    tt=(x.get('title') or '').strip()   # 沒有數字：用第一段短標題當砸進畫面的關鍵字
    if tt and tt!=x.get('_headline') and (len(tt)<=8 or (EN and len(tt)<=16)): return tt
    return None

# ---------- 畫面元件 ----------
def header(c,d,dark=True):
    lg,lm=logo_light(140); c.paste(lg,(44,44),lm)
    Fs=font(SANS,32,700); tw=d.textlength(SERIES,font=Fs)
    d.rounded_rectangle((W-56-tw-48,70,W-56,128),29,fill=LIGHT)
    d.text((W-56-24-tw/2,99),SERIES,font=Fs,fill=FG,anchor='mm')
    d.text((W-56,170),meta['date'],font=F_small,fill=DIM,anchor='rm')
def title_block(c,d,x,lt,i):
    y=230
    if x.get('tag'):
        ta=back(lt/0.18); tw=d.textlength(x['tag'],font=F_tag)
        tl=Image.new('RGB',(int(tw+60),64),FG); td=ImageDraw.Draw(tl)
        td.rounded_rectangle((0,0,tw+56,60),30,outline=LIGHT,width=3); td.text((28,30),x['tag'],font=F_tag,fill=LIGHT,anchor='lm')
        sc=max(ta,0.05); tl2=tl.resize((max(1,int(tl.width*sc)),max(1,int(tl.height*sc))))
        fade_paste(c,tl2,(60,y),min(lt/0.1+0.3,1),rounded(tl2,int(30*sc)))
    y+=84
    title=x.get('_headline') or x.get('title','')
    if not title: return
    Ft,sz,lines=fit_lines(title,SERIF,(104,96,88,80),W-120,2,d)
    # 標題砸進：由 1.3 倍縮回，0.15 秒
    v=back(lt/0.16) if i>0 else 1.0
    lh=int(sz*1.18); th=lh*len(lines)
    tl=Image.new('RGBA',(W,th+20),(0,0,0,0)); td=ImageDraw.Draw(tl)
    yy=0
    for ln in lines:
        td.text((60,yy),ln,font=Ft,fill=LIGHT+(255,),stroke_width=3,stroke_fill=FG+(255,)); yy+=lh
    if i==0: sc=1.0
    else: sc=1.0+0.3*(1-v) if v<1 else 1.0
    if abs(sc-1)>0.005:
        tl=tl.resize((int(W*sc),int((th+20)*sc)),Image.BILINEAR)
    a=min(1,lt/0.08+0.35) if i>0 else 1.0
    if a<1:
        al=tl.split()[3].point(lambda p:int(p*a)); tl.putalpha(al)
    c.paste(tl,(int(-(tl.width-W)*0.05),y-int((tl.height-th-20)/2)),tl)
    y+=th+6
    if x.get('sub') and BY-y>=72 and not x.get('_hook'):
        sv=ease((lt-0.12)/0.2) if i>0 else 1
        d.text((60-int((1-sv)*60),y+4),x['sub'],font=F_sub,fill=DIM)

def cut_params(i,lt,L):
    """每 2–3 秒一次畫面變化：回傳 (z,px,py,flash)"""
    n=max(1,round(L/2.4)); CL=L/n; ci=min(int(lt/CL),n-1); u=(lt-ci*CL)/CL
    mode=(i+ci)%3
    if i==0 and ci==0:   # 鉤子：快速推近
        z=1.0+0.32*ease(lt/0.9)+0.04*u; px=-0.25+0.25*ease(lt/0.9); py=0
    elif mode==0: z=1.06+0.22*ease(u*1.4); px=0.3*(1 if i%2 else -1)*(1-u); py=0
    elif mode==1: z=1.3; px=-0.85+1.7*u if (i+ci)%2 else 0.85-1.7*u; py=0.2
    else: z=1.5-0.3*ease(u*1.3); px=0; py=-0.15
    flash=(ci>0 and lt-ci*CL<0.1)
    return z,px,py,flash,(lt-ci*CL)

def shake(lt,t0,t1,amp=18):
    if t0<=lt<t1:
        k=(lt-t0)/(t1-t0); a=amp*(1-k)
        return int(a*math.sin(lt*90)),int(a*0.6*math.cos(lt*77))
    return 0,0

def poll_panel(c,d,opts,lt,y0):
    Fo=font(SERIF,76,900)
    for k,o in enumerate(opts[:2]):
        v=back((lt-k*0.1)/0.18)
        if v<=0: continue
        bw,bh=960,220; card=Image.new('RGB',(bw,bh),LIGHT if k==0 else FG); cd=ImageDraw.Draw(card)
        cd.rounded_rectangle((0,0,bw-1,bh-1),28,outline=LIGHT,width=5,fill=LIGHT if k==0 else FG)
        col=FG if k==0 else LIGHT
        cd.text((64,bh/2),'AB'[k],font=font(SANS,96,900),fill=col,anchor='lm')
        cd.text((bw/2+40,bh/2),o,font=Fo,fill=col,anchor='mm')
        sc=max(0.05,1.35-0.35*v); card2=card.resize((int(bw*sc),int(bh*sc)))
        fade_paste(c,card2,(int(W/2-card2.width/2),int(y0+k*280+bh/2-card2.height/2)),min(lt/0.08+0.2,1),rounded(card2,int(28*sc)))
    d.text((W/2,y0+250),'VS',font=font(SANS,40,900),fill=LIGHT,anchor='mm')

def caption_layer(c,d,i,x,lt,y0):
    ch_=chunks(x['say']); n=sum(len(q) for q in ch_); acc=0; cur=ch_[-1]; cstart=0
    spoken=dur[i]
    for q in ch_:
        if lt<=spoken*(acc+len(q))/n: cur=q; cstart=spoken*acc/n; break
        acc+=len(q)
    kws=list(x.get('kw',[]))+([x['_hook']] if x.get('_hook') else [])
    cl=caption_cached(i,cur,kws)
    pv=back((lt-cstart)/0.14); sc=0.78+0.22*pv
    cl2=cl.resize((max(1,int(cl.width*sc)),max(1,int(cl.height*sc))),Image.BILINEAR)
    fade_paste(c,cl2,(int(W/2-cl2.width/2),int(y0+cl.height/2-cl2.height/2)),1.0,rounded(cl2,int(22*sc)))
    sec=x.get('zh') if EN else x.get('en')
    if sec:
        F_en=font(SANS,36,500); ey=y0+cl.height+22
        for ln in wrap(sec,F_en,W-160,d)[:2]:
            d.text((W/2,ey),ln,font=F_en,fill=DIM,anchor='mt'); ey+=48

def hook_slam(c,word,lt):
    """大數字／關鍵字砸進畫面：第 0 幀就在畫面上（2.2 倍），0.22 秒內砸到定位"""
    d0=ImageDraw.Draw(c)
    Fh,sz,_=fit_lines(word,SERIF,(250,220,190,160,130,112,96,84),W-160,1,d0)
    tw=d0.textlength(word,font=Fh)
    lay=Image.new('RGBA',(int(tw+80),int(sz*1.5)),(0,0,0,0)); ld=ImageDraw.Draw(lay)
    ld.text((40,lay.height/2),word,font=Fh,fill=LIGHT+(255,),anchor='lm',stroke_width=12,stroke_fill=FG+(255,))
    v=ease(lt/0.22); sc=1.8-0.8*v
    if lt>0.22: sc=1.0+0.03*math.sin((lt-0.22)*6)
    l2=lay.resize((max(1,int(lay.width*sc)),max(1,int(lay.height*sc))),Image.BILINEAR)
    cy=BY+BH*0.5
    c.paste(l2,(int(W/2-l2.width/2),int(cy-l2.height/2)),l2)

def scene(i,x,lt,L):
    poll=bool(x.get('poll'))
    if poll:
        c=Image.new('RGB',(W,H),FG); c.paste(wmL,(W-wmL.width+330,250),wmLa)
    else: c=darkbg(x['img'])
    d=ImageDraw.Draw(c)
    if not poll:
        z,px,py,flash,cl=cut_params(i,lt,L)
        ph=photo(x['img'],z,px,py)
        sx,sy=shake(lt,0.2,0.42) if i==0 else (0,0)
        ox=0
        if i>0 and lt<0.14: ox=int(W*0.35*(1-ease(lt/0.14)))   # 段落轉場：快速橫移
        c.paste(ph,(BX+ox+sx,BY+sy))
        if flash: fade_paste(c,Image.new('RGB',(BW,BH),LIGHT),(BX,BY),0.55*(1-cl/0.1))
        cr=credit.get(x['img'],'')
        if cr: d.text((W-24,BY+BH-14),cr,font=F_small,fill=LIGHT,anchor='rb',stroke_width=2,stroke_fill=FG)
        if x.get('_hook') and lt<L: hook_slam(c,x['_hook'],lt)
    header(c,d)
    title_block(c,d,x,lt,i)
    if poll:
        poll_panel(c,d,x['poll'],lt,760)
        d.text((W/2,1300),'留言選 A 或 B' if not EN else 'Comment A or B',font=font(SANS,44,700),fill=LIGHT,anchor='mm')
        d.text((W/2,1372),'追蹤 @taiwan.info' if not EN else 'Follow @taiwan.info',font=font(SANS,34,500),fill=DIM,anchor='mm')
        caption_layer(c,d,i,x,lt,1480)
    else:
        caption_layer(c,d,i,x,lt,BY+BH+40)
    return c

x_end_en=None
def base(t):
    c=Image.new('RGB',(W,H),BG); c.paste(wm,(W-wm.width+330,250),wma); return c
def endcard(lt):
    c=base(0); d=ImageDraw.Draw(c)
    a=min(lt/0.3,1); s_=int(560+60*(1-a))
    c.paste(logo.resize((s_,s_),Image.LANCZOS),((W-s_)//2,360))
    d.text((W/2,1170),'@taiwan.info',font=F_end1,fill=FG,anchor='mm')
    d.text((W/2,1260),'twinfo.huhm.cc',font=F_end2,fill=FG,anchor='mm')
    d.text((W/2,1400),('Discover Taiwan, every day.' if EN else '每天帶你看懂台灣'),font=F_sub,fill=FG,anchor='mm')
    return c

def cover():   # cover.jpg（網站／YouTube 備用縮圖）；與 v6 相同設計
    x0=next((x for x in s_all if x.get('img')),s_all[0])
    if x0.get('img'):
        im=Image.open('img/'+x0['img']).convert('RGB'); r=max(W/im.width,H/im.height)
        im=im.resize((int(im.width*r)+2,int(im.height*r)+2),Image.LANCZOS)
        c=im.crop(((im.width-W)//2,(im.height-H)//2,(im.width-W)//2+W,(im.height-H)//2+H))
        g=Image.new('L',(1,H))
        for yy in range(H): g.putpixel((0,yy),int(255*min(1,max(0.30,(yy-500)/900*0.95+0.30))))
        c=Image.composite(Image.new('RGB',(W,H),FG),c,g.resize((W,H)))
    else: c=Image.new('RGB',(W,H),FG)
    d=ImageDraw.Draw(c); header(c,d)
    title=meta.get('cover_title',x0.get('title',''))
    Fc,sz,lines=fit_lines(title,SERIF,(150,132,118,104,92),W-120,3,d)
    lh=int(sz*1.2); y=1500-len(lines)*lh
    tag=meta.get('cover_tag',x0.get('tag',''))
    if tag:
        Ft=font(SANS,42,700); tw=d.textlength(tag,font=Ft)
        d.rounded_rectangle((60,y-110,60+tw+64,y-36),37,fill=LIGHT); d.text((92,y-73),tag,font=Ft,fill=FG,anchor='lm')
    for ln in lines:
        d.text((60,y),ln,font=Fc,fill=LIGHT); y+=lh
    d.rectangle((60,y+20,260,y+30),fill=LIGHT); y+=70
    sub=meta.get('cover_sub') or (x0.get('en') if not EN else x0.get('title')) or x0.get('sub','')
    Fs=font(SANS,40,500)
    for ln in wrap(sub,Fs,W-120,d)[:2]:
        d.text((60,y),ln,font=Fs,fill=DIM); y+=54
    cr=credit.get(x0.get('img') or '','')
    if cr: d.text((W-60,H-60),cr,font=F_small,fill=DIM,anchor='rb')
    return c

# 鉤子段：標題用 cover_title（懸念問句），大字用 hook
if s and s[0].get('img'):
    s[0]=dict(s[0]); s[0]['_headline']=meta.get('hook_title') or meta.get('cover_title') or s[0].get('title')
    s[0]['_hook']=hook_word(s[0])

_cv=cover(); _cv.save('cover.jpg',quality=92)
if os.environ.get('COVER_ONLY'): sys.exit(0)
p=subprocess.Popen(['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgb24','-s',f'{W}x{H}','-r',str(FPS),'-i','-',
   '-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p','video.mp4'],stdin=subprocess.PIPE)
for _ in range(int(COVER*FPS)): p.stdin.write(_cv.tobytes())
first=scene(0,s[0],0.0,seg[0]) if (s[0].get('img') or s[0].get('poll')) else endcard(0)
THUMB=0.8 if s[0].get('img') else 0.0
nf=int(round(total*FPS))
PREV={int((starts[k]+min(1.0,seg[k]*0.5))*FPS) for k in range(len(starts))}
for f in range(nf):
    t=f/FPS
    i=max(k for k in range(len(seg)) if starts[k]<=t+1e-9)
    lt=t-starts[i]; x=s[i]
    fr=scene(i,x,lt,seg[i]) if (x.get('img') or x.get('poll')) else endcard(lt)
    rem=total-t
    if rem<=LOOP:   # 循環：最後 0.3 秒漸變回第 0 幀
        fr=Image.blend(fr,first,ease(1-(rem-1/FPS)/LOOP))
    dd=ImageDraw.Draw(fr); dd.rectangle((0,H-10,int(W*t/total),H),fill=LIGHT)
    if f in PREV: fr.save(f'preview_{f}.png')
    if abs(t-THUMB)<0.5/FPS: fr.save('thumb_frame.jpg',quality=92)
    p.stdin.write(fr.tobytes())
p.stdin.close(); p.wait()
# 音訊
filt=''.join(f'[{k}:a]apad=pad_dur={max(0,seg[k]-dur[k]):.3f}[p{k}];' for k in range(len(s)))+''.join(f'[p{k}]' for k in range(len(s)))+f'concat=n={len(s)}:v=0:a=1[out]'
cmd=['ffmpeg','-v','error','-y']+sum([['-i',f'audio/v7_{x["id"]}.wav'] for x in s],[])+['-filter_complex',filt,'-map','[out]','audio_full.wav']
subprocess.run(cmd,check=True)
if COVER>0:
    _ms=int(COVER*1000); subprocess.run(['ffmpeg','-v','error','-y','-i','audio_full.wav','-af',f'adelay=delays={_ms}:all=1','audio_d.wav'],check=True); os.replace('audio_d.wav','audio_full.wav')
total+=COVER
# 背景音樂（同 v6）：pipeline/bgm/ 原創輕音樂，-20dB＋ducking；v7 淡入縮短為 0.3 秒、淡出 0.3 秒以利循環
import glob as _g, zlib as _z
_bgms=sorted(_g.glob(os.path.join(ASSETS,'bgm','*.flac'))+_g.glob(os.path.join(ASSETS,'bgm','*.wav')))
if _bgms and meta.get('bgm')!='none':
    _b=next((b for b in _bgms if os.path.basename(b).startswith(meta.get('bgm','#'))), _bgms[_z.crc32(meta['out'].encode())%len(_bgms)])
    _fo=max(0,total-0.4)
    _fc=(f"[1:a]loudnorm=I=-15:TP=-1.5:LRA=11,aformat=sample_rates=44100:channel_layouts=stereo,asplit=2[v][sc];"
         f"[2:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={float(meta.get('bgm_vol',0.09))},afade=t=in:d=0.3,afade=t=out:st={_fo:.2f}:d=0.4[m];"
         f"[m][sc]sidechaincompress=threshold=0.03:ratio=4:attack=30:release=600[md];"
         f"[v][md]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.89[a]")
    subprocess.run(['ffmpeg','-v','error','-y','-i','video.mp4','-i','audio_full.wav','-stream_loop','-1','-i',_b,'-filter_complex',_fc,'-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-b:a','160k','-shortest','-movflags','+faststart',meta['out']],check=True)
    print('bgm',os.path.basename(_b))
else:
    subprocess.run(['ffmpeg','-v','error','-y','-i','video.mp4','-i','audio_full.wav','-c:v','copy','-c:a','aac','-b:a','160k','-af','loudnorm=I=-14:TP=-1:LRA=11','-shortest','-movflags','+faststart',meta['out']],check=True)
json.dump({'render':'v7','duration':round(total,2),'thumb_offset_ms':int((THUMB+COVER)*1000),'segments':len(s)},open('render_info.json','w'))
print('total',round(total,2))
