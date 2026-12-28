"use strict";
const el=id=>document.getElementById(id);
const repo="https://github.com/zachary-lz-glm/linze-cover-studio";
const command="curl -fsSL https://raw.githubusercontent.com/zachary-lz-glm/linze-cover-studio/v4.4.0/install.sh | bash -s -- --studio";
const choices=[
  ["交给 Codex","复制给 Codex，请它安装","打开电脑上的 Codex，粘贴下方请求。它会先核对系统，再安装并自检。","请从 "+repo+" 安装林泽翻唱工作室。请核对 4.4.0、安装脚本和发行包摘要。兼容的 Apple 芯片 Mac 用 --studio 完整安装并执行 selftest --require-studio，保留已有版本和项目。其他系统先说明限制。先不处理作品。","复制安装请求"],
  ["Mac 终端","安装声音和画面增强组件","确认来源后粘贴到终端。会从上游取得 OpenTune、GPUPixel 和配套模型。安装中断可原样重试。",command,"复制安装命令"],
  ["只装 Skill","先试用提示词和文案","需要 Node.js。只复制技能、脚本和资源。修音和视频分析还需要运行完整安装命令。已有自定义版本请先备份。","npx -y skills@1.12.2 add zachary-lz-glm/linze-cover-studio --skill linze-cover-studio -a codex -g --copy -y","复制轻量命令"],
  ["升级","备份旧版，升级到 4.4","适用于 Apple 芯片 Mac 上未修改的 4.0 至 4.3 标准发行目录。通过自检才会备份和切换，遇到自定义目录会停止。",command+" --upgrade","复制升级命令"]
];
function switchMode(i){
  const [,title,detail,cmd,label]=choices[i];
  el("method").textContent=title;
  el("explain").textContent=detail;
  el("command").textContent=cmd;
  el("copycmd").querySelector("span").textContent=label;
  [...el("modes").children].forEach((x,n)=>x.setAttribute("aria-pressed",n===i));
}
function button(label,action){
  const btn=document.createElement("button");
  btn.textContent=label;
  btn.addEventListener("click",action);
  return btn;
}
choices.forEach(([label],i)=>el("modes").append(button(label,()=>switchMode(i))));
switchMode(0);
let timer;
function toast(text){
  clearTimeout(timer);
  el("toast").textContent=text;
  el("toast").hidden=false;
  timer=setTimeout(()=>el("toast").hidden=true,2250);
}
async function copy(value,message){
  try{
    await navigator.clipboard.writeText(value);
    toast(message);
  }catch{
    const modal=el("manual"),field=modal.querySelector("textarea");
    field.value=value;
    modal.showModal();
    field.focus();
    field.select();
  }
}
el("copycmd").onclick=()=>copy(el("command").textContent,"已复制，粘贴到"+(el("command").textContent.startsWith("请")?" Codex":"终端"));
const label="$linze-cover-studio";
const drafts=new Map();
const words=el("words"),query=el("query");
let active=0,group=scenes[0].group;
function body(){return words.value.trim().replace(/^(?:\$linze-cover-studio(?:\s+|$))+/,"").trim()}
function fit(){
  words.style.height="auto";
  words.style.height=Math.min(words.scrollHeight+3,360)+"px";
}
function canCopy(){
  el("all").disabled=el("plain").disabled=!body();
  el("reset").disabled=words.value===scenes[active].text;
}
function choose(i){
  active=i;
  for(const key of ["title","given","result"])el(key).textContent=scenes[i][key];
  words.value=drafts.has(i)?drafts.get(i):scenes[i].text;
  canCopy();
  fit();
  for(const b of el("list").children)b.setAttribute("aria-pressed",Number(b.dataset.index)===i);
}
function select(i){
  choose(i);
  if(location.hash.startsWith("#scene-"))history.replaceState(null,"","#scene-"+(i+1));
}
const aliases=["一键制作 一条 全部 手机 竖屏","双人 合唱 搭档","一镜到底 整场 多首","独立麦 分轨 干音","选段 剪点 爆点","跑调 诊断 音准","练唱 唱功 练歌","音色 垫音 伴唱","校音 修音 跑调","均衡 eq 动态","盲听 ab 对比","和声","磨皮 美颜 调色 人脸","裁切 构图 镜头","选帧 截图 找封面","海报 排版 标题","文案 标题 话题","文案 改稿","复修 回退 返工","发布 打包","一键 自动剪片 试剪","本地原唱 对照 逐帧","gpupixel 美颜 补光 锁音 舞台","回归 实测 素材","opentune 音符 修音 工程","复现 compare-runs 一致性 设备 升级"];
function list(initial){
  const filter=query.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  for(const btn of el("groups").children)btn.setAttribute("aria-pressed",!filter.length&&btn.textContent===group);
  const container=el("list");
  container.replaceChildren();
  const hits=[];
  const indices=scenes.map((_,i)=>i);
  if(filter.length){
    const score=i=>filter.filter(t=>scenes[i].title.includes(t)).length;
    indices.sort((a,b)=>score(b)-score(a));
  }
  indices.forEach(i=>{
    const item=scenes[i];
    const all=[...Object.values(item),aliases[i]].join(" ").toLowerCase();
    if(filter.length?!filter.every(token=>all.includes(token)):item.group!==group)return;
    const btn=button(item.title,()=>select(i));
    btn.dataset.index=i;
    const number=document.createElement("span");
    number.className="num";number.textContent=String(i+1).padStart(2,"0");
    btn.prepend(number);btn.append(el("all").querySelector("svg").cloneNode(true));
    btn.querySelector("use").setAttribute("href","#next");
    container.append(btn);hits.push(i);
  });
  container.scrollTop=0;
  el("nothing").hidden=!!hits.length;
  el("detail").hidden=!hits.length;
  if(hits.length)choose(hits.includes(initial)?initial:hits[0]);
}
function selectGroup(name,i){
  query.value="";group=name;list(i);
}
for(const name of new Set(scenes.map(s=>s.group))){
  el("groups").append(button(name,()=>{selectGroup(name);select(active)}));
}
el("clear").onclick=()=>{selectGroup(group);query.focus()};
query.oninput=()=>list();
words.oninput=()=>{drafts.set(active,words.value);canCopy();fit()};
el("reset").onclick=()=>{drafts.delete(active);choose(active)};
el("all").onclick=()=>copy(label+" "+body(),"已复制完整提示词");
el("plain").onclick=()=>copy(body(),"已复制正文");
el("share").onclick=()=>copy(location.origin+location.pathname+"#scene-"+(active+1),"已复制场景链接，不含你的编辑");
function route(){
  const hash=location.hash.match(/^#scene-(\d+)$/);
  if(!hash)return;
  const i=Number(hash[1])-1;
  if(!scenes[i])return;
  selectGroup(scenes[i].group,i);
  el("prompts").scrollIntoView();
}
list();route();
window.addEventListener("hashchange",route);
document.querySelectorAll('a[href^="#scene-"]').forEach(a=>a.addEventListener('click',()=>{if(a.hash===location.hash)route()}));
window.addEventListener('resize',()=>{if(!el("detail").hidden)fit()});
function theme(dark){
  document.documentElement.classList.toggle("dark",dark);
  el("theme").querySelector("use").setAttribute("href",dark?"#sun":"#moon");
  el("theme").setAttribute('aria-label',dark?'切换浅色主题':'切换深色主题');
}
theme(matchMedia("(prefers-color-scheme: dark)").matches);
el("theme").onclick=()=>theme(!document.documentElement.classList.contains("dark"));
function wave(id,n,h){
  const svg=el(id);
  for(let i=0;i<n;i++){
    const t=i/n;
    const path=document.createElementNS("http://www.w3.org/2000/svg","path");
    const amp=h*(.034+[.19,.31,.52,.66,.83].reduce((s,v,k)=>s+[.73,.24,.86,.51,.66][k]*Math.exp(-(((t-v)/.054)**2)),0))*(.75+.21*Math.sin(i*17.7)+.11*Math.cos(i*.94));
    path.setAttribute('d','M'+(2+i*(id==="track"?5:4))+' '+(h-amp)+'v'+(amp*2));
    path.setAttribute('stroke',id==="track"?(t>.35&&t<.65?"#ff693d":"#b2b2a7"):"currentColor");
    svg.append(path);
  }
}
wave("track",60,40);wave("sound",165,66);
