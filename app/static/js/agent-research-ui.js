/* StockLens AI: page-local UI over the existing authenticated chat contract.
 * No model-generated HTML is inserted; all user/model text uses DOM text nodes.
 */
// The prior script exposed these DOM bindings globally. Keep compatibility
// with the separately installed research-task script.
const chatForm = document.getElementById("chatForm");
const chatInput = document.getElementById("chatInput");
const chatMessages = document.getElementById("chatMessages");
const sendButton = document.getElementById("sendButton");
const promptButtons = document.querySelectorAll(".prompt-btn");
const newChatButton = document.getElementById("newChatButton");
let isLoading = false;
let sessionId;

(() => {
    "use strict";
    const $ = id => document.getElementById(id);
    const form = $("chatForm");
    const input = $("chatInput");
    const messages = $("chatMessages");
    const send = $("sendButton");
    const newChat = $("newChatButton");
    const conversationStatus = $("agentConversationStatus");
    const count = $("agentInputCount");
    if (!form || !input || !messages || !send || !newChat || !conversationStatus || !count) return;
    const prompts = [...document.querySelectorAll(".prompt-btn[data-prompt]")];
    const taskButtons = [...document.querySelectorAll(".research-task[data-task]")];
    const reportUrl = document.querySelector('.sidebar a[data-agent-report-link]')?.href;
    const initialMessage = messages.firstElementChild?.cloneNode(true);
    sessionId = newSession();
    let composing = false;
    let isOpening = false;
    let isMutating = false;
    let conversationPersisted = false;
    let currentTitle = "新研究對話";
    let conversations = [];
    let listRevision = 0;
    let listController;
    let searchTimer;
    const historySearch = $("historySearch");
    const historyStatus = $("historyStatus");
    const historyRefresh = $("historyRefresh");
    const historyList = $("conversationList");
    const renameButton = $("renameConversation");
    const deleteButton = $("deleteConversation");
    const closeWorkbenchButton = $("closeResearchWorkbench");
    const workbench = $("researchWorkbench");
    const workspace = document.querySelector(".research-workspace");
    const historyToggle = $("historyToggle");
    const latestBar = $("latestMessageBar");
    const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
    const busy = () => isLoading || isOpening || isMutating;
    const historyApi = "/api/agent/conversations";
    if (!historyList || !historySearch || !historyStatus || !renameButton || !deleteButton || !closeWorkbenchButton || !workbench || !workspace || !historyToggle || !latestBar) return;

    function newSession() {
        if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
        const bytes = new Uint8Array(16);
        crypto.getRandomValues(bytes);
        bytes[6] = (bytes[6] & 15) | 64;
        bytes[8] = (bytes[8] & 63) | 128;
        const hex = [...bytes].map(b => b.toString(16).padStart(2, "0")).join("");
        return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join("-");
    }

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    // Deliberately limited Markdown: headings, lists, bold, inline code,
    // horizontal rules and tables. Unknown markup remains plain text.
    function inline(parent, value) {
        const tokens = String(value).split(/(\*\*[^*\n]+\*\*|\*[^*\n]+\*|`[^`\n]+`)/g);
        for (const token of tokens) {
            if (token.startsWith("**") && token.endsWith("**") && token.length > 4) {
                parent.append(el("strong", "", token.slice(2,-2)));
            } else if (token.startsWith("*") && token.endsWith("*") && token.length > 2) {
                parent.append(el("em", "", token.slice(1,-1)));
            } else if (token.startsWith("`") && token.endsWith("`") && token.length > 2) {
                parent.append(el("code", "", token.slice(1,-1)));
            } else {
                parent.append(document.createTextNode(token));
            }
        }
    }
    function tableCells(line) {
        return line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(v => v.trim());
    }
    function isTableDivider(line) {
        return line?.includes("|") && tableCells(line).length >= 2 && tableCells(line).every(v => /^:?-{3,}:?$/.test(v));
    }
    function renderMarkdown(value) {
        const root = el("div", "ai-markdown");
        const lines = String(value).replace(/\r\n?/g,"\n").split("\n");
        for (let i = 0; i < lines.length; ) {
            const line = lines[i].trim();
            if (!line) { i++; continue; }
            if (/^```/.test(line)) {
                const code = [];
                for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) code.push(lines[i]);
                if (i < lines.length) i++;
                const pre = el("pre","");
                pre.append(el("code","",code.join("\n")));
                root.append(pre);
                continue;
            }
            if (line.includes("|") && i+1 < lines.length && isTableDivider(lines[i+1])) {
                const headers = tableCells(line);
                const table = el("table","");
                const head = el("thead","");
                const headerRow = el("tr","");
                for (const title of headers) { const th=el("th",""); th.scope="col"; inline(th,title); headerRow.append(th); }
                head.append(headerRow);
                table.append(head);
                const body = el("tbody","");
                i += 2;
                while (i < lines.length && lines[i].trim().includes("|")) {
                    const row = el("tr","");
                    const cells = tableCells(lines[i]);
                    if (cells.length !== headers.length) break;
                    i++;
                    headers.forEach((_,n) => { const td = el("td",""); inline(td,cells[n]??""); row.append(td); });
                    body.append(row);
                }
                table.append(body);
                const wrap=el("div","ai-table-wrapper");wrap.append(table);root.append(wrap);
                continue;
            }
            if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(line)) {
                root.append(el("hr","")); i++; continue;
            }
            const h = line.match(/^(#{1,6})\s+(.+)/);
            if (h) {
                const heading=el(h[1].length<=3?"h3":"h4","");
                inline(heading,h[2]);root.append(heading);i++;continue;
            }
            if (/^【[^】]+】$/.test(line)) {
                const heading=el("h3","");inline(heading,line.slice(1,-1));root.append(heading);i++;continue;
            }
            const listPattern = /^(?:[-*+]\s+|\d+[.)]\s+)/;
            if (listPattern.test(line)) {
                const ordered=/^\d+[.)]\s+/.test(line);
                const pattern=ordered?/^\d+[.)]\s+/:/^[-*+]\s+/;
                const list=el(ordered?"ol":"ul","");
                if (ordered) list.start=parseInt(line,10);
                while (i<lines.length && pattern.test(lines[i].trim())) {
                    const item=el("li","");inline(item,lines[i++].trim().replace(pattern,""));list.append(item);
                }
                root.append(list);
                continue;
            }
            const p=el("p","");
            inline(p,line);
            root.append(p);
            i++;
        }
        return root;
    }

    function message(kind, text) {
        const node=el("div","message "+kind+"-message");
        node.append(el("div","message-label",kind==="user"?"您":kind==="error"?"無法完成研究":"StockLens AI"));
        const content=el("div","message-content",text);
        node.append(content);messages.append(node);
        return {node,content};
    }

    function visibleAtBottom() {
        return messages.scrollHeight - messages.clientHeight - messages.scrollTop < 100;
    }
    function updateLatestButton() {
        latestBar.hidden = visibleAtBottom();
    }
    function scrollLatest() {
        messages.scrollTop = messages.scrollHeight;
        updateLatestButton();
    }
    function reveal(node) {
        // Scroll only the reading pane. Keep the outer page and composer still.
        messages.scrollTop += node.getBoundingClientRect().top - messages.getBoundingClientRect().top - 12;
        updateLatestButton();
    }
    function setTitle(title) {
        currentTitle = typeof title === "string" && title.trim() ? title : "新研究對話";
        $("conversationTitle").textContent = currentTitle;
        $("conversationTitle").title = currentTitle;
    }
    function updateUrl() {
        const url = new URL(location.href);
        if (conversationPersisted) url.searchParams.set("conversation", sessionId);
        else url.searchParams.delete("conversation");
        window.history.replaceState(null, "", url.pathname + url.search + url.hash);
    }
    function updateControls() {
        // While an answer is pending users may type the next draft, but no second
        // send, research-task submission, rename, deletion or switch is allowed.
        input.disabled = isOpening || isMutating;
        send.disabled = busy() || !input.value.trim() || input.value.length>2000;
        newChat.disabled = busy();
        prompts.forEach(button=>button.disabled=busy());
        taskButtons.forEach(button=>button.disabled=busy());
        historyList.querySelectorAll("button").forEach(button=>button.disabled=busy());
        messages.querySelectorAll(".retry-question").forEach(button=>button.disabled=busy());
        renameButton.disabled = busy() || !conversationPersisted;
        deleteButton.disabled = busy() || !conversationPersisted;
        count.textContent=input.value.length+" / 2000";
        send.textContent=isLoading?"處理中…":isOpening?"載入中…":"送出";
    }
    function setHistoryOpen(open) {
        workspace.classList.toggle("history-open", open);
        historyToggle.setAttribute("aria-expanded", String(open));
    }
    let toolsScrollPosition = 0;
    function setToolsOpen(open) {
        const wasOpen = !workbench.hidden;
        if (open && !wasOpen) toolsScrollPosition=messages.scrollTop;
        workbench.hidden=!open;
        if(!open && wasOpen)messages.scrollTop=toolsScrollPosition;
        requestAnimationFrame(()=>{
            updateLatestButton();
            if(open)window.dispatchEvent(new Event("resize"));
        });
    }
    function statusError(response, data, fallback) {
        if (response.status===401) return "登入狀態已失效，請重新登入。";
        if (response.status===403) return "安全驗證失敗，請重新整理頁面。";
        return typeof data?.message==="string" ? data.message : fallback;
    }
    async function api(path, options={}) {
        const headers = {...options.headers};
        if (options.method && options.method!=="GET") {
            headers["Content-Type"]="application/json";
            headers["X-CSRF-Token"]=form.dataset.csrfToken||"";
        }
        const controller=new AbortController();
        const cancel=()=>controller.abort();
        let timedOut=false;
        if(options.signal?.aborted)cancel();
        else options.signal?.addEventListener("abort",cancel,{once:true});
        const deadline=setTimeout(()=>{timedOut=true;cancel();},15000);
        try {
            const response = await fetch(path, {...options, credentials:"same-origin",cache:"no-store",headers,signal:controller.signal});
            let data;
            try { data=await response.json(); }
            catch { throw new Error("對話服務未回傳有效資料。"); }
            if (!response.ok || data?.status!=="ok") {
                const error = new Error(statusError(response,data,"無法完成對話操作，請稍後再試。"));
                error.status=response.status;
                throw error;
            }
            return data;
        } catch(error) {
            if(timedOut)throw new Error("對話服務等待逾時，請重新讀取確認操作狀態。");
            throw error;
        } finally {
            clearTimeout(deadline);
            options.signal?.removeEventListener("abort",cancel);
        }
    }
    function historyDate(value) {
        const date=new Date(value);
        if(!value || !Number.isFinite(date.getTime())) return "";
        return new Intl.DateTimeFormat("zh-TW",{dateStyle:"short",timeStyle:"short",timeZone:"Asia/Taipei"}).format(date);
    }
    function renderHistory() {
        historyList.replaceChildren();
        const fragment=document.createDocumentFragment();
        for(const item of conversations) {
            if(!item || !uuidPattern.test(item.id) || typeof item.title!=="string")continue;
            const button=el("button","history-item");
            button.type="button";
            button.dataset.id=item.id;
            button.title=item.title;
            button.setAttribute("aria-current",String(conversationPersisted&&sessionId===item.id));
            button.append(el("span","history-item-title",item.title),el("span","history-item-date",historyDate(item.updated_at||item.created_at)));
            button.addEventListener("click",()=>openConversation(item.id,historySearch.value.trim()));
            fragment.append(button);
        }
        historyList.append(fragment);
        updateControls();
    }
    async function refreshHistory() {
        const revision=++listRevision;
        listController?.abort();
        listController=new AbortController();
        const q=historySearch.value.trim();
        historyStatus.textContent="正在讀取…";
        historyRefresh.hidden=true;
        try {
            const data=await api(historyApi+"?"+new URLSearchParams({q}),{signal:listController.signal});
            if(revision!==listRevision)return null;
            if(!Array.isArray(data.conversations))throw new Error("對話清單格式異常。");
            conversations=data.conversations.filter(c=>c && typeof c.id==="string" && uuidPattern.test(c.id) && typeof c.title==="string");
            const active=conversations.find(c=>conversationPersisted&&c.id===sessionId);
            if(active)setTitle(active.title);
            renderHistory();
            historyStatus.textContent=conversations.length ? (q?"搜尋結果 ":"最近 ")+conversations.length+" 筆"+(conversations.length===100?"（最多顯示 100 筆）":"") : q?"找不到符合的研究紀錄。":"尚無研究紀錄，送出問題後自動保存。";
            return conversations;
        } catch(error) {
            if(error.name==="AbortError"||revision!==listRevision)return null;
            historyStatus.textContent=error.message||"無法讀取研究紀錄。";
            historyRefresh.hidden=false;
            return null;
        }
    }
    function timeLabel(ms) {
        if (typeof ms!=="number" || !Number.isFinite(ms) || ms<0) return "";
        return (ms/1000).toFixed(1)+" 秒";
    }

    function trace(data, elapsed) {
        const calls=Array.isArray(data.tool_calls)?data.tool_calls.filter(c=>c && typeof c.label==="string"):[];
        const details=el("details","tool-trace");
        const successful=calls.filter(c=>c.status==="success").length;
        const failures=calls.filter(c=>c.status==="error").length;
        const unknown=calls.length-successful-failures;
        const timing=timeLabel(data.elapsed_ms);
        const endToEnd=timeLabel(elapsed);
        let headline;
        if(calls.length) {
            headline="工具紀錄 · "+calls.length+" 次";
            if(successful) headline+=" · "+successful+" 成功";
            if(failures) headline+=" · "+failures+" 失敗";
            if(unknown) headline+=" · "+unknown+" 未確認";
        } else if(data.tool_trace_available===true) {
            headline="未回傳可辨識的工具呼叫";
        } else {
            headline="此回覆未提供工具紀錄";
        }
        if(timing) headline+=" · "+timing;
        else if(endToEnd) headline+=" · "+endToEnd;
        details.append(el("summary","",headline));
        const body=el("div","tool-trace-body");
        if(calls.length)body.append(el("p","research-task-help","工具執行狀態僅表示呼叫結果；不代表金融數值已獨立驗證。"));
        for(const call of calls) {
            const row=el("div","tool-trace-row");
            const info=el("div","tool-trace-info");
            info.append(el("div","tool-trace-name",call.label));
            if(typeof call.tool==="string") info.append(el("small","",call.tool));
            const status=call.status==="success"?"success":call.status==="error"?"error":"called";
            row.append(info,el("span","tool-status "+status,{success:"執行成功",error:"執行失敗",called:"已呼叫・結果未確認"}[status]));
            body.append(row);
        }
        if(timing || endToEnd) {
            body.append(el("div","tool-trace-row",[
                timing?"伺服器處理時間 "+timing:"",
                endToEnd?"瀏覽器等待 "+endToEnd:""
            ].filter(Boolean).join(" · ")));
        }
        details.append(body);
        return details;
    }

    function formatMoney(value) {
        if (value===null) return "無法確認";
        if (typeof value!=="string" || !/^-?\d{1,30}(?:\.\d{1,6})?$/.test(value)) return null;
        const [int,dec]=value.split(".");
        return int.replace(/\B(?=(\d{3})+(?!\d))/g,",")+(dec===undefined?"":"."+dec);
    }

    function reportCard(s) {
        if (!s || typeof s!=="object" || !s.period || !Number.isSafeInteger(s.total) || s.total<0) return null;
        const profit=formatMoney(s.realized_profit),cost=formatMoney(s.ending_cost);
        if(profit===null || cost===null || !/^\d{4}-\d{2}-\d{2}$/.test(s.period.start) || !/^\d{4}-\d{2}-\d{2}$/.test(s.period.end)) return null;
        const card=el("section","report-snapshot");
        card.setAttribute("aria-label","工具資料摘要");
        const header=el("div","snapshot-heading");
        const left=el("div","");
        left.append(el("strong","","投資學習摘要"),
            el("p","snapshot-period",s.period.start+" 至 "+s.period.end+" · 個人交易日誌"));
        header.append(left);
        if(reportUrl) {
            const link=el("a","snapshot-link","查看同期間報告");
            const url=new URL(reportUrl,location.href);
            url.search=new URLSearchParams({period:"custom",start:s.period.start,end:s.period.end}).toString();
            link.href=url.toString();header.append(link);
        }
        card.append(header);
        const grid=el("div","snapshot-grid");
        const items=[
            ["交易次數",String(s.total), "筆",""],
            ["已實現損益",profit==="無法確認"?profit:(s.profit_state==="positive"&&!profit.startsWith("-")?"+":"")+profit, s.realized_profit===null?"":"元 · 未扣費用",s.realized_profit!==null&&s.profit_state==="positive"?"profit-positive":s.realized_profit!==null&&s.profit_state==="negative"?"profit-negative":""],
            ["期末持有成本",cost,s.ending_cost===null?"":"元 · 非市值",""]
        ];
        for(const [label,value,unit,cls] of items) {
            const metric=el("div","snapshot-metric");
            metric.append(el("span","",label),el("strong",cls,value));
            if(unit)metric.append(el("span","",unit));
            grid.append(metric);
        }
        card.append(grid,el("p","snapshot-note","移動加權平均成本；未計入手續費、交易稅、股利與公司行動調整。"));
        if(s.profit_state==="unavailable") card.append(el("p","snapshot-note","歷史交易成本資料不足，請核對交易日誌。"));
        return card;
    }

    function addCopyButton(parent, text) {
        const bar=el("div","message-actions");
        const copy=el("button","","複製");
        copy.type="button";
        copy.addEventListener("click",async()=>{
            try {
                await navigator.clipboard.writeText(text);
                copy.textContent="已複製";
                setTimeout(()=>{copy.textContent="複製";},1200);
            } catch {
                copy.textContent="無法複製，請選取文字";
            }
        });
        bar.append(copy);
        parent.append(bar);
    }

    function addRetryButton(parent, text) {
        const bar=el("div","message-actions");
        const retry=el("button","retry-question","將問題帶回輸入框");
        retry.type="button";
        retry.addEventListener("click",()=>{
            if(busy())return;
            if(input.value.trim() && input.value.trim()!==text && !window.confirm("取代尚未送出的草稿？"))return;
            input.value=text;
            updateControls();
            input.focus({preventScroll:true});
        });
        bar.append(retry,el("span","message-action-note","重新送出將新增一則問題，不會自動重試。"));
        parent.append(bar);
    }

    function renderAnswer(content,data,elapsed) {
        content.replaceChildren();
        const card=reportCard(data.learning_report_snapshot);
        if(card)content.append(card);
        content.append(renderMarkdown(data.output));
        const calls=Array.isArray(data.tool_calls)?data.tool_calls:[];
        if(calls.some(c=>c?.status==="error"||c?.status==="called"))content.append(el("p","research-data-note","部分工具失敗或結果尚未確認，請勿把受影響數字視為已驗證；展開工具紀錄查看。"));
        content.append(trace(data,elapsed));
        addCopyButton(content,data.output);
    }

    function restoreHistory(rows,keyword) {
        messages.replaceChildren();
        if(!rows.length) {
            if(initialMessage)messages.append(initialMessage.cloneNode(true));
            return;
        }
        let match=null;
        let lastUser=null;
        let waitingForReply=false;
        for(const row of rows) {
            if(!row || typeof row.content!=="string" || !["assistant","user"].includes(row.role))continue;
            if(row.role==="user") {
                lastUser=row.content;
                waitingForReply=true;
            }
            const kind=row.status==="error"?"error":row.role;
            const item=message(kind,row.content);
            if(row.role==="assistant"&&kind!=="error"&&row.status!=="pending") {
                const calls=Array.isArray(row.tool_calls)?row.tool_calls:[];
                renderAnswer(item.content,{output:row.content,elapsed_ms:row.elapsed_ms,tool_calls:calls,tool_trace_available:calls.length>0});
                waitingForReply=false;
            } else if(row.role==="assistant" && kind==="error" && lastUser) {
                addRetryButton(item.content,lastUser);
                waitingForReply=false;
            }
            if(keyword && row.content.includes(keyword)) {
                item.node.classList.add("history-match");
                if(!match)match=item.node;
            }
        }
        if(waitingForReply&&lastUser) {
            const notice=message("error","此問題尚未找到已保存的回答。");
            addRetryButton(notice.content,lastUser);
        }
        requestAnimationFrame(()=>{if(match)reveal(match);else scrollLatest();});
    }

    async function openConversation(id,keyword="",skipDraftCheck=false) {
        if(busy() || !uuidPattern.test(id))return;
        if(id===sessionId&&conversationPersisted&&!keyword){setHistoryOpen(false);return;}
        if(!skipDraftCheck&&input.value.trim()&&!window.confirm("切換研究對話？目前未送出的草稿將清除。"))return;
        isOpening=true;
        updateControls();
        const priorStatus=conversationStatus.textContent;
        conversationStatus.textContent="讀取研究紀錄…";
        try {
            const data=await api(historyApi+"/"+encodeURIComponent(id));
            if(!data.conversation||data.conversation.id!==id||!Array.isArray(data.messages))throw new Error("對話資料格式異常。");
            sessionId=id;
            conversationPersisted=true;
            setTitle(data.conversation.title);
            input.value="";
            closeResearch();
            $("comparisonResult").hidden=true;
            setToolsOpen(false);
            restoreHistory(data.messages,keyword);
            updateUrl();
            renderHistory();
            conversationStatus.textContent="歷史對話";
            setHistoryOpen(false);
        } catch(error) {
            conversationStatus.textContent=priorStatus;
            historyStatus.textContent=error.message||"無法讀取對話。";
            historyRefresh.hidden=false;
        } finally {
            isOpening=false;
            updateControls();
        }
    }

    function startNewChat({focus=true}={}) {
        sessionId=newSession();
        conversationPersisted=false;
        setTitle("新研究對話");
        if(initialMessage)messages.replaceChildren(initialMessage.cloneNode(true));
        else messages.replaceChildren();
        input.value="";
        conversationStatus.textContent="準備研究";
        closeResearch();
        $("comparisonResult").hidden=true;
        setToolsOpen(false);
        updateUrl();
        renderHistory();
        updateControls();
        scrollLatest();
        if(focus)input.focus({preventScroll:true});
    }

    async function submit() {
        const text=input.value.trim();
        if(busy() || !text || text.length>2000)return;
        if(!workbench.hidden) {
            closeResearch();
            $("comparisonResult").hidden=true;
            setToolsOpen(false);
        }
        const requestSession=sessionId;
        const controller=new AbortController();
        const deadline=setTimeout(()=>controller.abort(),110000);
        const user=message("user",text);
        input.value="";
        isLoading=true;
        updateControls();
        conversationStatus.textContent="處理中 · 0 秒";
        const pending=message("assistant","正在處理你的研究問題…");
        pending.node.setAttribute("aria-busy","true");
        const start=performance.now();
        const ticker=setInterval(()=>{
            conversationStatus.textContent="處理中 · "+Math.floor((performance.now()-start)/1000)+" 秒";
            pending.content.textContent="正在處理研究問題 · "+Math.floor((performance.now()-start)/1000)+" 秒";
        },1000);
        setToolsOpen(false);
        scrollLatest();
        try {
            const response=await fetch("/api/agent/chat", {
                method:"POST",
                credentials:"same-origin",
                cache:"no-store",
                headers:{"Content-Type":"application/json","X-CSRF-Token":form.dataset.csrfToken||""},
                body:JSON.stringify({message:text,session_id:requestSession}),
                signal:controller.signal
            });
            let data;
            try { data=await response.json(); } catch { throw new Error("AI 服務未回傳有效資料，請稍後再試。"); }
            if(!response.ok || data?.status!=="ok" || typeof data.output!=="string" || !data.output.trim()) {
                throw new Error(statusError(response,data,"AI 服務暫時無法完成研究。"));
            }
            // Reject an explicitly mismatched conversation ID.
            if(data.conversation_id && data.conversation_id!==requestSession)throw new Error("回覆的對話識別碼不一致，未顯示資料。");
            if(data.conversation_id===sessionId) {
                if(!conversationPersisted)setTitle(text.slice(0,40));
                conversationPersisted=true;
                updateUrl();
            }
            const shouldReveal=visibleAtBottom();
            const elapsed=performance.now()-start;
            pending.node.removeAttribute("aria-busy");
            renderAnswer(pending.content,data,elapsed);
            conversationStatus.textContent="回覆完成 · "+timeLabel(elapsed);
            if(shouldReveal)reveal(pending.node);
            else updateLatestButton();
        } catch(error) {
            const shouldReveal=visibleAtBottom();
            pending.node.className="message error-message";
            pending.node.removeAttribute("aria-busy");
            pending.node.firstElementChild.textContent="無法完成研究";
            pending.content.textContent=error?.name==="AbortError"?"等待逾時。伺服器可能仍在處理，請先查看歷史對話，避免重複送出。":error instanceof TypeError?"無法連線至 AI 服務，請確認 Flask 與 n8n 是否正常運作。":error instanceof Error?error.message:"連線失敗，請稍後再試。";
            addRetryButton(pending.content,text);
            conversationStatus.textContent="本次未完成";
            // Preserve a draft already typed during the request; never auto-resend.
            if(!input.value.trim())input.value=text;
            if(shouldReveal)reveal(pending.node);
        } finally {
            clearInterval(ticker);
            clearTimeout(deadline);
            isLoading=false;
            updateControls();
            refreshHistory().then(items=>{
                if(sessionId!==requestSession)return;
                const active=items?.find(item=>item.id===requestSession);
                if(active) {
                    conversationPersisted=true;
                    setTitle(active.title);
                    updateUrl();
                    renderHistory();
                }
            });
        }
    }

    renameButton.addEventListener("click",async()=>{
        if(busy()||!conversationPersisted)return;
        const title=window.prompt("輸入新的研究對話名稱（1～80 字元）",currentTitle);
        if(title===null)return;
        const cleaned=title.trim();
        if(!cleaned||cleaned.length>80){historyStatus.textContent="對話名稱須為 1～80 字元。";return;}
        isMutating=true;
        updateControls();
        try {
            await api(historyApi+"/"+encodeURIComponent(sessionId),{method:"PATCH",body:JSON.stringify({title:cleaned})});
            setTitle(cleaned);
            await refreshHistory();
        } catch(error){historyStatus.textContent=error.message;historyRefresh.hidden=false;}
        finally{isMutating=false;updateControls();}
    });
    deleteButton.addEventListener("click",async()=>{
        if(busy()||!conversationPersisted)return;
        if(!window.confirm("確定刪除「"+currentTitle+"」及平台中的已保存訊息？此操作無法復原；n8n 的記憶或執行紀錄可能仍保留。"))return;
        isMutating=true;
        updateControls();
        try {
            await api(historyApi+"/"+encodeURIComponent(sessionId),{method:"DELETE"});
            startNewChat({focus:false});
            await refreshHistory();
        } catch(error){historyStatus.textContent=error.message;historyRefresh.hidden=false;}
        finally{isMutating=false;updateControls();}
    });
    historySearch.addEventListener("input",()=>{
        clearTimeout(searchTimer);
        listRevision++;
        listController?.abort();
        searchTimer=setTimeout(()=>refreshHistory(),250);
    });
    historyRefresh.addEventListener("click",()=>refreshHistory());
    historyToggle.addEventListener("click",()=>setHistoryOpen(!workspace.classList.contains("history-open")));
    $("historyClose")?.addEventListener("click",()=>setHistoryOpen(false));
    closeWorkbenchButton.addEventListener("click",()=>{
        closeResearch();
        $("comparisonResult").hidden=true;
        setToolsOpen(false);
        input.focus({preventScroll:true});
    });
    for(const button of taskButtons) {
        button.addEventListener("click",()=>{
            if(busy())return;
            $("comparisonResult").hidden=true;
            setToolsOpen(true);
            workbench.scrollTop=0;
        });
    }
    $("jumpLatest")?.addEventListener("click",scrollLatest);
    messages.addEventListener("scroll",updateLatestButton,{passive:true});

    form.addEventListener("submit",event=>{event.preventDefault();submit();});
    input.addEventListener("input",updateControls);
    input.addEventListener("compositionstart",()=>composing=true);
    input.addEventListener("compositionend",()=>{composing=false;updateControls();});
    input.addEventListener("keydown",event=>{
        if(event.key==="Enter" && !event.shiftKey && !event.isComposing && !composing && event.keyCode!==229){
            event.preventDefault();
            if(!send.disabled)form.requestSubmit();
        }
    });

    function closeResearch() {
        document.dispatchEvent(new Event("stocklens:research-reset"));
        const taskForm=$("researchTaskForm");
        if(taskForm)taskForm.hidden=true;
        for(const button of taskButtons) {
            button.classList.remove("is-active");
            button.setAttribute("aria-pressed","false");
        }
    }
    $("closeResearchForm")?.addEventListener("click",()=>{
        closeResearch();
        if($("comparisonResult").hidden)setToolsOpen(false);
    });
    $("closeComparison")?.addEventListener("click",()=>{
        const panel=$("comparisonResult");
        if(panel)panel.hidden=true;
        if($("researchTaskForm").hidden)setToolsOpen(false);
    });
    for(const button of prompts) {
        button.addEventListener("click",()=>{
            if(busy())return;
            if(input.value.trim()&&!window.confirm("取代尚未送出的草稿？"))return;
            if(button.classList.contains("research-shortcut")){closeResearch();$("comparisonResult").hidden=true;setToolsOpen(false);}
            input.value=button.dataset.prompt||"";
            input.dispatchEvent(new Event("input",{bubbles:true}));
            input.focus({preventScroll:true});

        });
    }

    newChat.addEventListener("click",()=>{
        if(busy())return;
        if(input.value.trim()&&!window.confirm("開始新研究對話？目前未送出的草稿將清除。"))return;
        startNewChat();
        setHistoryOpen(false);
    });
    // After filling the composer, return to chat; the feature buttons stay visible.
    document.addEventListener("stocklens:research-prompt",()=>{
        closeResearch();
        $("comparisonResult").hidden=true;
        setToolsOpen(false);
    });
    // Market page deep links always begin a fresh research draft.
    const url=new URL(window.location.href);
    const stockCode=(url.searchParams.get("stock_code")||"").trim().toUpperCase();
    const requestedId=url.searchParams.get("conversation")||"";
    const deepLink=/^\d{4,6}[A-Z]?$/.test(stockCode);
    async function initialize() {
        isOpening=true;
        updateControls();
        const items=await refreshHistory();
        isOpening=false;
        updateControls();
        if(deepLink) {
            startNewChat({focus:false});
            input.value="請整合 "+stockCode+" 的最近收盤價、基本面金融指標及近三個月技術面資料，提供結構化研究、風險摘要與資料來源。";
            const nextUrl=new URL(location.href);
            nextUrl.searchParams.delete("stock_code");
            window.history.replaceState(null,"",nextUrl.pathname+nextUrl.search+nextUrl.hash);
            input.focus({preventScroll:true});
        } else {
            // URL IDs are opaque and still verified by the authenticated server.
            const target=uuidPattern.test(requestedId)?requestedId:items?.[0]?.id;
            if(target)await openConversation(target,"",true);
        }
        updateControls();
        updateLatestButton();
    }
    initialize();
})();
