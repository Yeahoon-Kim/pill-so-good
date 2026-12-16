/* Animated cards for shots 2 (title), 3 (architecture), 12a (numbers), 14 (personal: life rhythm + digest) and 13 (end).
   Same contract as SCENES.intro: SCENES.x(root, D, C) builds the scene and returns f(t) that draws time t.
   C = phrase start times of the shot's narration (scripts/voice.py), so motion lands on the words.
   Palette and logo follow the explainer cover (submission/explainer/index.html). */
const P={g:'#1f6b62',g2:'#164f48',g3:'#2f8a7d',mint:'#e4f1ee',ink:'#14201d',sub:'#56605c',line:'#dcdfdb',
  amb:'#94600a',ambbg:'#fdf2dc',red:'#b0281f',redbg:'#fbe8e5',blue:'#2457a6',bluebg:'#e8eefa',cream:'#f6f5f0'};
const GITHUB=new URLSearchParams(location.search).get('gh')||'github.com/Yeahoon-Kim/pill-so-good';
let _lid=0;
function logoSVG(fill='#fff'){const id='lg'+(_lid++);return `<svg viewBox="0 0 120 64" style="position:static;width:100%;height:auto;display:block"><defs><mask id="${id}"><rect width="120" height="64" fill="#fff"/><circle cx="45" cy="18" r="7" fill="#000"/><circle cx="75" cy="18" r="7" fill="#000"/><circle cx="60" cy="34" r="17" fill="#000"/><path d="M49 47l-5 7M71 47l5 7" stroke="#000" stroke-width="4.5" stroke-linecap="round"/><path d="M60 34V24M60 34l7 4" stroke="#fff" stroke-width="3.4" stroke-linecap="round"/><circle cx="60" cy="34" r="2.4" fill="#fff"/></mask></defs><rect x="2" y="2" width="116" height="60" rx="30" fill="${fill}" mask="url(#${id})"/></svg>`}
const cue=(C,i,d)=>C[i]!==undefined?C[i]:d;
function show(el,u,dy=40,sc=0){el.style.opacity=clamp(u).toFixed(3);el.style.transform=`translateY(${((1-E.out(clamp(u)))*dy).toFixed(1)}px) scale(${(1-sc*(1-E.back(clamp(u)))).toFixed(4)})`}
/* soft drifting pills in the background: the shared motif of every card */
function drift(root,n,seed,colors,alpha=.13){
  const svg=svgEl('svg',{viewBox:'0 0 1920 1080'},root);const r=rnd(seed);
  const ps=[...Array(n)].map(()=>{const g=G(svg,pillSVG(colors[Math.floor(r()*colors.length)],colors[Math.floor(r()*colors.length)],70+r()*60,22+r()*10));g.style.opacity=alpha;
    return {g,x:r()*1920,y:r()*1080,vx:(r()-.5)*24,vy:-8-r()*18,rot:r()*360,vr:(r()-.5)*14}});
  return t=>ps.forEach(p=>{let y=((p.y+p.vy*t)%1180+1180)%1180-50;tf(p.g,(p.x+p.vx*t+1920)%1920,y,1,p.rot+p.vr*t)});
}

