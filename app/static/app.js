const $ = id => document.getElementById(id);
let token = localStorage.getItem("tw_token") || "";
let username = localStorage.getItem("tw_user") || "";
let favoriteCache = [];

function authHeaders(){ return token ? {"Authorization":"Bearer "+token,"Content-Type":"application/json"} : {"Content-Type":"application/json"}; }
async function api(path, options={}) {
  const res = await fetch(path, {...options, headers:{...authHeaders(), ...(options.headers||{})}});
  let data={}; try{data=await res.json()}catch{}
  if(!res.ok) throw new Error(data.detail || "發生錯誤");
  return data;
}
function toast(msg){ $("toast").textContent=msg; $("toast").classList.remove("hidden"); setTimeout(()=>$("toast").classList.add("hidden"),2800); }
function showApp(){
  $("authPanel").classList.add("hidden"); $("appPanel").classList.remove("hidden");
  $("logoutBtn").classList.remove("hidden"); $("userLabel").textContent=username;
  loadFavorites();
}
function logout(){
  token="";username="";localStorage.removeItem("tw_token");localStorage.removeItem("tw_user");
  $("appPanel").classList.add("hidden");$("authPanel").classList.remove("hidden");
  $("logoutBtn").classList.add("hidden");$("userLabel").textContent="";
}
$("logoutBtn").onclick=logout;
$("authForm").onsubmit=async e=>{
  e.preventDefault();
  try{
    const data=await api("/api/login",{method:"POST",body:JSON.stringify({username:$("username").value.trim(),password:$("password").value})});
    saveSession(data);
  }catch(err){toast(err.message)}
};
$("registerBtn").onclick=async()=>{
  try{
    const data=await api("/api/register",{method:"POST",body:JSON.stringify({username:$("username").value.trim(),password:$("password").value})});
    saveSession(data);toast("帳號建立成功");
  }catch(err){toast(err.message)}
};
function saveSession(data){token=data.token;username=data.username;localStorage.setItem("tw_token",token);localStorage.setItem("tw_user",username);showApp();}
$("addForm").onsubmit=async e=>{
  e.preventDefault();
  try{
    await api("/api/favorites",{method:"POST",body:JSON.stringify({symbol:$("symbol").value.trim().toUpperCase(),market:$("market").value,note:$("note").value})});
    $("symbol").value="";$("note").value="";toast("已加入收藏");loadFavorites();
  }catch(err){toast(err.message)}
};
document.querySelectorAll("[data-symbol]").forEach(b=>b.onclick=()=>{$("symbol").value=b.dataset.symbol;$("symbol").focus();});
$("refreshAll").onclick=()=>loadFavorites(true);
$("closeDetail").onclick=()=>$("detailPanel").classList.add("hidden");

const fmt = v => (v===null||v===undefined||v===""||v==="-" ? "—" : Number(String(v).replace(/,/g,"")) ? Number(String(v).replace(/,/g,"")).toLocaleString("zh-TW",{maximumFractionDigits:2}) : v);
async function loadFavorites(refresh=false){
  try{
    favoriteCache=await api("/api/favorites");$("count").textContent=favoriteCache.length;
    if(!favoriteCache.length){$("favorites").innerHTML='<div class="empty">目前沒有收藏。輸入股票代號，開始建立你的觀察清單。</div>';return;}
    $("favorites").innerHTML="";
    for(const f of favoriteCache){
      const row=document.createElement("div");row.className="fav";row.innerHTML=`
        <div class="fav-main"><div class="ticker">${f.symbol}</div><div><h3>${f.symbol}</h3><p>${escapeHtml(f.note||"尚未新增研究筆記")}</p><p class="market">${f.market==="TPEX"?"上櫃":f.market==="TWSE"?"上市":"自動判斷"}</p></div></div>
        <div><div class="price" id="price-${f.id}">—<small>尚未刷新</small></div><div class="fav-actions"><button data-detail="${f.id}">查看</button><button data-refresh="${f.id}">刷新</button><button class="danger" data-delete="${f.id}">移除</button></div></div>`;
      $("favorites").appendChild(row);
    }
    document.querySelectorAll("[data-detail]").forEach(b=>b.onclick=()=>showDetail(Number(b.dataset.detail)));
    document.querySelectorAll("[data-refresh]").forEach(b=>b.onclick=()=>refreshOne(Number(b.dataset.refresh)));
    document.querySelectorAll("[data-delete]").forEach(b=>b.onclick=()=>deleteOne(Number(b.dataset.delete)));
    if(refresh) for(const f of favoriteCache) await refreshOne(f.id,true);
    else for(const f of favoriteCache) refreshOne(f.id,true);
  }catch(err){toast(err.message);if(err.message.includes("登入"))logout();}
}
function escapeHtml(s){return String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
async function getQuote(f){return api(`/api/stock/${f.symbol}?market=${f.market||"AUTO"}`);}
async function refreshOne(id,silent=false){
  const f=favoriteCache.find(x=>x.id===id);if(!f)return;
  const el=$(`price-${id}`);if(el)el.innerHTML='更新中…';
  try{
    const q=await getQuote(f);
    if(el)el.innerHTML=`${fmt(q.price)}<small>${q.change?("漲跌 "+escapeHtml(q.change)):"資料已更新"}</small>`;
    f.quote=q;
  }catch(err){if(el)el.innerHTML=`—<small>暫時無資料</small>`;if(!silent)toast(err.message);}
}
async function showDetail(id){
  const f=favoriteCache.find(x=>x.id===id);if(!f)return;
  $("detailPanel").classList.remove("hidden");$("detailTitle").textContent=`${f.symbol} 股票資料`;
  $("detailContent").innerHTML='<div class="empty">正在讀取官方行情…</div>';
  try{
    const q=f.quote||await getQuote(f);f.quote=q;
    const metrics=[["收盤價",q.price],["漲跌",q.change],["成交股數",q.volume],["成交筆數",q.transactions],["開盤價",q.open],["最高價",q.high],["最低價",q.low],["本益比",q.pe],["殖利率 (%)",q.dividend_yield],["股價淨值比",q.pb],["資料日期",q.date],["市場",q.market]];
    $("detailContent").innerHTML=`<p class="muted">${escapeHtml(q.name||f.symbol)} · 來源：${escapeHtml(q.source||"官方公開資料")}</p><div class="detail-grid">${metrics.map(([k,v])=>`<div class="metric"><span>${k}</span><b>${fmt(v)}</b></div>`).join("")}</div>
    <div class="note-edit"><textarea id="editNote" rows="2" placeholder="新增研究筆記…">${escapeHtml(f.note||"")}</textarea><button class="primary" id="saveNote">儲存筆記</button></div>`;
    $("saveNote").onclick=async()=>{try{await api(`/api/favorites/${id}`,{method:"PATCH",body:JSON.stringify({note:$("editNote").value})});f.note=$("editNote").value;toast("筆記已儲存");loadFavorites();}catch(e){toast(e.message)}};
  }catch(err){$("detailContent").innerHTML=`<div class="empty">${escapeHtml(err.message)}</div>`;}
}
async function deleteOne(id){
  if(!confirm("確定要從收藏清單移除此股票？"))return;
  try{await api(`/api/favorites/${id}`,{method:"DELETE"});toast("已移除");$("detailPanel").classList.add("hidden");loadFavorites();}catch(e){toast(e.message)}
}
if(token) showApp();
