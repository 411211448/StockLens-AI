/* StockLens decision journal. The journal API, member and cost contracts are unchanged. */
(() => {
    "use strict";
    const CODE = /^[0-9]{4,6}[A-Z]?$/;
    const PRICE = /^[0-9]{1,9}(?:\.[0-9]{1,6})?$/;
    const LIMIT_QTY = 1000000000;
    const STRATEGIES = ["定期投入", "長期持有", "股息投資", "成長型投資", "波段交易", "資產配置"];
    const REASONS = {
        BUY: ["依原計畫投入", "符合事先設定的研究條件", "符合技術指標條件", "資產配置調整", "其他理由"],
        SELL: ["達到原定目標", "執行原有風險管理計畫", "原先投資假設改變", "資產配置調整", "資金需求", "其他理由"]
    };
    function taipeiToday(now = Date.now()) {
        return new Date(now + 8 * 60 * 60 * 1000).toISOString().slice(0, 10);
    }
    function micros(price, quantity) {
        if (typeof price !== "string" || !PRICE.test(price)) return null;
        const [whole, decimal = ""] = price.split(".");
        const p = BigInt(whole) * 1000000n + BigInt(decimal.padEnd(6, "0"));
        if (p <= 0n || !Number.isSafeInteger(quantity) || quantity < 1 || quantity > LIMIT_QTY) return null;
        return p * BigInt(quantity);
    }
    function money(value) {
        if (value === null) return "—";
        const whole = (value / 1000000n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
        const fraction = (value % 1000000n).toString().padStart(6, "0").replace(/0+$/, "").padEnd(2, "0");
        return whole + "." + fraction + " 元";
    }
    function monthKeys(today) {
        const current = today.slice(0, 7);
        const ym = current.split("-").map(Number);
        const previous = new Date(Date.UTC(ym[0], ym[1] - 2, 1)).toISOString().slice(0, 7);
        return {current, previous};
    }
    function monthStats(trades, total, today) {
        const key = monthKeys(today).current;
        const first = key + "-01";
        // API is sorted date DESC, id DESC and capped at 200. Never imply a partial month is complete.
        const oldest = trades[trades.length - 1];
        if (total > trades.length && (!oldest || oldest.trade_date >= first)) return null;
        const month = trades.filter(t => t.trade_date >= first && t.trade_date <= today);
        let buy = 0n, sell = 0n, reasons = 0;
        for (const trade of month) {
            const value = micros(trade.unit_price, Number(trade.quantity));
            if (value === null || !["BUY", "SELL"].includes(trade.side)) return null;
            if (trade.side === "BUY") buy += value;
            else sell += value;
            if (String(trade.reason || "").trim()) reasons++;
        }
        return {count: month.length, buy, sell, reasons};
    }
    function payloadFrom(values, today) {
        const code = String(values.stock_code || "").trim().toUpperCase();
        const name = String(values.stock_name || "").trim();
        const price = String(values.unit_price || "").trim();
        const quantityText = String(values.quantity || "").trim();
        const quantity = Number(quantityText);
        if (!CODE.test(code) || !name || Array.from(name).length > 50) throw new Error("請先選擇股票或 ETF，或手動填寫正確的代號及名稱。");
        if (!/^\d+$/.test(quantityText) || micros(price, quantity) === null) throw new Error("請輸入有效的每股成交價格及正整數股數。");
        const date = String(values.trade_date || "");
        if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || date > today) throw new Error("請確認交易日期，不可晚於今天。");
        if (!["BUY", "SELL"].includes(values.side)) throw new Error("請選擇買進或賣出。");
        const text = {};
        for (const [key, limit] of [["strategy",100],["reason",1000],["note",2000]]) {
            const value = String(values[key] || "").trim();
            if (Array.from(value).length > limit) throw new Error("文字超出長度限制，請縮短後再儲存。");
            text[key] = value;
        }
        return {stock_code:code, stock_name:name, trade_date:date, side:values.side, unit_price:price, quantity, ...text};
    }
    function reasonParts(value) {
        return String(value || "").split("；").map(item => item.trim()).filter(Boolean);
    }
    function toggleReason(value, phrase) {
        const old = String(value || "").trim();
        const parts = reasonParts(old);
        if (parts.includes(phrase)) return parts.filter(item => item !== phrase).join("；");
        return old ? old + "；" + phrase : phrase;
    }
    function matches(trade, filters, today) {
        const query = filters.query.trim().toLocaleLowerCase();
        const keys = monthKeys(today);
        if (query && ![trade.stock_code,trade.stock_name,trade.strategy,trade.reason,trade.note].some(v=>String(v||"").toLocaleLowerCase().includes(query))) return false;
        if (filters.side && trade.side !== filters.side) return false;
        if (filters.period && !trade.trade_date.startsWith((filters.period==="month"?keys.current:keys[filters.period]) || "!")) return false;
        if (filters.strategy === "missing" && String(trade.strategy || "").trim()) return false;
        if (filters.strategy.startsWith("v:") && trade.strategy !== filters.strategy.slice(2)) return false;
        return true;
    }
    // Export pure functions for local tests; no network or browser needed.
    if (typeof module !== "undefined" && module.exports) {
        module.exports = {taipeiToday,micros,money,monthKeys,monthStats,payloadFrom,toggleReason,matches};
        return;
    }

    const $ = id => document.getElementById(id);
    const form = $("journal-form");
    if (!form) return;
    const rows = $("journal-rows"), empty = $("journal-empty"), count = $("journal-count");
    const save = $("journal-save"), cancel = $("journal-cancel"), reload = $("journal-reload");
    const newButton = $("journal-new"), formTitle = $("journal-form-title");
    const drawer=$("journal-form-panel"), closeButton=$("journal-close"), reconcile=$("journal-reconcile");
    const filterToggle=$("journal-filter-toggle"), advancedFilters=$("journal-advanced-filters");
    const search = $("journal-stock-search"), results = $("journal-stock-results"), searchStatus = $("journal-search-status");
    const manualFields = $("journal-manual-fields"), manualToggle = $("journal-manual-toggle");
    const searchButton = $("journal-search-button");
    const apiUrl = form.dataset.url, searchUrl = form.dataset.searchUrl;
    const fields = ["stock_code","stock_name","trade_date","side","unit_price","quantity","strategy","reason","note"];
    const field = name => form.elements.namedItem(name);
    const readValues = () => Object.fromEntries(fields.map(key => [key,field(key).value]));
    let trades = [], total = 0, loaded = false, editingId = null, busy = false;
    let searchTimer = null, searchController = null, searchVersion = 0;
    let selectedSource = "", baseline = "", page = 0, mustReload = false;
    let pendingDraft=false, lastTrigger=null, focusAfterBusy=false;
    const PAGE_SIZE = 8;

    function node(tag, cls, text) {
        const el = document.createElement(tag);
        if (cls) el.className = cls;
        if (text !== undefined) el.textContent = text;
        return el;
    }
    function btn(label, cls, action) {
        const b = node("button",cls,label);
        b.type = "button";
        b.disabled = busy;
        b.addEventListener("click",action);
        return b;
    }
    function message(text, type="info", id="journal-status") {
        $(id).textContent = text;
        $(id).dataset.type = type;
    }
    function setBusy(flag) {
        busy = flag;
        form.querySelectorAll("input,select,textarea,button").forEach(el => {el.disabled = flag;});
        rows.querySelectorAll("button").forEach(el=>{el.disabled=flag;});
        reload.disabled = flag;
        newButton.disabled = flag;
        save.disabled = flag || mustReload;
        closeButton.disabled=flag;
        reconcile.hidden=!mustReload;
        reconcile.disabled=flag;
        rows.querySelectorAll("button").forEach(el=>{el.disabled=flag||mustReload;});
        if (!flag && drawer.open) {renderContext();renderQuote();}
        if (!flag && focusAfterBusy) { focusAfterBusy=false; restoreFocus(); }
    }
    function clearSearch() {
        searchVersion++;
        clearTimeout(searchTimer);
        if (searchController) searchController.abort();
        searchController = null;
        results.replaceChildren();
        results.hidden = true;
        searchStatus.textContent = "";
    }
    function setManual(open) {
        manualFields.hidden = !open;
        field("stock_code").readOnly = !open;
        field("stock_name").readOnly = !open;
        manualToggle.setAttribute("aria-expanded",String(open));
        manualToggle.textContent = open ? "收合手動輸入" : "找不到標的？手動輸入";
        if (open) {
            clearSearch();
            field("stock_code").focus();
        }
    }
    function syncSelection() {
        const code = field("stock_code").value.trim().toUpperCase();
        const name = field("stock_name").value.trim();
        const valid = CODE.test(code) && name.length>0;
        $("journal-stock-selected").hidden = !valid;
        $("journal-selected-name").textContent = name;
        $("journal-selected-code").textContent = code;
        $("journal-selected-source").textContent = selectedSource;
        if(drawer.open)updateAssistance();
    }
    function selectStock(stock,source="市場清單") {
        if (busy) return;
        clearSearch();
        field("stock_code").value = stock.stock_code;
        field("stock_name").value = stock.stock_name;
        selectedSource = source;
        search.value = stock.stock_code + " " + stock.stock_name;
        setManual(false);
        syncSelection();
        field("trade_date").focus();
    }
    async function doSearch() {
        if (busy) return;
        clearSearch();
        const query = search.value.trim();
        if (!query) { searchStatus.textContent = "請輸入股票名稱或代號。"; return; }
        if (query.length < 2) { searchStatus.textContent = "請至少輸入兩個字元。"; return; }
        const version = searchVersion;
        const controller = new AbortController();
        searchController = controller;
        searchStatus.textContent = "正在查詢股票與 ETF…";
        const timer = setTimeout(()=>controller.abort(),12000);
        try {
            const url = new URL(searchUrl,window.location.href);
            url.searchParams.set("q",query);
            const response = await fetch(url.href,{credentials:"same-origin",cache:"no-store",signal:controller.signal});
            if (response.status === 401) {
                window.location.assign(form.dataset.loginUrl);
                return;
            }
            const data = await response.json().catch(()=>null);
            if (version !== searchVersion) return;
            if (!response.ok || !Array.isArray(data?.data)) throw new Error("市場清單無法取得");
            const stocks = data.data.filter(s => typeof s?.stock_code==="string" && CODE.test(s.stock_code) && typeof s.stock_name==="string" && s.stock_name.trim() && s.stock_name.length<=50);
            if (!stocks.length) {
                searchStatus.textContent = "找不到相符標的，可改用其他關鍵字或手動輸入。";
                return;
            }
            for (const stock of stocks.slice(0,10)) {
                const b = btn(stock.stock_name + "　" + stock.stock_code,"dj-search-result",()=>selectStock(stock));
                results.appendChild(b);
            }
            results.hidden = false;
            searchStatus.textContent = "請選擇正確的標的。";
        } catch (error) {
            if (version===searchVersion) searchStatus.textContent = "股票查詢暫時失敗或逾時。可按搜尋重試，或手動輸入。";
        } finally {
            clearTimeout(timer);
            if (version===searchVersion) searchController = null;
        }
    }
    search.addEventListener("input",()=>{
        clearSearch();
        field("stock_code").value = "";
        field("stock_name").value = "";
        selectedSource = "";
        syncSelection();
        if (search.value.trim().length>=2) searchTimer=setTimeout(doSearch,350);
    });
    search.addEventListener("keydown",event=>{
        if (event.key==="Enter") {
            event.preventDefault();
            doSearch();
        } else if (event.key==="ArrowDown" && !results.hidden) {
            event.preventDefault();
            results.querySelector("button")?.focus();
        } else if (event.key==="Escape") {
            clearSearch();
        }
    });
    results.addEventListener("keydown",event=>{
        if (event.key==="Escape") { clearSearch(); search.focus(); }
        if (event.key==="ArrowDown" || event.key==="ArrowUp") {
            event.preventDefault();
            const options = [...results.querySelectorAll("button")];
            const offset=event.key==="ArrowDown"?1:-1;
            const next=options[options.indexOf(document.activeElement)+offset];
            if (next) next.focus(); else search.focus();
        }
    });
    searchButton.addEventListener("click",doSearch);
    manualToggle.addEventListener("click",()=>setManual(manualFields.hidden));
    for (const key of ["stock_code","stock_name"]) {
        field(key).addEventListener("input",()=>{
            selectedSource="手動輸入";
            search.value="";
            syncSelection();
        });
    }

    // Independent read-only assistance, never required for saving a valid manual trade.
    let ctx=null,ctxKey="",ctxRequest=null,ctxVersion=0,ctxState="";
    let quote=null,quoteCode="",quoteRequest=null,quoteVersion=0,quoteState="",quoteTimer=null;
    let previewRequest=null,previewVersion=0,previewTimer=null;
    const contextUrl=form.dataset.contextUrl,quoteUrl=form.dataset.quoteUrl,previewUrl=form.dataset.previewUrl;
    function stockCode(){const code=field("stock_code").value.trim().toUpperCase();return CODE.test(code)&&field("stock_name").value.trim()?code:"";}
    function prettyDecimal(value){
        if(typeof value!=="string" || !/^-?\d+(?:\.\d+)?$/.test(value))return "—";
        const [whole,fraction]=value.split(".");
        return whole.replace(/\B(?=(\d{3})+(?!\d))/g,",")+(fraction===undefined?"":"."+fraction);
    }
    function units(q){return Number.isSafeInteger(q)?q.toLocaleString("zh-TW")+" 股":"—";}
    function signed(v){return typeof v==="string" && !v.startsWith("-") && /[1-9]/.test(v)?"+"+prettyDecimal(v):prettyDecimal(v);}
    function sign(v){return typeof v!=="string"?"zero":v.startsWith("-")?"negative":/[1-9]/.test(v)?"positive":"zero";}
    function makeRequest(url,params={}){
        const u=new URL(url,window.location.href);
        for(const [key,value] of Object.entries(params))if(value!==null&&value!==undefined)u.searchParams.set(key,String(value));
        return u.href;
    }
    async function assistFetch(url,controller,payload){
        const timer=setTimeout(()=>controller.abort(),15000);
        const options={credentials:"same-origin",cache:"no-store",signal:controller.signal,method:payload?"POST":"GET",headers:{}};
        if(payload){options.headers["X-CSRF-Token"]=form.dataset.csrfToken;options.headers["Content-Type"]="application/json";options.body=JSON.stringify(payload);}
        try{
            const response=await fetch(url,options);
            if(response.status===401){window.location.assign(form.dataset.loginUrl);throw new Error("登入狀態已失效");}
            const result=await response.json().catch(()=>null);
            if(!response.ok||result?.status!=="ok"||!result.data)throw new Error(result?.message||"資料暫時無法取得");
            return result.data;
        }finally{clearTimeout(timer);}
    }
    function selectedPosition(){return ctx?.positions.find(pos=>pos.stock_code===stockCode())||null;}
    function renderContext(){
        const selling=field("side").value==="SELL",code=stockCode(),pos=selectedPosition();
        $("journal-holding-picker").hidden=!selling;
        const select=$("journal-position-select");
        select.replaceChildren(new Option("選擇持股",""));
        if(ctx)for(const item of ctx.positions)select.add(new Option(item.stock_name+" "+item.stock_code+" · "+units(item.quantity),item.stock_code));
        select.value=pos?.stock_code||"";
        select.disabled=busy||!ctx||!ctx.positions.length;
        $("journal-context-retry").hidden=ctxState!=="error";
        $("journal-context-retry").disabled=busy;
        $("journal-holding-status").textContent=ctxState==="loading"?"正在查詢交易當時的持股…":ctxState==="error"?"持股暫時無法查詢，可重新查詢或直接搜尋標的。":ctx&&!ctx.positions.length?"該交易時點尚無已記錄持股；若有外部持股，請先補記原始買進。":ctx?"依選定交易日期與同日交易順序。":"請先選擇交易日期。";
        $("journal-position-card").hidden=!code;
        $("journal-position-date").textContent=field("trade_date").value;
        $("journal-held-qty").textContent=ctx?units(pos?.quantity??0):"—";
        $("journal-held-avg").textContent=pos?prettyDecimal(pos.average_cost.replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "")):"—";
        $("journal-position-note").textContent=ctxState==="loading"?"查詢中…":ctxState==="error"?"無法確認持股成本；請重試，儲存時仍會由伺服器核對。":ctx&&!pos?"此交易時點日誌無該標的持股。":ctx?"依日誌移動加權平均成本；未含費用、股利及公司行動調整。":"請先選擇有效交易日期。";
        $("journal-quantity-actions").hidden=!selling||!pos||pos.quantity<1;
        $("journal-half").disabled=busy||!pos||pos.quantity<2||Math.floor(pos.quantity/2)>LIMIT_QTY;
        $("journal-all").disabled=busy||!pos||pos.quantity<1||pos.quantity>LIMIT_QTY;
    }
    async function refreshContext(force=false){
        if(!drawer.open||!contextUrl)return;
        const date=field("trade_date").value;
        const key=date+"|"+(editingId??"");
        if(!force&&key===ctxKey){renderContext();return;}
        ctxKey=key;ctx=null;
        if(ctxRequest)ctxRequest.abort();
        const version=++ctxVersion;
        if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||date>taipeiToday()){
            ctxState="";renderContext();queuePreview();return;
        }
        ctxState="loading";renderContext();queuePreview();
        const controller=new AbortController();ctxRequest=controller;
        try{
            const value=await assistFetch(makeRequest(contextUrl,{date,edit_id:editingId}),controller);
            if(version!==ctxVersion||!drawer.open)return;
            if(value.trade_date!==date||value.edit_id!==editingId||!Array.isArray(value.positions)||
                value.positions.some(p=>!CODE.test(p.stock_code)||!Number.isSafeInteger(p.quantity)||p.quantity<=0))throw new Error("持股資料格式不正確");
            ctx=value;ctxState="ok";
        }catch(error){if(version!==ctxVersion||!drawer.open)return;ctx=null;ctxState="error";}
        finally{if(version===ctxVersion&&drawer.open){ctxRequest=null;renderContext();queuePreview();}}
    }
    function quoteCanFill(){
        // Today's input may explicitly use the previous close as a reference.
        // Historical trades may only use a matching quote date, never today's quote.
        const date=field("trade_date").value;
        return quote?.status==="available"&&PRICE.test(quote.price)&&
            (date===taipeiToday()||date===quote.data_date);
    }
    function renderQuote(){
        const code=stockCode();
        $("journal-quote-card").hidden=!code;
        $("journal-quote-value").textContent=quote?.status==="available"?prettyDecimal(quote.price)+" 元":"—";
        $("journal-quote-retry").disabled=busy||quoteState==="loading";
        $("journal-quote-fill").hidden=!quoteCanFill();
        $("journal-quote-fill").disabled=busy||!quoteCanFill();
        $("journal-quote-meta").textContent=quote?.status==="available"?
            "資料日 "+quote.data_date+" · "+quote.source+" · 截止日 "+quote.target_date:
            quoteState==="loading"?"正在查詢收盤資料…":quoteState==="error"?"行情暫時無法取得，請重查或手填成交價。":quote?.reason||"等待行情資料。";
        $("journal-quote-note").textContent=quote?.status==="available"?
            (quoteCanFill()?(quote.freshness+" 僅供參考，請依實際成交價填寫。"):
                "所選歷史交易日期與收盤資料日不同，不可帶入；請依實際成交紀錄填寫。"):"";
    }
    function queueQuote(force=false){
        if(!drawer.open||!quoteUrl)return;
        const code=stockCode();
        if(!force&&quoteCode===code){renderQuote();return;}
        quoteCode=code;quote=null;quoteState=code?"loading":"";
        if(quoteRequest)quoteRequest.abort();
        clearTimeout(quoteTimer);
        const version=++quoteVersion;renderQuote();
        if(!code)return;
        quoteTimer=setTimeout(async()=>{
            const controller=new AbortController();quoteRequest=controller;
            try{
                const value=await assistFetch(makeRequest(quoteUrl,{code}),controller);
                if(version!==quoteVersion||!drawer.open||stockCode()!==code)return;
                if(value.stock_code!==code || !["available","unavailable"].includes(value.status) ||
                   (value.status==="available"&&(!PRICE.test(value.price)||!/^\d{4}-\d{2}-\d{2}$/.test(value.data_date)||!value.source)))throw new Error("行情格式不正確");
                quote=value;quoteState="ok";
            }catch(error){if(version!==quoteVersion||!drawer.open)return;quote=null;quoteState="error";}
            finally{if(version===quoteVersion&&drawer.open){quoteRequest=null;renderQuote();}}
        },force?0:200);
    }
    function queuePreview(){
        if(!drawer.open||!previewUrl)return;
        clearTimeout(previewTimer);
        if(previewRequest)previewRequest.abort();
        const version=++previewVersion;
        const selling=field("side").value==="SELL";
        $("journal-preview-card").hidden=!selling;
        $("journal-preview-values").hidden=true;
        if(!selling)return;
        const status=$("journal-preview-status");
        if(!stockCode()){status.textContent="選擇標的後即可試算。";return;}
        if(!ctx){status.textContent=ctxState==="loading"?"等待持股資料…":"持股資料未確認，暫不可試算。";return;}
        const pos=selectedPosition();
        if(!pos){status.textContent="日誌沒有該標的的持股，請先補齊交易紀錄。";return;}
        let trade;
        try{trade=payloadFrom(readValues(),taipeiToday());}
        catch(error){status.textContent="輸入有效成交價與股數後即可試算。";return;}
        if(trade.quantity>pos.quantity){status.textContent="超過可賣股數（"+units(pos.quantity)+"），請修改。";return;}
        status.textContent="正在計算…";
        const editId=editingId;
        previewTimer=setTimeout(async()=>{
            const controller=new AbortController();previewRequest=controller;
            try{
                const value=await assistFetch(makeRequest(previewUrl),controller,{trade,edit_id:editId});
                if(version!==previewVersion||!drawer.open)return;
                if(value.stock_code!==trade.stock_code||value.trade_date!==trade.trade_date||value.side!=="SELL")throw new Error("試算格式不正確");
                $("journal-sale-cost").textContent=prettyDecimal(value.sale_cost)+" 元";
                $("journal-sale-profit").textContent=signed(value.gross_realized_profit)+" 元";
                $("journal-sale-profit").dataset.sign=sign(value.gross_realized_profit);
                $("journal-sale-return").textContent=value.gross_return_pct===null?"—":signed(value.gross_return_pct)+"%";
                $("journal-sale-return").dataset.sign=sign(value.gross_return_pct);
                $("journal-after-qty").textContent=units(value.after_quantity);
                status.textContent="";
                $("journal-preview-values").hidden=false;
            }catch(error){if(version===previewVersion&&drawer.open)status.textContent=error.name==="AbortError"?"試算暫時逾時；修改股數或價格可重試。":String(error.message||"試算暫時失敗");}
            finally{if(version===previewVersion)previewRequest=null;}
        },250);
    }
    function updateAssistance(){
        if(!drawer.open)return;
        renderContext();queueQuote();queuePreview();
    }
    function stopAssistance(){
        ++ctxVersion;++quoteVersion;++previewVersion;
        ctxRequest?.abort();quoteRequest?.abort();previewRequest?.abort();
        clearTimeout(quoteTimer);clearTimeout(previewTimer);
        ctxRequest=quoteRequest=previewRequest=null;
        ctx=null;ctxKey="";ctxState="";quote=null;quoteCode="";quoteState="";
    }
    $("journal-position-select").addEventListener("change",()=>{
        const pos=ctx?.positions.find(item=>item.stock_code===$("journal-position-select").value);
        if(pos)selectStock(pos,"我的持股");
    });
    $("journal-context-retry").addEventListener("click",()=>refreshContext(true));
    $("journal-quote-retry").addEventListener("click",()=>queueQuote(true));
    $("journal-quote-fill").addEventListener("click",()=>{
        if(busy||!quoteCanFill())return;
        if(field("unit_price").value.trim()&&!window.confirm("確定以參考收盤價取代目前輸入的成交價？"))return;
        field("unit_price").value=quote.price;syncAmount();
    });
    $("journal-half").addEventListener("click",()=>{
        const p=selectedPosition();if(busy||!p||p.quantity<2||Math.floor(p.quantity/2)>LIMIT_QTY)return;
        field("quantity").value=String(Math.floor(p.quantity/2));syncAmount();
    });
    $("journal-all").addEventListener("click",()=>{
        const p=selectedPosition();if(busy||!p||p.quantity>LIMIT_QTY)return;
        field("quantity").value=String(p.quantity);syncAmount();
    });
    field("trade_date").addEventListener("change",()=>{refreshContext();renderQuote();queuePreview();});

    function syncAmount() {
        const price=field("unit_price").value.trim();
        const quantity=field("quantity").value;
        const value=/^\d+$/.test(quantity)?micros(price,Number(quantity)):null;
        $("journal-trade-amount").textContent=money(value);
        if(drawer.open)queuePreview();
    }
    field("unit_price").addEventListener("input",syncAmount);
    field("quantity").addEventListener("input",syncAmount);
    function updatePressed(container, selected) {
        container.querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",String(selected.includes(b.dataset.value))));
    }
    function syncOptional() {
        const parts=[];
        if(field("strategy").value.trim()) parts.push("策略");
        if(field("reason").value.trim()) parts.push("理由");
        if(field("note").value.trim()) parts.push("反思");
        $("journal-optional-state").textContent=parts.length?parts.join("、")+"已填":"點選提示詞";
    }
    function strategyUI() {
        updatePressed($("journal-strategies"),[field("strategy").value]);syncOptional();
    }
    function reasonsUI() {
        updatePressed($("journal-reasons"),reasonParts(field("reason").value));syncOptional();
    }
    function buildStrategyChips() {
        $("journal-strategies").replaceChildren();
        for (const label of STRATEGIES) {
            const b=btn(label,"dj-chip",()=>{
                field("strategy").value=field("strategy").value===label?"":label;
                strategyUI();
            });
            b.dataset.value=label;
            $("journal-strategies").appendChild(b);
        }
        strategyUI();
    }
    function buildReasonChips() {
        $("journal-reasons").replaceChildren();
        for (const label of REASONS[field("side").value] || REASONS.BUY) {
            const b=btn(label,"dj-chip",()=>{
                if (label==="其他理由") {
                    field("reason").focus();
                    return;
                }
                const next=toggleReason(field("reason").value,label);
                if (next.length>1000) { message("交易理由最多 1000 字。","warning"); return; }
                field("reason").value=next;
                reasonsUI();
            });
            b.dataset.value=label;
            $("journal-reasons").appendChild(b);
        }
        reasonsUI();
    }
    form.querySelectorAll('input[name="side"]').forEach(el=>el.addEventListener("change",()=>{
        buildReasonChips();
        updateAssistance();
        if (field("reason").value.trim()) message("已切換交易類型，請確認原理由是否仍符合此次交易。","warning");
    }));
    field("strategy").addEventListener("input",strategyUI);
    field("reason").addEventListener("input",reasonsUI);
    field("note").addEventListener("input",syncOptional);

    function dirty() { return JSON.stringify(readValues())!==baseline || Boolean(search.value.trim() && !field("stock_code").value); }
    function discardOkay() { return !dirty() || window.confirm("目前有尚未儲存的輸入，確定要放棄嗎？"); }
    function resetForm() {
        clearSearch();
        editingId=null;pendingDraft=false;
        newButton.textContent="＋ 新增交易";
        form.reset();
        search.value="";
        field("trade_date").value=taipeiToday();
        field("trade_date").max=taipeiToday();
        selectedSource="";
        setManual(false);
        $("journal-reflection").open=false;
        $("journal-optional").open=false;
        formTitle.textContent="新增交易";
        save.textContent="儲存交易";
        cancel.textContent="取消";
        syncSelection();syncAmount();strategyUI();buildReasonChips();syncOptional();
        baseline=JSON.stringify(readValues());
        drawer.querySelector(".dj-form-body").scrollTop=0;
    }
    function openDrawer(trigger) {
        lastTrigger=trigger || document.activeElement;
        if (!drawer.open) drawer.showModal();
        refreshContext(true);updateAssistance();
        drawer.querySelector(".dj-form-body").scrollTop=0;
        search.focus({preventScroll:true});
    }
    function restoreFocus() {
        const target=lastTrigger?.isConnected&&!lastTrigger.disabled?lastTrigger:newButton;
        target.focus({preventScroll:true});
    }
    function closeDrawer() {
        stopAssistance();clearSearch();
        if(drawer.open)drawer.close();
        if(busy) focusAfterBusy=true; else restoreFocus();
    }
    function keepDraftAndClose() {
        pendingDraft=true;
        newButton.textContent="繼續未確認的交易";
        closeDrawer();
        message("請先核對交易清單。若上次沒有儲存成功，可按「繼續未確認的交易」保留原輸入再處理。","warning","journal-list-status");
    }
    function dismissDrawer() {
        if(busy)return;
        if(mustReload) { keepDraftAndClose(); return; }
        if(!discardOkay()) return;
        resetForm();message("");closeDrawer();
    }
    function newTrade() {
        if (busy) return;
        if (mustReload) { message("請先重新整理交易清單，核對上次操作是否成功。","warning","journal-list-status"); return; }
        if (pendingDraft) {
            openDrawer(newButton);
            message("請先確認清單中是否已有這筆交易，避免重複記錄。","warning");
            return;
        }
        if (!discardOkay()) return;
        resetForm();message("");openDrawer(newButton);
    }
    newButton.addEventListener("click",newTrade);
    cancel.addEventListener("click",dismissDrawer);
    closeButton.addEventListener("click",dismissDrawer);
    drawer.addEventListener("cancel",event=>{event.preventDefault();dismissDrawer();});
    function editTrade(trade) {
        if (busy || mustReload || !discardOkay()) return;
        resetForm();
        editingId=trade.id;
        for (const key of fields) field(key).value=trade[key] ?? "";
        selectedSource="既有交易";
        search.value=trade.stock_code+" "+trade.stock_name;
        setManual(false);
        syncSelection();syncAmount();strategyUI();buildReasonChips();
        $("journal-reflection").open=Boolean(trade.note);
        $("journal-optional").open=Boolean(trade.strategy||trade.reason||trade.note);
        syncOptional();
        baseline=JSON.stringify(readValues());
        formTitle.textContent="編輯交易";
        save.textContent="儲存修改";
        message("正在編輯原有交易；未儲存前不會變更紀錄。");
        openDrawer(document.activeElement);
    }

    function uncertain(message) {
        const error=new Error(message); error.uncertain=true; return error;
    }
    async function requestApi(url,method="GET",payload) {
        const controller=new AbortController();
        const timer=setTimeout(()=>controller.abort(),method==="GET"?12000:20000);
        const opts={method,cache:"no-store",credentials:"same-origin",signal:controller.signal,headers:{}};
        if (method!=="GET") opts.headers["X-CSRF-Token"]=form.dataset.csrfToken;
        if (payload!==undefined) {
            opts.headers["Content-Type"]="application/json";
            opts.body=JSON.stringify(payload);
        }
        let response;
        try {
            response=await fetch(url,opts);
            if (response.status===401) {
                window.location.assign(form.dataset.loginUrl);
                throw new Error("登入狀態已失效，請重新登入。");
            }
            const data=await response.json().catch(()=>null);
            if (!response.ok || data?.status!=="ok") {
                if (method!=="GET" && (response.status>=500 || !data)) throw uncertain("無法確認這次操作是否成功，請先重新整理交易清單核對，勿直接重複提交。");
                throw new Error(data?.message || "交易日誌操作失敗，請稍後再試。");
            }
            return data;
        } catch (error) {
            if (!response && method!=="GET") throw uncertain("連線中斷或逾時，無法確認是否已儲存。請先重新整理交易清單核對，勿直接重複提交。");
            if (!response) throw new Error("交易資料讀取失敗或逾時，請重新整理。");
            throw error;
        } finally {
            clearTimeout(timer);
        }
    }

    function filters() {
        return {query:$("journal-filter-query").value,side:$("journal-filter-side").value,period:$("journal-filter-period").value,strategy:$("journal-filter-strategy").value};
    }
    function clearFilters() {
        for (const id of ["query","side","period","strategy"]) $("journal-filter-"+id).value="";
        page=0;
    }
    function syncStrategyFilter() {
        const el=$("journal-filter-strategy"),prior=el.value;
        el.replaceChildren(new Option("全部策略",""),new Option("未填策略","missing"));
        const values=[...new Set(trades.map(t=>String(t.strategy||"")).filter(s=>s.trim()))].sort((a,b)=>a.localeCompare(b,"zh-Hant"));
        for (const v of values) el.add(new Option(v,"v:"+v));
        if ([...el.options].some(o=>o.value===prior)) el.value=prior;
    }
    function showStats() {
        const today=taipeiToday();
        const info=loaded?monthStats(trades,total,today):null;
        $("journal-month-count").textContent=info?info.count.toLocaleString("zh-TW")+" 筆":"—";
        $("journal-month-buy").textContent=info?money(info.buy):"—";
        $("journal-month-sell").textContent=info?money(info.sell):"—";
        $("journal-summary-note").textContent=!loaded?"尚未取得資料":info?today.slice(0,7).replace("-","/")+" · 未含費用":"月資料不完整，請查看學習報告";
    }
    function tradeCard(trade) {
        const card=node("article","dj-trade");
        const title=node("div","dj-trade-title");
        title.append(node("h3","",trade.stock_name),node("span","",trade.stock_code));
        const meta=node("div","dj-trade-meta");
        meta.append(node("span","",trade.trade_date),
            node("span","dj-badge"+(trade.side==="SELL"?" sell":""),trade.side==="SELL"?"賣出":"買進"));
        const amt=node("div","dj-trade-amount",money(micros(trade.unit_price,Number(trade.quantity))));
        amt.append(node("small","",trade.unit_price+" 元 × "+Number(trade.quantity).toLocaleString("zh-TW")+" 股"));
        const reasonCell=node("div","dj-trade-reason");
        reasonCell.append(node("strong","",trade.strategy || "未填策略"));
        if(trade.reason || trade.note) {
            const notes=node("details","dj-notes");
            notes.append(node("summary","","查看理由與反思"),
                node("p","","交易理由："+(trade.reason||"尚未填寫")),
                node("p","","投資反思："+(trade.note||"尚未填寫")));
            reasonCell.append(notes);
        } else reasonCell.append(node("span","dj-small","未填交易理由或反思"));
        const actions=node("div","dj-trade-actions");
        const edit=btn("編輯","dj-btn secondary",()=>editTrade(trade));
        const remove=btn("刪除","dj-btn danger",()=>deleteTrade(trade));
        edit.disabled=busy||mustReload;remove.disabled=busy||mustReload;
        actions.append(edit,remove);
        card.append(title,meta,amt,reasonCell,actions);
        return card;
    }
    function syncFilterUI() {
        const f=filters();
        const active=[f.side,f.period,f.strategy].filter(Boolean).length;
        filterToggle.textContent=active?"篩選（"+active+"）":"篩選";
        $("journal-clear-filters").hidden=!active&&!f.query.trim();
    }
    function render() {
        syncFilterUI();
        if (!loaded) return;
        const list=trades.filter(t=>matches(t,filters(),taipeiToday()));
        const pages=Math.max(1,Math.ceil(list.length/PAGE_SIZE));
        page=Math.max(0,Math.min(page,pages-1));
        const start=page*PAGE_SIZE;
        rows.replaceChildren(...list.slice(start,start+PAGE_SIZE).map(tradeCard));
        rows.hidden=list.length===0;empty.hidden=list.length>0;
        $("journal-list-columns").hidden=list.length===0;
        if (!list.length) empty.textContent=trades.length?"目前沒有符合篩選條件的紀錄。":"目前尚未建立交易紀錄，可以按「新增交易」開始。";
        const hasFilters=Object.values(filters()).some(v=>v.trim());
        count.textContent=total>trades.length?"符合 "+list.length+" 筆 · 已載入 "+trades.length+" / 共 "+total+" 筆":hasFilters?"符合 "+list.length+" 筆／共 "+total+" 筆":"共 "+total+" 筆交易紀錄";
        $("journal-list-note").hidden=total<=trades.length;
        $("journal-list-note").textContent="系統目前僅提供最近 200 筆明細，篩選只涵蓋這些紀錄。完整期間統計請前往學習報告。";
        $("journal-page-tools").hidden=pages<=1;
        $("journal-page-info").textContent="第 "+(page+1)+" / "+pages+" 頁";
        $("journal-prev").disabled=page===0;
        $("journal-next").disabled=page>=pages-1;
    }
    filterToggle.addEventListener("click",()=>{
        advancedFilters.hidden=!advancedFilters.hidden;
        filterToggle.setAttribute("aria-expanded",String(!advancedFilters.hidden));
        if(!advancedFilters.hidden)$("journal-filter-side").focus();
    });
    $("journal-filter-query").addEventListener("input",()=>{page=0;render();});
    for (const id of ["side","period","strategy"]) $("journal-filter-"+id).addEventListener("change",()=>{page=0;render();});
    $("journal-clear-filters").addEventListener("click",()=>{clearFilters();render();});
    $("journal-prev").addEventListener("click",()=>{page--;render();});
    $("journal-next").addEventListener("click",()=>{page++;render();});
    async function loadTrades() {
        const data=await requestApi(apiUrl);
        if (!Array.isArray(data.data) || !Number.isInteger(data.total) || data.total<data.data.length) throw new Error("交易資料格式不正確。");
        trades=data.data;
        total=data.total;
        loaded=true;
        mustReload=false;
        syncStrategyFilter();showStats();render();
    }
    async function run(task,statusId="journal-status") {
        if (busy) return;
        setBusy(true);
        try { await task(); }
        catch(error) { if(error.uncertain) mustReload=true; message(error.message,"error",statusId); }
        finally { setBusy(false); }
    }
    async function refreshAfterMutation(text,id,submitted=null,isNew=false) {
        try {
            if(isNew) page=0;
            await loadTrades();
            if(submitted && !matches(submitted,filters(),taipeiToday()))
                text+="；目前篩選可能未顯示該筆，可清除篩選查看。";
            message(text,"success",id);
        } catch(error) {
            message(text+"，但清單更新失敗。請按重新整理；不要重複送出。","warning",id);
            $("journal-summary-note").textContent="交易已儲存，但摘要尚未更新。";
        }
    }
    function deleteTrade(trade) {
        if (busy || mustReload || !window.confirm("確定刪除 "+trade.trade_date+" "+trade.stock_code+" "+trade.stock_name+" 的交易紀錄？")) return;
        run(async()=>{
            const result=await requestApi(apiUrl+"/"+encodeURIComponent(trade.id),"DELETE");
            if (editingId===trade.id) resetForm();
            await refreshAfterMutation(result.message,"journal-list-status");
        },"journal-list-status");
    }
    form.addEventListener("submit",event=>{
        event.preventDefault();
        if (busy || mustReload) { if(mustReload) message("請先重新整理交易清單確認上次操作結果。","warning"); return; }
        field("trade_date").max=taipeiToday();
        let payload;
        try {
            payload=payloadFrom(readValues(),taipeiToday());
        } catch(error) {
            message(error.message,"error");
            return;
        }
        clearSearch();
        const id=editingId;
        run(async()=>{
            message("正在儲存…");
            const result=await requestApi(id===null?apiUrl:apiUrl+"/"+encodeURIComponent(id),id===null?"POST":"PUT",payload);
            resetForm();closeDrawer();
            await refreshAfterMutation(result.message,"journal-list-status",payload,id===null);
        });
    });
    reconcile.addEventListener("click",()=>{
        run(async()=>{
            message("正在重新整理紀錄…");
            await loadTrades();
            keepDraftAndClose();
        });
    });
    reload.addEventListener("click",()=>{
        run(async()=>{
            message("正在更新交易清單…","info","journal-list-status");
            await loadTrades();
            message(pendingDraft?"交易紀錄已更新。請確認上次是否成功，再決定是否繼續未確認的交易。":"交易紀錄已更新。",pendingDraft?"warning":"success","journal-list-status");
        },"journal-list-status");
    });

    buildStrategyChips();resetForm();showStats();
    run(async()=>{
        try { await loadTrades(); }
        catch(error) {
            empty.textContent="交易紀錄讀取失敗，請按重新整理。";
            count.textContent="讀取失敗";
            throw error;
        }
    },"journal-list-status");
})();