/* ---------------------------------- shot 2: title + what it is ---------------------------------- */
SCENES.title=function(root,D,C){
  root.style.background=P.g;
  const bg=drift(root,16,7,['#2f8a7d','#3f9c8e','#17564e','#e4f1ee'],.18);
  const logo=div(root,'left:760px;top:250px;width:400px','');logo.innerHTML=logoSVG('#fff');
  const ttl=div(root,'left:0;top:520px;width:1920px;text-align:center;color:#fff;font-size:120px;font-weight:900;letter-spacing:-3px','Pill so good');
  const sub=div(root,'left:0;top:690px;width:1920px;text-align:center;color:#cfe8e2;font-size:44px;font-weight:700',
    '처방약과 영양제가 부딪히는지 대신 확인하는 비서');
  // feature chips (phrase 2)
  const feats=[['약 × 영양제','상호작용 점검'],['복용 시간','다시 짜기'],['알림','필요할 때만']];
  const chips=feats.map((f,i)=>div(root,`left:${330+i*440}px;top:780px;width:380px;height:130px;border-radius:24px;background:#fff;box-shadow:0 14px 40px rgba(0,0,0,.18);text-align:center;padding-top:22px`,
    `<div style="font-size:42px;font-weight:900;color:${P.g}">${f[0]}</div><div style="font-size:30px;color:${P.sub};margin-top:6px">${f[1]}</div>`));
  // memory (phrases 3-4): items fly into a "기억" box
  const mem=div(root,'left:660px;top:250px;width:600px;height:330px;border-radius:36px;background:rgba(255,255,255,.1);border:4px dashed rgba(255,255,255,.55)',
    '<div style="position:absolute;left:0;right:0;top:110px;text-align:center;color:#fff;font-size:76px;font-weight:900">기억</div><div style="position:absolute;left:0;right:0;top:215px;text-align:center;color:#cfe8e2;font-size:32px">그래서 같은 말을 두 번 하지 않는다</div>');
  const items=[['복용 여부',P.ambbg,P.amb],['남은 재고',P.bluebg,P.blue],['제안한 것',P.mint,P.g],['사용자의 판단',P.redbg,P.red]];
  const its=items.map(([w,b,c])=>div(root,`left:0;top:0;padding:18px 34px;border-radius:999px;background:${b};color:${c};font-size:40px;font-weight:900;white-space:nowrap;box-shadow:0 10px 30px rgba(0,0,0,.18)`,w));
  const from=[[-200,330],[-200,500],[2120,330],[2120,500]], to=[[470,340],[470,490],[1450,340],[1450,490]];
  // product screen (phrase 5)
  const scr=div(root,`left:260px;top:140px;width:1400px;height:820px;border-radius:28px;background:#fff;box-shadow:0 30px 80px rgba(0,0,0,.35);overflow:hidden`,
    `<div style="height:56px;background:#eceae4;display:flex;align-items:center;gap:12px;padding-left:24px"><i style="width:18px;height:18px;border-radius:50%;background:#e2685d;display:inline-block"></i><i style="width:18px;height:18px;border-radius:50%;background:#e6b74a;display:inline-block"></i><i style="width:18px;height:18px;border-radius:50%;background:#5fb672;display:inline-block"></i><span style="margin-left:20px;font-size:24px;color:${P.sub}">localhost:8765 · Pill so good</span></div>
     <img src="../../submission/video/cards/02b_screen.png" style="width:1400px;display:block">`);
  const tag=div(root,`left:0;top:985px;width:1920px;text-align:center;color:#fff;font-size:46px;font-weight:900`,'필요할 때만 말을 거는 비서');
  const c1=cue(C,1,3.6),c2=cue(C,2,8.7),c3=cue(C,3,11.7),c4=cue(C,4,14.2);
  return t=>{
    bg(t);
    // title block: in at start, lifts up at c1, leaves at c2
    const lift=E.io(seg(t,c1-.2,c1+.6)), gone=E.io(seg(t,c2-.4,c2+.2));
    const li=E.spring(seg(t,.0,1.0));
    logo.style.transform=`translateY(${(-160*lift-40*(1-li)).toFixed(1)}px) scale(${(0.4+0.6*li)*(1-0.3*lift)})`;
    logo.style.opacity=(clamp(seg(t,0,.3))*(1-gone)).toFixed(3);
    show(ttl,seg(t,.35,1.1),60);ttl.style.transform+=` translateY(${-200*lift}px)`;ttl.style.opacity=(clamp(seg(t,.35,1.1))*(1-gone)).toFixed(3);
    show(sub,seg(t,c1+.1,c1+.8),30);sub.style.transform+=` translateY(${-140}px)`;sub.style.opacity=(clamp(seg(t,c1+.1,c1+.8))*(1-gone)).toFixed(3);
    chips.forEach((ch,i)=>{const u=seg(t,c1+.9+i*.9,c1+1.6+i*.9);show(ch,u,60,.15);ch.style.opacity=(clamp(u)*(1-gone)).toFixed(3)});
    // memory
    const mIn=seg(t,c2,c2+.6), mOut=E.io(seg(t,c4-.5,c4));
    show(mem,mIn,30,.1);mem.style.opacity=(clamp(mIn)*(1-mOut)).toFixed(3);
    its.forEach((el,i)=>{const st=c2+.3+i*((c4-c2-1.4)/4);const u=E.out(seg(t,st,st+.9));
      const [fx,fy]=from[i],[tx,ty]=to[i];const pulse=1+0.05*Math.sin(Math.max(0,t-st-1)*5)*Math.exp(-Math.max(0,t-st-1)*2);
      el.style.left=lerp(fx,tx,u)+'px';el.style.top=lerp(fy,ty,u)+'px';el.style.transform=`translate(-50%,-50%) scale(${(0.6+0.4*u)*pulse})`;
      
      el.style.opacity=(clamp(seg(t,st,st+.3))*(1-mOut)).toFixed(3)});
    // screen
    const sIn=E.out(seg(t,c4-.2,c4+.8));
    scr.style.opacity=clamp(seg(t,c4-.2,c4+.3)).toFixed(3);
    scr.style.transform=`translateY(${(1-sIn)*500}px) scale(${0.85+0.15*sIn}) perspective(1600px) rotateX(${(1-sIn)*14}deg)`;
    const zoom=clamp(seg(t,c4+1,D));scr.style.transform+=` scale(${1+0.04*zoom})`;
    show(tag,seg(t,c4+.9,c4+1.6),20);
  };
};

