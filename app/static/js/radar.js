(() => {
"use strict";
const $=id=>document.getElementById(id), app=$("radar-app");
if(!app)return;
let rules=[], loaded=false, saving=false, selected=null, marketSelected=null;
let queue=[], active=null, pumping=false, localState=new Map(), marketSeq=0, marketController, chart=null;
const statusLabel={pending:"待檢查",queued:"排隊檢查",checking:"正在查詢行情",met:"已達成",not_met:"尚未達成",unavailable:"資料不足／待確認",error:"更新失敗",timeout:"檢查逾時"};
const direction={gte:"至少",gt:"高於",lte:"不高於",lt:"低於"};
const periods={"1mo":"近 1 個月","3mo":"近 3 個月","6mo":"近 6 個月","1y":"近 1 年"};
const fmt=v=>typeof v==="number"&&Number.isFinite(v)?v.toLocaleString("zh-TW",{maximumFractionDigits:4}):"—";
const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!=null)x.textContent=text;if(cls)x.className=cls;return x};
const metric=()=>document.querySelector('input[name="metric"]:checked').value;

async function api(url,method="GET",payload,timeout=45000,signal){
    const controller=new AbortController();
    let timedOut=false;
    const abort=()=>controller.abort();
    if(signal){if(signal.aborted)abort();else signal.addEventListener("abort",abort,{once:true});}
    const timer=setTimeout(()=>{timedOut=true;controller.abort()},timeout);
    try{
        const r=await fetch(url,{method,credentials:"same-origin",signal:controller.signal,
            headers:{"Content-Type":"application/json","X-CSRF-Token":app.dataset.csrfToken},
            body:payload===undefined?undefined:JSON.stringify(payload)});
        if(r.status===401||r.redirected)throw Error("登入已失效，請重新登入。");
        let body;
        try{body=await r.json()}catch{throw Error("伺服器未回傳有效資料。")}
        if(!r.ok||body.status==="error")throw Error(body.error||body.message||"操作失敗，請稍後再試。");
        return body;
    }catch(e){
        if(timedOut){const err=Error("等待資料逾時，伺服器可能仍在處理；稍後重新檢查。");err.timeout=true;throw err;}
        throw e;
    }finally{clearTimeout(timer);if(signal)signal.removeEventListener("abort",abort);}
}
const feedback=(text,error=false)=>{$("radar-feedback").textContent=text;$("radar-feedback").classList.toggle("is-error",error)};
const formError=text=>$("radar-form-error").textContent=text;
function state(r){return active===r.id?"checking":queue.includes(r.id)?"queued":localState.get(r.id)?.state||r.last_result||"pending"}
function sentence(r){
    if(r.metric==="close_price")return "收盤價"+direction[r.operator]+" "+fmt(r.threshold)+" 元";
    if(r.metric==="period_return_pct")return periods[r.period]+(r.operator==="lte"?"下跌至少 ":"上漲至少 ")+fmt(Math.abs(r.threshold))+"%";
    return "收盤價"+direction[r.operator]+"最近 20 個交易日平均收盤價";
}
function difference(r){
    if(!Number.isFinite(r.last_actual_value)||!Number.isFinite(r.difference))return "—";
    const d=r.difference;
    if(d===0)return r.last_actual_value===r.threshold?(r.last_result==="not_met"?"剛好相等，尚未跨過門檻":"剛好相等"):"非常接近目標";
    const unit=r.metric==="close_price"?" 元":" 個百分點";
    if(r.metric==="period_return_pct"&&r.operator==="lte")return(d<0?"跌幅多 ":"跌幅少 ")+fmt(Math.abs(d))+unit;
    return (d>0?"高於 ":"低於 ")+fmt(Math.abs(d))+unit;
}
function syncPicker(){
    const map=new Map(rules.map(r=>[r.stock_code,r.stock_name]));
    const dropdown=$("radar-state-stock");
    dropdown.replaceChildren(new Option(map.size?"選擇已追蹤標的":"尚無追蹤標的",""));
    for(const [code,name] of map)dropdown.append(new Option(name+"　"+code,code));
    dropdown.disabled=map.size===0;
    dropdown.value=marketSelected&&map.has(marketSelected.stock_code)?marketSelected.stock_code:"";
    syncTrackingAction();
}
function syncTrackingAction(){
    if(!marketSelected)return;
    const count=rules.filter(r=>r.stock_code===marketSelected.stock_code).length;
    $("radar-state-tracking").textContent=!loaded?"追蹤清單尚未確認":count?"已有 "+count+" 筆追蹤條件":"尚未追蹤";
    $("radar-track-selected").textContent=count?"＋ 新增追蹤條件":"＋ 追蹤這檔";
    $("radar-track-selected").disabled=saving;
}
function render(){
    const met=rules.filter(r=>state(r)==="met").length,not=rules.filter(r=>state(r)==="not_met").length;
    $("radar-count-total").textContent=loaded?rules.length:"—";$("radar-count-met").textContent=loaded?met:"—";
    $("radar-count-not-met").textContent=loaded?not:"—";$("radar-count-pending").textContent=loaded?rules.length-met-not:"—";
    const list=$("radar-list"),f=$("radar-filter").value;
    list.replaceChildren();
    const visible=rules.filter(r=>f==="all"||(f==="pending"?!["met","not_met"].includes(state(r)):state(r)===f));
    if(!visible.length)list.append(el("p",!loaded?"無法確認追蹤清單，請重新整理。":rules.length?"沒有符合篩選的條件。":"還沒有追蹤條件。先搜尋股票，再按「追蹤這檔」，即可加入清單。","radar-empty"));
    for(const r of visible){
        const st=state(r),card=el("article",null,"radar-card"+(marketSelected?.stock_code===r.stock_code?" is-active":""));
        const head=el("div",null,"radar-card-head"),title=el("button",r.stock_name,"radar-stock-pick");
        title.type="button";title.append(el("span",r.stock_code,"radar-stock-code"));title.title="查看個股市場狀態";
        title.onclick=()=>selectMarket({stock_code:r.stock_code,stock_name:r.stock_name});
        head.append(title,el("span",statusLabel[st]||"待確認","radar-badge "+st));card.append(head,el("p",sentence(r),"radar-condition"));
        const values=el("div",null,"radar-values"),actual=el("div"),gap=el("div");
        actual.append(el("small",["error","unavailable","timeout","checking","queued"].includes(st)?"最近已知實際值":"實際值"),
            el("strong",Number.isFinite(r.last_actual_value)?fmt(r.last_actual_value)+(r.metric==="close_price"?" 元":"%"):"—"));
        gap.append(el("small","與目標的差距"),el("strong",difference(r)));values.append(actual,gap);card.append(values);
        let info="資料日期："+(r.last_data_date||"尚無");
        if(r.last_source)info+=" ｜ "+r.last_source;
        if(r.last_checked_at){
            const t=new Date(r.last_checked_at);
            if(!Number.isNaN(t.getTime()))info+=" ｜ 最近檢查："+t.toLocaleString("zh-TW",{timeZone:"Asia/Taipei",hour12:false});
        }
        if(st==="error"||st==="unavailable")info+=" ｜ "+(r.last_error||(st==="error"?"本次更新失敗，保留前次資料。":"有效資料不足，無法確認。"));
        if(localState.has(r.id))info+=" ｜ "+localState.get(r.id).message;
        card.append(el("p",info,"radar-meta"));
        const actions=el("div",null,"radar-actions");
        const view=el("button","看雷達","radar-view"),update=el("button",["error","timeout","unavailable"].includes(st)?"重試":"更新"),remove=el("button","刪除","radar-delete");
        for(const b of [view,update,remove])b.type="button";
        update.disabled=remove.disabled=st==="checking"||st==="queued";
        view.onclick=title.onclick;update.onclick=()=>enqueue([r.id]);
        remove.onclick=async()=>{
            if(!window.confirm("確定刪除這筆追蹤條件？"))return;
            remove.disabled=true;
            try{
                await api(app.dataset.url+"/"+r.id,"DELETE",undefined,12000);
                rules=rules.filter(item=>item.id!==r.id);localState.delete(r.id);syncPicker();render();feedback("已刪除追蹤條件。");
            }catch(e){feedback(e.message,true);remove.disabled=false;}
        };
        actions.append(view,update,remove);card.append(actions);list.append(card);
    }
    $("radar-refresh-all").disabled=pumping&&!queue.length&&active!=null&&rules.length===1;
}
function enqueue(ids){
    for(const id of ids){
        if(id!==active&&!queue.includes(id)&&rules.some(r=>r.id===id)){localState.delete(id);queue.push(id)}
    }
    render();pump();
}
async function pump(){
    if(pumping)return;
    pumping=true;let done=0,failed=0;
    while(queue.length){
        active=queue.shift();const id=active;
        render();feedback("正在檢查第 "+(done+1)+" 筆，尚有 "+queue.length+" 筆等待；可繼續搜尋或新增。");
        try{
            const res=await api(app.dataset.url+"/"+id+"/refresh","POST");
            const row=Array.isArray(res.data)?res.data.find(r=>r.id===id):null;
            if(!row)throw Error("未取得這筆規則的檢查結果。");
            rules=rules.map(r=>r.id===id?row:r);
            localState.delete(id);
            if(row.last_result==="error"||row.last_result==="unavailable")failed++;
        }catch(e){
            failed++;
            localState.set(id,{state:e.timeout?"timeout":"error",message:e.message});
            if(e.timeout){
                // Do not pile more calls onto a server that may still be blocked.
                queue=[];active=null;pumping=false;render();feedback(e.message+" 其餘條件未檢查。",true);return;
            }
        }
        done++;active=null;render();
    }
    pumping=false;render();
    if(done)feedback("已檢查 "+done+" 筆"+(failed?"，"+failed+" 筆待確認／失敗。":"，請查看各筆結果。"),failed>0);
}
function setupSearch(inputId,listId,onSelect){
    let version=0,timer,controller;
    const input=$(inputId),list=$(listId);
    function clear(){version++;clearTimeout(timer);if(controller)controller.abort();list.replaceChildren()}
    input.addEventListener("input",()=>{
        clear();if(inputId==="radar-stock-query"){selected=null;$("radar-selected").textContent="";preview()}
        const q=input.value.trim();if(!q)return;
        const seq=version;list.append(el("p","搜尋中…","radar-search-message"));
        timer=setTimeout(async()=>{
            controller=new AbortController();
            try{
                const url=new URL(app.dataset.searchUrl,location.origin);url.searchParams.set("q",q);
                const data=await api(url,"GET",undefined,15000,controller.signal);
                if(seq!==version)return;list.replaceChildren();
                for(const stock of Array.isArray(data.data)?data.data:[]){
                    if(typeof stock.stock_code!=="string"||typeof stock.stock_name!=="string")continue;
                    const b=el("button",stock.stock_name+"　"+stock.stock_code);b.type="button";
                    b.onclick=()=>{clear();input.value=stock.stock_name+"　"+stock.stock_code;onSelect(stock)};
                    list.append(b);
                }
                if(!list.children.length)list.append(el("p","找不到符合的股票或 ETF。","radar-search-message"));
            }catch(e){if(seq===version&&e.name!=="AbortError"){list.replaceChildren(el("p",e.message,"radar-search-message"));}}
        },220);
    });
    return clear;
}
const clearFormSearch=setupSearch("radar-stock-query","radar-suggestions",stock=>{
    selected=stock;$("radar-selected").textContent="已選擇："+stock.stock_name+"（"+stock.stock_code+"）";preview();
});
const clearMarketSearch=setupSearch("radar-state-query","radar-state-suggestions",stock=>{ $("radar-state-query").value=""; selectMarket(stock); });
function configure(){
    const m=metric(),op=$("radar-operator"),isPrice=m==="close_price",isReturn=m==="period_return_pct";
    const opts=isPrice?[["gte","達到或高於"],["gt","高於"],["lte","等於或低於"],["lt","低於"]]:
        isReturn?[["gte","上漲至少"],["lte","下跌至少"]]:[["gt","高於近期平均"],["lt","低於近期平均"]];
    op.replaceChildren(new Option("請選擇",""),...opts.map(([v,t])=>new Option(t,v)));
    $("radar-period-wrap").hidden=!isReturn;$("radar-period").required=isReturn;
    $("radar-threshold-wrap").hidden=!isPrice&&!isReturn;$("radar-threshold").required=isPrice||isReturn;
    $("radar-threshold").min=isPrice?"0.0001":"0";$("radar-threshold").value="";$("radar-op-label").textContent=isPrice?"價格是否…":isReturn?"想追蹤上漲還是下跌？":"想知道高於還是低於平均？";
    $("radar-hint").textContent=isPrice?"以最新有效收盤價，和你自行設定的金額比較。":isReturn?"請輸入正數，系統依選擇的方向比較價格變化（不含股息）。":"自動比較最近 20 個完整交易日的平均收盤價，不需自行輸入數值。";
    updateFields();
}
function updateFields(){
    const m=metric(),op=$("radar-operator").value,isPrice=m==="close_price";
    $("radar-threshold-label").textContent=isPrice?"你的目標價格是多少元？":op==="lte"?"你想追蹤下跌多少％？":"你想追蹤上漲多少％？";
    $("radar-threshold").max=(m==="period_return_pct"&&op==="lte")?"100":"1000000000000";
    preview();
}
function payload(){
    const m=metric(),op=$("radar-operator").value,s=$("radar-threshold").value.trim();
    if(!selected||!op||(m==="period_return_pct"&&!$("radar-period").value)||(m!=="ma20_gap_pct"&&!s))return null;
    let t=m==="ma20_gap_pct"?0:Number(s);if(!Number.isFinite(t)||t<0)return null;
    if(m==="period_return_pct"&&op==="lte")t=-t;
    return {stock_code:selected.stock_code,metric:m,operator:op,threshold:t,period:m==="period_return_pct"?$("radar-period").value:"3mo"};
}
function preview(){const body=payload();$("radar-preview").textContent=body?"你將追蹤："+selected.stock_name+"："+sentence(body):""}
document.querySelectorAll('input[name="metric"]').forEach(r=>r.addEventListener("change",configure));
$("radar-operator").addEventListener("change",updateFields);$("radar-threshold").addEventListener("input",preview);$("radar-period").addEventListener("change",preview);
function openTrackingForm(stock=null){
    if(saving)return;
    $("radar-form").reset();selected=null;clearFormSearch();
    $("radar-selected").textContent="";formError("");
    if(stock){
        selected={stock_code:stock.stock_code,stock_name:stock.stock_name};
        $("radar-stock-query").value=selected.stock_name+"　"+selected.stock_code;
        $("radar-selected").textContent="已選擇："+selected.stock_name+"（"+selected.stock_code+"）";
    }
    configure();
    $("radar-dialog").showModal();
}
$("radar-open").onclick=()=>openTrackingForm();
$("radar-track-selected").onclick=()=>{if(marketSelected)openTrackingForm(marketSelected)};
$("radar-close").onclick=()=>{if(!saving)$("radar-dialog").close()};
$("radar-dialog").addEventListener("cancel",e=>{if(saving)e.preventDefault()});
$("radar-filter").onchange=render;
$("radar-refresh-all").onclick=()=>{if(!rules.length){feedback("請先新增追蹤條件。");return;}enqueue(rules.map(r=>r.id))};
$("radar-form").addEventListener("submit",async e=>{
    e.preventDefault();if(saving)return;formError("");const body=payload();
    if(!body){formError("請選擇股票及完整追蹤條件。");return}
    saving=true;syncTrackingAction();$("radar-submit").disabled=true;$("radar-close").disabled=true;$("radar-submit").textContent="儲存中…";
    let saved=false;
    try{
        const result=await api(app.dataset.url,"POST",body,25000);saved=true;
        $("radar-dialog").close();feedback("條件已儲存，正在準備自動檢查。");
        const response=await api(app.dataset.url,"GET",undefined,10000),row=response.data?.find(r=>r.id===result.id);
        if(!row)throw Error("已儲存，但清單尚未取得新規則，請重新整理。");
        if(!rules.some(r=>r.id===row.id))rules.unshift(row);
        loaded=true;$("radar-filter").value="all";syncPicker();render();enqueue([row.id]);
        if(marketSelected?.stock_code!==row.stock_code)selectMarket(row);
    }catch(err){if(saved)feedback(err.message,true);else formError(err.message+(err.timeout?" 請先關閉表單確認清單，避免重複送出。":""));}
    finally{saving=false;syncTrackingAction();$("radar-submit").disabled=false;$("radar-close").disabled=false;$("radar-submit").textContent="儲存並自動檢查";}
});
function selectMarket(stock){
    if(!stock||!stock.stock_code)return;
    marketSelected={stock_code:stock.stock_code,stock_name:stock.stock_name};
    clearMarketSearch();$("radar-state-query").value="";syncPicker();render();loadMarket();
}
$("radar-state-stock").onchange=()=>{
    const code=$("radar-state-stock").value;
    const stock=rules.find(r=>r.stock_code===code);
    if(stock)selectMarket(stock);else syncPicker();
};
$("radar-state-retry").onclick=loadMarket;
function clearMarket(){
    if(chart){chart.clear()}
    $("radar-chart").hidden=true;$("radar-partial-chart").hidden=true;$("radar-partial-chart").replaceChildren();$("radar-axes").replaceChildren();$("radar-state-empty").hidden=false;
    $("radar-state-retry").hidden=true;
}
function hasRank(a){return Number.isFinite(a?.percentile)&&a.percentile>=0&&a.percentile<=100;}
function renderPartialRadar(axes){
    // Missing values have NO point and are never converted to zero. Only draw
    // line segments when both adjacent points are verified; do not close a shape.
    const ns="http://www.w3.org/2000/svg", container=$("radar-partial-chart");
    const svg=(tag,attrs,text)=>{const n=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs||{}))n.setAttribute(k,v);if(text!=null)n.textContent=text;return n;};
    const cx=180,cy=158,r=91;
    const at=(i,f)=>{const t=-Math.PI/2+i*2*Math.PI/5;return [cx+r*f*Math.cos(t),cy+r*f*Math.sin(t)]};
    const root=svg("svg",{viewBox:"0 0 360 310",role:"img","aria-label":axes.map(a=>a.label+"："+(hasRank(a)?a.percentile+" 百分位":"無百分位")).join("，")});
    for(const scale of [1,.8,.6,.4,.2]){
        const points=axes.map((_,i)=>at(i,scale).join(",")).join(" ");
        root.append(svg("polygon",{points,fill:scale===1?"#eef7f4":"none",stroke:"#cbded8","stroke-width":1}));
    }
    for(let i=0;i<5;i++){
        const [x,y]=at(i,1);
        root.append(svg("line",{x1:cx,y1:cy,x2:x,y2:y,stroke:"#c9dcd6","stroke-width":1}));
        const [lx,ly]=at(i,1.34);
        root.append(svg("text",{x:lx,y:ly-3,"text-anchor":"middle",fill:"#34554f","font-size":12},axes[i].label));
        root.append(svg("text",{x:lx,y:ly+12,"text-anchor":"middle",fill:hasRank(axes[i])?"#087970":"#896a47","font-size":11},hasRank(axes[i])?fmt(axes[i].percentile)+" 百分位":"缺資料"));
    }
    for(let i=0;i<5;i++){
        const next=(i+1)%5;
        if(!hasRank(axes[i])||!hasRank(axes[next]))continue;
        const [x1,y1]=at(i,axes[i].percentile/100),[x2,y2]=at(next,axes[next].percentile/100);
        root.append(svg("line",{x1,y1,x2,y2,stroke:"#087970","stroke-width":2.5,"stroke-linecap":"round"}));
    }
    for(let i=0;i<5;i++){
        if(!hasRank(axes[i]))continue;
        const [x,y]=at(i,axes[i].percentile/100);
        root.append(svg("circle",{cx:x,cy:y,r:4.5,fill:"#087970",stroke:"#fff","stroke-width":1.5}));
    }
    container.replaceChildren(root,el("p","已確認 "+axes.filter(hasRank).length+"／5 個指標；缺項不以零代替。","radar-partial-note"));
    container.hidden=false;$("radar-state-empty").hidden=true;
}
async function loadMarket(){
    if(!marketSelected)return;
    const seq=++marketSeq;if(marketController)marketController.abort();marketController=new AbortController();
    clearMarket();$("radar-state-summary").hidden=false;
    $("radar-state-name").textContent=marketSelected.stock_name+"　"+marketSelected.stock_code;
    $("radar-state-info").textContent="正在取得收盤行情";
    $("radar-state-price").textContent="—";
    $("radar-state-empty").textContent="正在取得有效歷史收盤資料…";
    try{
        const url=new URL(app.dataset.stateUrl,location.origin);url.searchParams.set("code",marketSelected.stock_code);
        const response=await api(url,"GET",undefined,45000,marketController.signal);
        if(seq!==marketSeq)return;
        const d=response.data;
        if(!d||d.stock_code!==marketSelected.stock_code||!Array.isArray(d.axes))throw Error("市場資料格式不正確。");
        $("radar-state-name").textContent=d.stock_name+"　"+d.stock_code;
        $("radar-state-price").textContent=Number.isFinite(d.latest_close)?fmt(d.latest_close)+" 元":"—";
        $("radar-state-info").textContent="資料日期："+(d.data_date||"—")+" ｜ "+(d.source||"來源未知")+(d.stale?" ｜ 資料可能延遲":"");
        $("radar-state-retry").hidden=false;
        const complete=d.axes.length===5&&d.axes.every(hasRank);
        if(complete&&typeof echarts!=="undefined"){
            $("radar-state-empty").hidden=true;$("radar-chart").hidden=false;
            chart=chart||echarts.init($("radar-chart"));chart.resize();
            chart.setOption({animation:false,tooltip:{trigger:"item",renderMode:"richText",formatter:()=>d.axes.map(a=>a.label+"："+fmt(a.actual)+a.unit+"（"+a.percentile+" 百分位）").join("\n")},radar:{center:["50%","50%"],radius:"71%",splitNumber:5,indicator:d.axes.map(a=>({name:a.label.length>5?a.label.slice(0,4)+"\n"+a.label.slice(4):a.label,max:100})),axisName:{color:"#43635d",fontSize:12},splitArea:{areaStyle:{color:["#f1f8f5","#e7f3ee"]}},splitLine:{lineStyle:{color:"#c8ded8"}},axisLine:{lineStyle:{color:"#aacbc3"}}},series:[{type:"radar",data:[{value:d.axes.map(a=>a.percentile),name:"歷史百分位"}],itemStyle:{color:"#087970"},lineStyle:{width:3},areaStyle:{color:"#2fae97",opacity:.25}}]});
        }else if(d.axes.length===5&&d.axes.some(hasRank)){
            renderPartialRadar(d.axes);
        }else{$("radar-state-empty").replaceChildren(el("strong","歷史百分位暫未取得"),el("p","先查看已取得的原始行情；參考樣本不足時不會填入分數。"));}
        for(const a of d.axes){
            const block=el("div",null,"radar-axis"),head=el("div",null,"radar-axis-title");
            const percentile=hasRank(a);
            head.append(el("strong",a.label),el("span",percentile?fmt(a.percentile)+" 百分位":"無百分位","radar-axis-rank"));
            block.append(head);
            if(percentile){const track=el("div",null,"radar-axis-track"),fill=el("span");fill.style.width=a.percentile+"%";track.append(fill);block.append(track);}
            block.append(el("p",Number.isFinite(a.actual)?fmt(a.actual)+" "+a.unit:"原始值無資料","radar-axis-value"));
            if(a.reason)block.append(el("p",a.reason,"radar-axis-reason"));
            const details=el("details");details.append(el("summary","如何計算？"),el("p",a.definition+"。"+(a.source?"來源："+a.source+"。":"")+"有效參考期："+(a.reference_start||"—")+" 至 "+(a.reference_end||"—")+"，"+a.samples+" 筆。"));block.append(details);$("radar-axes").append(block);
        }
    }catch(e){if(seq===marketSeq&&e.name!=="AbortError"){$("radar-state-empty").textContent=e.message;$("radar-state-info").textContent="本次查詢未成功";$("radar-state-retry").hidden=false;}}
}
window.addEventListener("resize",()=>{if(chart&&!$("radar-chart").hidden)chart.resize()});
if(typeof ResizeObserver!=="undefined")new ResizeObserver(()=>{if(chart&&!$("radar-chart").hidden)chart.resize()}).observe($("radar-chart"));
configure();
api(app.dataset.url,"GET",undefined,10000).then(res=>{
    if(!Array.isArray(res.data))throw Error("追蹤清單格式錯誤。");
    rules=res.data;loaded=true;syncPicker();render();
    if(rules.length){
        if(!marketSelected)selectMarket(rules[0]);
        // Existing valid results are shown from storage. Pending rules only:
        // check a small number on entry; never force a full refresh every visit.
        enqueue(rules.filter(r=>r.last_result==="pending").slice(0,5).map(r=>r.id));
    }
}).catch(e=>{render();feedback(e.message,true)});
})();
