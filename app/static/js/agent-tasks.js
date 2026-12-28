(() => {
    "use strict";
    const $ = id => document.getElementById(id);
    const buttons = [...document.querySelectorAll(".research-task[data-task]")];
    const form = $("researchTaskForm");
    if (!form || !$("researchTaskHelp")) return;
    const start = form.querySelector(".research-start-button");
    const status = $("researchTaskStatus"), workbench = $("researchWorkbench");
    const result = $("comparisonResult"), content = $("comparisonContent");
    const chartElement = $("comparisonChart"), chartNotice = $("comparisonChartNotice");
    const codeA = $("researchCodeA"), codeB = $("researchCodeB");
    const value = id => $(id).value.trim();
    const isFiniteNumber = n => typeof n === "number" && Number.isFinite(n);
    const validCode = code => typeof code === "string" && /^[0-9]{4,6}[A-Z]?$/.test(code);
    const periods = {"1 個月":"1mo","3 個月":"3mo","6 個月":"6mo","1 年":"1y"};
    const labels = {
        quote:["最近收盤價","查詢最近公布的每日行情，不是盤中即時報價。"],
        stock:["個股研究","選擇研究內容；只查一項時，不必執行完整分析。"],
        compare:["股票與 ETF 比較","選兩個不同標的，依共同期間取得價格和風險指標。"],
        portfolio:["持股健檢","讀取目前帳號的投資組合，不會新增或修改交易。"],
        learning:["投資學習報告","依你選擇的期間回顧目前帳號的交易紀錄。"],
        calc:["持股損益計算","填入股數、每股成本及價格，交由專用金融計算工具處理。"],
        condition:["投資條件驗證","查驗一次指定條件，不會新增雷達規則或進行交易。"]
    };
    let currentTask = null, lastSession = null, revision = 0, active = null, chart = null;

    function invalidate() {
        revision++;
        if (active) active.abort();
        active = null;
        start.disabled = false;
    }
    function current(r, s) {
        return r === revision && s === sessionId && !workbench.hidden && !form.hidden && !isLoading && !chatInput.disabled;
    }
    function field(id, control, show) {
        $(id).hidden = !show;
        $(control).disabled = !show;
    }
    function configureFields() {
        const task = currentTask, stock = task === "stock", calc = task === "calc", cond = task === "condition";
        const latest = calc && value("researchPriceMode") === "latest";
        field("researchScopeField","researchScope",stock);
        field("researchPriceModeField","researchPriceMode",calc);
        field("researchStockA","researchCodeA",["quote","stock","compare","condition"].includes(task) || latest);
        field("researchStockB","researchCodeB",task==="compare");
        field("researchPeriodField","researchPeriod",task==="compare" || (stock && value("researchScope")!=="fundamentals") || (cond && value("researchMetric")!=="close_price"));
        field("researchQuantityField","researchQuantity",calc);
        field("researchCostField","researchCost",calc);
        field("researchCurrentPriceField","researchCurrentPrice",calc && !latest);
        field("researchMetricField","researchMetric",cond);
        field("researchOperatorField","researchOperator",cond);
        field("researchThresholdField","researchThreshold",cond);
        field("researchLearningPeriodField","researchLearningPeriod",task==="learning");
    }

    for (const button of buttons) {
        button.addEventListener("click",()=>{
            if (isLoading || chatInput.disabled) return;
            invalidate();
            currentTask=button.dataset.task;
            if (!labels[currentTask]) return;
            if (lastSession!==sessionId) {
                for (const id of ["researchCodeA","researchCodeB","researchQuantity","researchCost","researchCurrentPrice","researchThreshold"]) $(id).value="";
                for (const id of ["researchSelectedA","researchSelectedB","researchResultsA","researchResultsB"]) {$(id).hidden=true;$(id).textContent="";}
                lastSession=sessionId;
            }
            for (const item of buttons) {
                const selected=item===button;
                item.classList.toggle("is-active",selected);
                item.setAttribute("aria-pressed",String(selected));
            }
            $("researchTaskTitle").textContent=labels[currentTask][0];
            $("researchTaskHelp").textContent=labels[currentTask][1];
            start.textContent=currentTask==="compare"?"開始量化比較":"帶入 AI 研究問題";
            form.hidden=false;
            status.textContent="";
            configureFields();
            if(!codeA.disabled)codeA.focus({preventScroll:true});
        });
    }
    document.addEventListener("stocklens:research-reset",invalidate);
    document.addEventListener("stocklens:stock-selected",invalidate);
    // Cancel pending work for edited inputs and changes of task. A late result
    // must not populate another conversation or another version of the form.
    for(const id of ["researchScope","researchPriceMode","researchMetric","researchOperator","researchPeriod","researchLearningPeriod","researchCodeA","researchCodeB","researchQuantity","researchCost","researchCurrentPrice","researchThreshold"]) {
        $(id).addEventListener("input",()=>{invalidate();result.hidden=true;status.textContent="";configureFields();});
        $(id).addEventListener("change",()=>{invalidate();result.hidden=true;status.textContent="";configureFields();});
    }
    $("closeComparison").addEventListener("click",invalidate);

    async function fetchJson(path, controller, timeoutMs) {
        const timer=setTimeout(()=>controller.abort(),timeoutMs);
        try {
            const response=await fetch(path,{cache:"no-store",credentials:"same-origin",signal:controller.signal});
            if(response.status===401) throw new Error("登入狀態已失效，請重新登入。");
            if(response.status===403) throw new Error("無法存取此資料，請重新整理。");
            let json;
            try {json=await response.json();}catch{throw new Error("資料服務未回傳有效資料。");}
            if(!response.ok||json?.status!=="ok")throw new Error("資料服務無法完成查詢，請稍後再試。");
            return json.data;
        } catch(error) {
            if(error.name==="AbortError")throw new Error("本次查詢已取消或逾時，請重新操作。");
            throw error;
        } finally {clearTimeout(timer);}
    }

    async function resolveStock(input, selectedId, controller, r, s) {
        const original=input.value;
        const keyword=original.trim().normalize("NFKC");
        if(!keyword) throw new Error("請輸入股票名稱或代號。");
        if(validCode(keyword.toUpperCase()))return keyword.toUpperCase();
        const data=await fetchJson("/api/market/search?q="+encodeURIComponent(keyword),controller,15000);
        if(!current(r,s)||input.value!==original)throw new Error("研究標的已變更。");
        if(!Array.isArray(data))throw new Error("股票搜尋結果格式異常。");
        const matches=data.filter(x=>x && validCode(x.stock_code) && typeof x.stock_name==="string" && x.stock_name.trim());
        const exact=matches.filter(x=>x.stock_name.trim().normalize("NFKC").toLowerCase()===keyword.toLowerCase());
        const unique=new Map(exact.map(x=>[x.stock_code,x]));
        if(unique.size!==1) {
            if(!matches.length)throw new Error("查無符合的股票或 ETF，請確認名稱。");
            throw new Error("請從搜尋候選選擇正確的股票或 ETF，或直接輸入代號。");
        }
        const stock=unique.values().next().value;
        input.value=stock.stock_code;
        $(selectedId).textContent=stock.stock_name+"（"+stock.stock_code+"）";
        $(selectedId).hidden=false;
        return stock.stock_code;
    }

    const format=(v,suffix)=>isFiniteNumber(v)?v.toLocaleString("zh-TW",{minimumFractionDigits:2,maximumFractionDigits:2})+suffix:"無資料";
    const change=v=>isFiniteNumber(v)&&v>=0?Number((v-100).toFixed(2)):null;
    function dateValid(v) {
        if(typeof v!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(v))return false;
        const d=new Date(v+"T00:00:00Z");
        return Number.isFinite(d.getTime())&&d.toISOString().slice(0,10)===v;
    }

    function showComparison(data,a,b) {
        if(!data||!Array.isArray(data.stocks)||data.stocks.length!==2)throw new Error("比較資料格式異常，未顯示結果。");
        const [first,second]=data.stocks;
        if(!first||!second||first.stock_code!==a||second.stock_code!==b||
            typeof first.stock_name!=="string"||!first.stock_name.trim()||typeof second.stock_name!=="string"||!second.stock_name.trim())
            throw new Error("比較回傳標的與輸入不符，已停止呈現數據。");
        if(!dateValid(data.start_date)||!dateValid(data.end_date)||data.start_date>data.end_date||
            !Number.isSafeInteger(data.trading_days)||data.trading_days<=0)
            throw new Error("比較期間或共同交易日資料不足，無法呈現可信的比較。");

        $("comparisonStatus").textContent=data.start_date+" ～ "+data.end_date+" ｜ 共同交易日 "+data.trading_days+" 天 ｜ 日期重疊率 "+
            (isFiniteNumber(data.overlap_pct)&&data.overlap_pct>=0&&data.overlap_pct<=100?format(data.overlap_pct,"%"):"暫無資料");
        $("comparisonNameA").textContent=a+" "+first.stock_name;
        $("comparisonNameB").textContent=b+" "+second.stock_name;
        const alignment = data.date_alignment;
        const validAlignment = alignment && Number.isSafeInteger(alignment.union_days) &&
            alignment.union_days >= data.trading_days &&
            Array.isArray(alignment.only_a) && Array.isArray(alignment.only_b) &&
            alignment.only_a.every(dateValid) && alignment.only_b.every(dateValid) &&
            alignment.only_a.length + alignment.only_b.length + data.trading_days === alignment.union_days;
        if(validAlignment) {
            $("comparisonStatus").textContent += "（" + data.trading_days + "/" + alignment.union_days + " 來源日期）";
        }
        const metrics = [
            ["價格報酬率","price_return_pct","%"],["還原報酬率","adjusted_return_pct","%"],
            ["年化波動率","annualized_volatility_pct","%"],["最大回撤","max_drawdown_pct","%"],
            ["期間每股股息（除息日）","dividend_per_share"," 元"],["期間股息率","period_dividend_yield_pct","%"],
            ["最高收盤價","highest_close"," 元"],["最低收盤價","lowest_close"," 元"]
        ];
        const rows=$("comparisonRows"); rows.replaceChildren();
        for(const [label,key,unit] of metrics) {
            const tr=document.createElement("tr");
            for(const text of [label,format(first[key],unit),format(second[key],unit)]) {
                const td=document.createElement("td");td.textContent=text;tr.append(td);
            }
            rows.append(tr);
        }
        const missing=metrics.some(([,k])=>!isFiniteNumber(first[k])||!isFiniteNumber(second[k]));
        $("comparisonNote").textContent=[
            "資料來源："+(typeof data.source==="string"&&data.source.trim()?data.source:"未提供；請勿將結果視為已驗證") +"。",
            typeof data.note==="string"?data.note:"",
            validAlignment && alignment.only_a.length ? "僅 " + a + " 有資料的日期：" + alignment.only_a.join("、") + "。" : "",
            validAlignment && alignment.only_b.length ? "僅 " + b + " 有資料的日期：" + alignment.only_b.join("、") + "。" : "",
            missing?"部分指標無資料，不代表數值為零。":""
        ].filter(Boolean).join(" ");
        content.hidden=false;

        // The API's chart a/b values are indices normalised to 100.
        // Null or malformed values remain gaps, never null - 100 => -100%.
        let points=Array.isArray(data.chart)?data.chart:[];
        const dateSeriesValid=points.length>0&&points.every((p,i)=>p&&dateValid(p.date)&&p.date>=data.start_date&&p.date<=data.end_date&&(!i||p.date>points[i-1].date));
        const pairs=dateSeriesValid?points.map(p=>[change(p.a),change(p.b)]):[];
        const completeEndpoints=dateSeriesValid&&points[0].date===data.start_date&&points[points.length-1].date===data.end_date;
        const last=pairs[pairs.length-1];
        const inconsistent=completeEndpoints&&last&&[first,second].some((stock,i)=>
            pairs[0][i]!==null&&Math.abs(pairs[0][i])<0.01&&last[i]!==null&&
            isFiniteNumber(stock.price_return_pct)&&Math.abs(last[i]-stock.price_return_pct)>0.15);
        const hasChart=!inconsistent&&pairs.some(pair=>pair.some(v=>v!==null));
        const anyGap=pairs.some(pair=>pair.includes(null));
        chartNotice.textContent=inconsistent?"圖表期末漲跌幅與表格價格報酬率不一致，暫不繪圖，請核對資料口徑。":!hasChart?"圖表資料不足或日期格式異常，僅顯示表格。":anyGap?"部分交易日缺少圖表數值，以斷線標示；不補成零。":"";
        chartNotice.hidden=!(chartNotice.textContent);
        chartElement.hidden=!hasChart;
        if(!hasChart)return;
        if(typeof echarts==="undefined") {
            chartElement.hidden=true;
            chartNotice.hidden=false;
            chartNotice.textContent="圖表元件未載入，表格仍可使用。";
            return;
        }
        try {
            if(!chart)chart=echarts.init(chartElement);
            chart.setOption({
                color:["#095b64","#809cbb"],
                tooltip:{trigger:"axis",renderMode:"richText",formatter(items){
                    const i=items[0]?.dataIndex,p=points[i];
                    if(!p)return "";
                    return [p.date,a+" 收盤價："+format(p.close_a," 元"),"累計漲跌幅："+format(pairs[i][0],"%"),b+" 收盤價："+format(p.close_b," 元"),"累計漲跌幅："+format(pairs[i][1],"%")].join("\n");
                }},
                legend:{top:8,data:[a,b]},
                grid:{top:50,left:20,right:20,bottom:35,containLabel:true},
                xAxis:{type:"category",data:points.map(p=>p.date)},
                yAxis:{type:"value",scale:true,axisLabel:{formatter:"{value}%"}},
                series:[{name:a,type:"line",showSymbol:false,connectNulls:false,data:pairs.map(p=>p[0])},{name:b,type:"line",showSymbol:false,connectNulls:false,data:pairs.map(p=>p[1])}]
            },true);
            chart.resize();
        } catch {
            chartElement.hidden=true;
            chartNotice.hidden=false;
            chartNotice.textContent="圖表暫時無法顯示，表格及資料來源仍可查看。";
        }
    }
    window.addEventListener("resize",()=>{if(chart&&!chartElement.hidden&&!workbench.hidden)chart.resize();});

    function validateCalc() {
        const q=value("researchQuantity"), cost=value("researchCost"), price=value("researchCurrentPrice");
        const decimal=/^[0-9]{1,9}(?:\.\d{1,6})?$/;
        if(!/^[0-9]{1,10}$/.test(q)||Number(q)<1||Number(q)>1000000000)throw new Error("股數必須是 1 至 1,000,000,000 的整數。");
        if(!decimal.test(cost)||Number(cost)<=0)throw new Error("平均每股成本必須大於 0，最多 9 位整數、6 位小數。");
        if(value("researchPriceMode")==="manual"&&!decimal.test(price))throw new Error("請輸入合法的每股價格，最多 9 位整數、6 位小數。");
        return {q:String(Number(q)),cost,price};
    }
    function conditionPrompt(a,range) {
        const metric=value("researchMetric"), op=value("researchOperator"), threshold=value("researchThreshold");
        const names={close_price:"最近收盤價（元）",period_return_pct:"區間價格報酬率（%）",ma20_gap_pct:"相對 MA20 乖離率（%）"};
        const ops={lt:"低於",lte:"小於或等於",gt:"高於",gte:"大於或等於"};
        if(!names[metric]||!ops[op]||!/^[-+]?\d+(?:\.\d+)?$/.test(threshold)||!Number.isFinite(Number(threshold))||Math.abs(Number(threshold))>1e12)throw new Error("請輸入合法的條件門檻數值。");
        const period=metric==="close_price"?"3mo":periods[range];
        return "請使用投資條件驗證工具，檢查 "+a+" 的"+names[metric]+ops[op]+threshold+"（metric="+metric+"，operator="+op+"，period="+period+"）。回傳實際數值、結果、交易日期、來源，僅單次查驗，不建立規則或提供買賣指示。";
    }
    form.addEventListener("submit",async event=>{
        event.preventDefault();
        if(!currentTask||form.hidden||isLoading||chatInput.disabled||active)return;
        const s=sessionId,r=++revision,controller=new AbortController();
        active=controller;start.disabled=true;status.textContent="";
        const task=currentTask,range=value("researchPeriod");
        try {
            if(!periods[range])throw new Error("請選擇有效分析期間。");
            const calc=task==="calc"?validateCalc():null;
            let a="",b="";
            if(!codeA.disabled) {status.textContent="正在確認研究標的…";a=await resolveStock(codeA,"researchSelectedA",controller,r,s);}
            if(!current(r,s))return;
            if(task==="compare") {
                b=await resolveStock(codeB,"researchSelectedB",controller,r,s);
                if(!current(r,s))return;
                if(a===b)throw new Error("請選擇兩個不同的研究標的。");
                result.hidden=false;content.hidden=true;
                $("comparisonStatus").textContent="正在取得歷史資料並計算指標…";
                status.textContent="";
                const params=new URLSearchParams({stock_a:a,stock_b:b,period:periods[range]});
                try {
                    const data=await fetchJson("/api/market/comparison?"+params,controller,65000);
                    if(!current(r,s))return;
                    showComparison(data,a,b);
                    workbench.scrollTop+=result.getBoundingClientRect().top-workbench.getBoundingClientRect().top-10;
                } catch(error) {
                    if(current(r,s)){content.hidden=true;$("comparisonStatus").textContent=error.message||"比較分析失敗。";}
                }
                return;
            }
            let prompt="";
            if(task==="quote")prompt="請使用股票報價查詢工具查詢 "+a+" 最近公布的每日成交資訊，標示收盤價、交易日期及資料來源，不稱盤中即時行情。";
            else if(task==="stock") {
                const scope=value("researchScope");
                if(scope==="fundamentals")prompt="請查詢 "+a+" 基本面指標，標示適用性、財報期間、取得時間及來源。";
                else if(scope==="technical")prompt="請查詢 "+a+" 近 "+range+" 技術面資料，標示價格報酬率、均線、成交量、資料日期及來源。";
                else prompt="請整合 "+a+" 最近收盤價、基本面及近 "+range+" 技術面資料，提供結構化研究報告、風險摘要及資料來源。";
            } else if(task==="portfolio")prompt="請使用個人投資組合查詢工具，整理我目前的持股明細、投資績效、資產配置、集中風險及資料日期。若資料不足，請明確說明。";
            else if(task==="learning") {
                const p=value("researchLearningPeriod"), title={month:"本月",previous:"上月",quarter:"近三個月"}[p];
                if(!title)throw new Error("請選擇報告期間。");
                prompt="請使用投資學習報告工具整理"+title+"（period="+p+"）的交易、已實現損益、期末持有成本及一項回顧重點，標示報告期間與資料來源。";
            } else if(task==="calc") {
                prompt="我持有 "+calc.q+" 股，平均每股成本 "+calc.cost+" 元。"+(a?"請查詢 "+a+" 最近公布收盤價後，":"使用我指定的每股價格 "+calc.price+" 元，")+"使用專用持股損益工具計算成本、市值、未實現損益與報酬率；不含手續費、交易稅及股利。";
            } else if(task==="condition")prompt=conditionPrompt(a,range);
            if(!prompt||!current(r,s))return;
            if(chatInput.value.trim()&&!window.confirm("取代尚未送出的草稿？"))return;
            chatInput.value=prompt;
            chatInput.dispatchEvent(new Event("input",{bubbles:true}));
            document.dispatchEvent(new Event("stocklens:research-prompt"));
            chatInput.focus({preventScroll:true});
        } catch(error) {
            if(current(r,s))status.textContent=error.message||"無法完成研究設定。";
        } finally {
            if(revision===r){active=null;start.disabled=false;}
        }
    });
})();