/* ---------------------------------- shot 3: how it is built ---------------------------------- */
SCENES.arch=function(root,D,C){
  root.style.background=P.cream;
  const bg=drift(root,10,11,[P.g,P.g3,P.blue,P.amb],.06);
  const head=div(root,`left:120px;top:70px;font-size:38px;font-weight:900;color:${P.g}`,'구조 · LangChain 구성');
  const svg=svgEl('svg',{viewBox:'0 0 1920 1080'},root);
  const box=(x,y,w,h,col,bgc,html,dash)=>{const d=div(root,`left:${x}px;top:${y}px;width:${w}px;height:${h}px;border-radius:28px;background:${bgc};border:4px ${dash?'dashed':'solid'} ${col};padding:26px 32px;box-shadow:0 12px 34px rgba(20,32,29,.10)`,html);return d};
  const code=s=>`<code style="font-size:26px">${s}</code>`;
  const ev=box(110,400,330,330,P.line,'#fff',`<div style="font-size:44px;font-weight:900">이벤트</div><div style="font-size:32px;color:${P.sub};line-height:1.6;margin-top:14px">처방<br>새 영양제<br>먹었어<br>남은 약</div>`);
  const gate=box(620,150,700,250,P.g,'#fff',`<div style="font-size:44px;font-weight:900;color:${P.g}">규칙 관문 <span style="font-size:30px;color:${P.sub};font-weight:700">LLM 없음</span></div><div style="margin-top:12px">${code('@traceable("rule-gate")')}</div><div style="font-size:30px;color:${P.sub};margin-top:12px">정해진 일은 바로 처리 · 중복은 조용히</div>`);
  const agent=box(620,450,700,250,P.blue,'#fff',`<div style="font-size:44px;font-weight:900;color:${P.blue}">비서 · Deep Agents</div><div style="margin-top:12px">${code('create_deep_agent')} ${code('init_chat_model')}</div><div style="font-size:30px;color:${P.sub};margin-top:12px">해석이 필요한 새 처방 · 새 영양제만</div>`);
  const tools=box(620,760,700,230,P.blue,P.bluebg,`<div style="font-size:38px;font-weight:900;color:${P.blue}">읽기 도구 · 공식 자료</div><div style="margin-top:10px">${code('review_prescription')} ${code('review_supplement')}</div><div style="font-size:28px;color:${P.sub};margin-top:12px">식약처 원문 · 이전 상태 → 바꿀 내용</div>`,true);
  const ok=box(1460,400,380,330,P.amb,P.ambbg,`<div style="font-size:44px;font-weight:900;color:${P.amb}">사용자 승인</div><div style="margin-top:12px">${code('interrupt_on')}</div><div style="font-size:32px;color:${P.ink};margin-top:16px;line-height:1.5">승인해야만 반영<br>거절도 기억</div>`);
  const ls=div(root,`left:1460px;top:790px;width:380px;padding:18px 26px;border-radius:20px;background:#fff;border:3px solid ${P.line};font-size:28px;color:${P.sub}`,`<b style="color:${P.ink}">LangSmith</b> 모든 판단 추적<br>${code('thread_id')}로 승인 뒤 재개`);
  const okMark=div(root,`left:1755px;top:410px;width:76px;height:76px;border-radius:50%;background:${P.g};color:#fff;font-size:52px;font-weight:900;text-align:center;line-height:76px`,'✓');
  const path=(d,col)=>{const p=svgEl('path',{d,fill:'none',stroke:col,'stroke-width':6,'stroke-linecap':'round'},svg);const L=p.getTotalLength();p.style.strokeDasharray=L;p.style.strokeDashoffset=L;return {p,L}};
  const a1=path('M440 520 C 530 520, 530 275, 620 275',P.g), a2=path('M440 600 C 530 600, 530 575, 620 575',P.blue),
        a3=path('M970 700 L 970 760',P.blue), a4=path('M1320 575 C 1390 575, 1390 565, 1460 565',P.amb);
  const dots=[...Array(7)].map((_,i)=>G(svg,`<circle r="13" fill="${i%3===2?P.blue:P.g}"/>`));
  const c1=cue(C,1,2.9),c2=cue(C,2,7.4),c3=cue(C,3,10.2);
  return t=>{
    bg(t);show(head,seg(t,0,.5),20);
    show(ev,seg(t,0,.5),40,.08);show(gate,seg(t,.3,.9),40,.08);show(agent,seg(t,c1,c1+.6),40,.08);
    show(tools,seg(t,c2,c2+.6),40,.08);show(ok,seg(t,c3,c3+.6),40,.08);show(ls,seg(t,c3+.8,c3+1.4),20);
    const okU=E.spring(seg(t,c3+1.1,c3+1.9));okMark.style.opacity=t>c3+1.1?1:0;okMark.style.transform=`scale(${okU})`;
    a1.p.style.strokeDashoffset=a1.L*(1-E.io(seg(t,.6,1.2)));a2.p.style.strokeDashoffset=a2.L*(1-E.io(seg(t,c1+.2,c1+.8)));
    a3.p.style.strokeDashoffset=a3.L*(1-E.io(seg(t,c2+.2,c2+.6)));a4.p.style.strokeDashoffset=a4.L*(1-E.io(seg(t,c3+.2,c3+.8)));
    // events travel: most go through the gate quickly, a few (blue) go to the agent after c1
    dots.forEach((g,i)=>{const blue=i%3===2;const st=(blue?c1+.5:1.0)+i*0.55;const per=blue?1.4:1.0;
      if(t<st){g.style.opacity=0;return}
      const ph=((t-st)%(blue?4.2:3.4))/per;if(ph>1){g.style.opacity=0;return}
      const A=blue?a2:a1;const pt=A.p.getPointAtLength(A.L*E.io(ph));g.style.opacity=1;tf(g,pt.x,pt.y,1)});
  };
};

/* ---------------------------------- shot 12a: the numbers ---------------------------------- */
SCENES.numbers=function(root,D,C){
  root.style.background=P.cream;
  const bg=drift(root,10,5,[P.g,P.red,P.amb],.05);
  const head=div(root,`left:150px;top:90px;font-size:40px;font-weight:900;color:${P.g}`,'4주 · 63개 판단 · 실제 모델(Haiku) 2회');
  const big=div(root,`left:150px;top:150px;font-size:84px;font-weight:900;letter-spacing:-2px`,'오경보, 몇 번이었나');
  const rows=[['매번 알리는 방식',43,P.red,P.redbg],['점검 결과를 그대로 전하는 방식',7,P.amb,P.ambbg],['Pill so good',0,P.g,P.mint]];
  const X0=740,MAXW=860;
  const R=rows.map(([name,v,c,b],i)=>{const y=380+i*190;
    const lab=div(root,`left:150px;top:${y+(i===1?8:26)}px;width:560px;font-size:${i===2?50:38}px;font-weight:${i===2?900:700};color:${i===2?P.g:P.ink}`,name);
    const track=div(root,`left:${X0}px;top:${y}px;width:${MAXW}px;height:110px;border-radius:20px;background:${b}`);
    const bar=div(root,`left:${X0}px;top:${y}px;width:0;height:110px;border-radius:20px;background:${c}`);
    const num=div(root,`left:${X0}px;top:${y+6}px;font-size:84px;font-weight:900;color:${c}`,'0');
    return {lab,track,bar,num,v,c,y}});
  const badge=div(root,`left:${X0+210}px;top:${380+2*190+12}px;padding:14px 30px;border-radius:999px;background:${P.g};color:#fff;font-size:40px;font-weight:900`,'놓친 것도 0번');
  const note=div(root,`left:150px;top:960px;font-size:28px;color:${P.sub}`,'낮을수록 좋음 · 정답은 실행 전에 정해 둔 모의 시나리오 · 조용했어야 할 43건 중 41건은 규칙 관문, 2건은 비서 판단 · eval/results/scenario_demo.md');
  const starts=[cue(C,0,.3)+1.6,cue(C,1,6.0),cue(C,2,9.1)];
  return t=>{
    bg(t);show(head,seg(t,0,.5),20);show(big,seg(t,.2,.8),30);show(note,seg(t,1,1.6),10);
    R.forEach((r,i)=>{const st=starts[i];const a=seg(t,st-.6,st);show(r.lab,a,20);show(r.track,a,20);r.track.style.transform='none';
      const u=E.out(seg(t,st,st+1.6));const w=MAXW*r.v/43*u;r.bar.style.width=w+'px';
      const n=Math.round(r.v*u);r.num.textContent=n+'번';r.num.style.left=(X0+Math.max(w,0)+28)+'px';r.num.style.opacity=clamp(seg(t,st,st+.2));
      if(i===2){const p=E.spring(seg(t,st+.2,st+1.2));r.num.style.transform=`scale(${0.5+0.5*p})`;r.num.style.transformOrigin='left center'}});
    const b=E.spring(seg(t,starts[2]+1.2,starts[2]+2.1));badge.style.opacity=t>starts[2]+1.2?1:0;badge.style.transform=`scale(${b})`;
  };
};

/* ---------------------- shot 14: personal — daily rhythm (runs/life_haiku LC2) + digest (runs/digest_haiku) ---------------------- */
SCENES.personal=function(root,D,C){
  root.style.background=P.cream;
  const bg=drift(root,8,11,[P.g,P.amb,P.blue],.05);
  const c0=cue(C,0,.3),cm=cue(C,1,2.7),c2=cue(C,2,4.6),c1=cue(C,3,D*.62);   // phrases: 생활 시간 바꾸면 / 약 시각 옮기고 / 간격 깨질 때만 묻고 / 급하지 않은 안내는 모아서
  // left: daily rhythm
  const L=div(root,'left:90px;top:70px;width:860px;height:900px;border-radius:32px;background:#fff;box-shadow:0 18px 50px rgba(0,0,0,.08)','');
  const lh=div(root,`left:140px;top:110px;font-size:52px;font-weight:900;color:${P.g}`,'생활 시간이 바뀌면');
  const ls=div(root,`left:140px;top:185px;font-size:30px;color:${P.sub}`,'출근이 늦어져 아침 07:00 → 09:30');
  const X=h=>150+(h-6)*46.25, AX=420;   // 06:00..22:00 → 150..890
  const axis=div(root,`left:150px;top:${AX}px;width:740px;height:6px;border-radius:3px;background:${P.line}`,'');
  const ticks=[6,9,12,15,18,21].map(h=>div(root,`left:${X(h)-30}px;top:${AX+20}px;width:60px;text-align:center;font-size:24px;color:${P.sub}`,`${String(h).padStart(2,'0')}:00`));
  const pin=(txt,c,b)=>div(root,`left:0;top:0;padding:12px 22px;border-radius:999px;background:${b};color:${c};font-size:30px;font-weight:900;white-space:nowrap;transform:translate(-50%,-50%)`,txt);
  const med=pin('갑상선 약',P.blue,P.bluebg), iron=pin('철분',P.amb,P.ambbg);
  const dot=(c)=>div(root,`left:0;top:${AX-9}px;width:24px;height:24px;border-radius:50%;background:${c};transform:translateX(-50%)`,'');
  const mdot=dot(P.blue), idot=dot(P.amb);
  const gap=div(root,`left:0;top:${AX+90}px;font-size:34px;font-weight:900;white-space:nowrap;transform:translateX(-50%)`,'');
  const span=div(root,`left:0;top:${AX+70}px;height:6px;border-radius:3px`,'');
  const ask=div(root,`left:140px;top:680px;width:760px;padding:26px 30px;border-radius:24px;background:${P.ambbg};border:3px solid #ecc979`,
    `<div style="font-size:26px;font-weight:900;color:${P.amb}">비서 · 이렇게 해도 될까요?</div><div style="font-size:36px;font-weight:900;margin-top:8px">철분 12:30 → 13:30</div><div style="font-size:26px;color:${P.sub};margin-top:6px">갑상선 약(09:00)과 4시간 간격 · 승인해야 반영</div>`);
  const quiet=div(root,`left:140px;top:880px;font-size:26px;color:${P.sub}`,'간격이 안 깨지면 → 이유만 남기고 조용');
  // right: digest
  const R=div(root,'left:990px;top:70px;width:840px;height:900px;border-radius:32px;background:#fff;box-shadow:0 18px 50px rgba(0,0,0,.08)','');
  const rh=div(root,`left:1040px;top:110px;font-size:52px;font-weight:900;color:${P.g}`,'급하지 않은 안내는 모아서');
  const rs=div(root,`left:1040px;top:185px;font-size:30px;color:${P.sub}`,'요약 받기 켬 · 21:00');
  const tray=div(root,`left:1040px;top:560px;width:740px;height:300px;border-radius:26px;border:4px dashed ${P.line}`,
    `<div style="position:absolute;left:28px;top:20px;font-size:28px;font-weight:900;color:${P.sub}">21:00까지 모아 두기</div>`);
  const notes=[['09:20','시간표 바꾼 안내'],['11:05','칼슘마그네슘 추가 안내']].map(([h,w])=>div(root,`left:0;top:0;width:640px;padding:18px 26px;border-radius:20px;background:${P.mint};font-size:30px;white-space:nowrap`,
    `<b style="color:${P.g}">${h}</b> &nbsp;${w} <span style="color:${P.sub};font-size:24px">· 안내</span>`));
  const warn=div(root,`left:0;top:0;width:640px;padding:18px 26px;border-radius:20px;background:${P.redbg};font-size:30px;white-space:nowrap`,
    `<b style="color:${P.red}">와파린 주의</b> &nbsp;경고는 모으지 않고 <b style="color:${P.red}">바로</b>`);
  const digest=div(root,`left:1060px;top:600px;width:700px;padding:26px 30px;border-radius:24px;background:${P.g};color:#fff;box-shadow:0 18px 40px rgba(31,107,98,.35)`,
    `<div style="font-size:26px;opacity:.85">21:00</div><div style="font-size:40px;font-weight:900;margin-top:4px">오늘의 요약 · 안내 2건</div><div style="font-size:26px;opacity:.9;margin-top:8px">1. 시간표 바꾼 안내 &nbsp; 2. 칼슘마그네슘 추가 안내</div>`);
  const foot=div(root,`left:0;top:1010px;width:1920px;text-align:center;font-size:24px;color:${P.sub}`,'실제 모델 실행 기록 runs/life_haiku (LC2) · runs/digest_haiku (DG1~DG3) · 모의 데이터');
  const place=(el,x,y)=>{el.style.left=x+'px';el.style.top=y+'px'};
  return t=>{
    bg(t);
    show(L,seg(t,0,.5),30);show(lh,seg(t,.2,.7),20);show(ls,seg(t,c0+.4,c0+1),20);show(axis,seg(t,.3,.8),0);ticks.forEach((k,i)=>show(k,seg(t,.4+i*.05,.9+i*.05),10));
    const mv=E.io(seg(t,cm-.3,cm+1.1));                 // medicine 06:30 → 09:00
    const mh=lerp(6.5,9,mv), ih=lerp(12.5,13.5,E.io(seg(t,c2+1.0,c2+1.8)));
    place(med,X(mh),AX-70);place(mdot,X(mh),AX-9);place(iron,X(ih),AX-70);place(idot,X(ih),AX-9);
    [med,mdot,iron,idot].forEach(e=>e.style.opacity=clamp(seg(t,.6,1.1)));
    const g=ih-mh, bad=g<4-1e-6;
    span.style.left=X(mh)+'px';span.style.width=(X(ih)-X(mh))+'px';span.style.background=bad?P.red:P.g;span.style.opacity=clamp(seg(t,cm+.7,cm+1.2));
    gap.style.left=((X(mh)+X(ih))/2)+'px';gap.style.color=bad?P.red:P.g;gap.style.opacity=clamp(seg(t,cm+.9,cm+1.4));
    gap.textContent=bad?`${g.toFixed(1)}시간 · 4시간 필요 ✗`:`${g.toFixed(1)}시간 ✓`;
    show(ask,seg(t,c2-.1,c2+.5),40,.08);show(quiet,seg(t,c2+1.8,c2+2.3),10);
    // right
    show(R,seg(t,c1-.8,c1-.3),30);show(rh,seg(t,c1-.6,c1-.1),20);show(rs,seg(t,c1-.2,c1+.3),20);show(tray,seg(t,c1,c1+.4),0);tray.style.opacity=(clamp(seg(t,c1,c1+.4))*(1-E.io(seg(t,D-1.9,D-1.4)))).toFixed(3);
    const fall=(el,i,st,ty)=>{const u=E.out(seg(t,st,st+.8));place(el,1070,lerp(ty-50,ty,u));el.style.opacity=clamp(seg(t,st,st+.35))};
    const merge=E.io(seg(t,D-1.9,D-1.4));
    notes.forEach((el,i)=>{fall(el,i,c1+.3+i*.6,665+i*95);el.style.opacity=(+el.style.opacity*(1-merge)).toFixed(3)});
    const ws=c1+1.6;const wu=E.out(seg(t,ws,ws+.6));place(warn,1070,lerp(250,300,wu));warn.style.opacity=clamp(seg(t,ws,ws+.2));
    show(digest,seg(t,D-1.6,D-1.0),20,.12);show(foot,seg(t,1,1.6),10);
  };
};

/* ---------------------------------- shot 13: end ---------------------------------- */
SCENES.end=function(root,D,C){
  /* the narration's own words appear as they are spoken: C[0] first sentence, C[1] second */
  root.style.background=P.g;
  const bg=drift(root,18,3,['#2f8a7d','#3f9c8e','#17564e','#e4f1ee'],.18);
  const logo=div(root,'left:850px;top:120px;width:220px');logo.innerHTML=logoSVG('#fff');
  const ttl=div(root,'left:0;top:250px;width:1920px;text-align:center;color:#fff;font-size:96px;font-weight:900;letter-spacing:-3px','Pill so good');
  const L=(top,html,size,col)=>div(root,`left:0;top:${top}px;width:1920px;text-align:center;color:${col};font-size:${size}px;font-weight:800`,html);
  const l1=L(430,'약이 바뀔 때마다 따져야 했던 계산은,',52,'#cfe8e2');
  const l2=L(505,'이제 <span style="color:#fff">Pill so good</span>에게 맡겨주세요.',52,'#cfe8e2');
  const l3=L(610,'여러분의 건강을 책임지겠습니다.',60,'#fff');
  const gh=div(root,`left:510px;top:760px;width:900px;padding:18px 0;border-radius:999px;white-space:nowrap;background:#fff;color:${P.g};text-align:center;font-size:34px;font-weight:900`,GITHUB);
  const tm=div(root,'left:0;top:870px;width:1920px;text-align:center;color:#cfe8e2;font-size:32px','LangChain Personal Agent Hackathon · 팀 MLML');
  const fine=div(root,'left:0;top:990px;width:1920px;text-align:center;color:rgba(255,255,255,.7);font-size:26px','모의 데이터 · 의료 판단이 아니며 복용 결정은 약사·의사와 상담하세요');
  const a=cue(C,0,.3), b=cue(C,1,5), mid=a+(b-a)*0.48;
  return t=>{
    bg(t);const l=E.spring(seg(t,0,.8));logo.style.transform=`scale(${0.3+0.7*l}) rotate(${(1-l)*-25}deg)`;logo.style.opacity=clamp(seg(t,0,.2));
    show(ttl,seg(t,.1,.6),40);
    show(l1,seg(t,a-.1,a+.4),24);show(l2,seg(t,mid-.1,mid+.4),24);show(l3,seg(t,b-.1,b+.4),24,.06);
    show(gh,seg(t,b+.9,b+1.4),24,.1);show(tm,seg(t,b+1.2,b+1.7),16);show(fine,seg(t,b+1.2,b+1.7),10);
  };
};
