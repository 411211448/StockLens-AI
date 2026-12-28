const chatForm = document.getElementById("chatForm");
const chatInput = document.getElementById("chatInput");
const chatMessages = document.getElementById("chatMessages");
const sendButton = document.getElementById("sendButton");
const promptButtons = document.querySelectorAll(".prompt-btn");

let isLoading = false;
let sessionId = crypto.randomUUID();

const newChatButton = document.getElementById("newChatButton");

function renderInline(container, text) {
    const parts = text.split(
        /(\*\*[^*\n]+\*\*|\*[^*\n]+\*|`[^`\n]+`)/g
    );

    parts.forEach(part => {
        let element;

        if (part.startsWith("**") && part.endsWith("**")) {
            element = document.createElement("strong");
            element.textContent = part.slice(2, -2);

        } else if (part.startsWith("*") && part.endsWith("*")
            && part.length > 2) {
            element = document.createElement("em");
            element.textContent = part.slice(1, -1);

        } else if (part.startsWith("`") && part.endsWith("`")
            && part.length > 2) {
            element = document.createElement("code");
            element.textContent = part.slice(1, -1);

        } else {
            element = document.createTextNode(part);
        }

        container.appendChild(element);
    });
}


function renderMarkdown(container, text) {
    const lines = text.replace(/\r\n/g, "\n").split("\n");

    const tableCells = line =>
        line.trim()
            .replace(/^\|/, "")
            .replace(/\|$/, "")
            .split("|")
            .map(cell => cell.trim());

    const isTableDivider = line => {
        const cells = tableCells(line);
        return cells.length >= 2 &&
            cells.every(cell => /^:?-{3,}:?$/.test(cell));
    };

    let i = 0;

    while (i < lines.length) {
        const line = lines[i].trim();

        if (!line) {
            i++;
            continue;
        }

        // Markdown 標題
        const heading = line.match(/^(#{1,6})\s+(.+)$/);

        if (heading) {
            const level = Math.min(heading[1].length + 2, 6);
            const element = document.createElement(`h${level}`);

            renderInline(element, heading[2]);
            container.appendChild(element);

            i++;
            continue;
        }

        // 水平分隔線
        if (/^(?:-{3,}|\*{3,}|_{3,})$/.test(line)) {
            container.appendChild(document.createElement("hr"));

            i++;
            continue;
        }

        // Markdown 表格
        if (
            line.includes("|") &&
            i + 1 < lines.length &&
            isTableDivider(lines[i + 1])
        ) {
            const headers = tableCells(line);
            const wrapper = document.createElement("div");
            wrapper.className = "ai-table-wrapper";

            const table = document.createElement("table");
            const thead = document.createElement("thead");
            const tbody = document.createElement("tbody");

            const headerRow = document.createElement("tr");

            headers.forEach(value => {
                const th = document.createElement("th");
                renderInline(th, value);
                headerRow.appendChild(th);
            });

            thead.appendChild(headerRow);
            table.appendChild(thead);

            i += 2;

            while (
                i < lines.length &&
                lines[i].trim() &&
                lines[i].includes("|")
            ) {
                const cells = tableCells(lines[i]);

                if (cells.length !== headers.length) break;

                const row = document.createElement("tr");

                cells.forEach(value => {
                    const td = document.createElement("td");
                    renderInline(td, value);
                    row.appendChild(td);
                });

                tbody.appendChild(row);
                i++;
            }

            table.appendChild(tbody);
            wrapper.appendChild(table);
            container.appendChild(wrapper);

            continue;
        }

        // 條列清單
        const unordered = /^[-*+]\s+(.+)$/;
        const ordered = /^\d+[.)]\s+(.+)$/;

        if (unordered.test(line) || ordered.test(line)) {
            const numbered = ordered.test(line);
            const pattern = numbered ? ordered : unordered;

            const list = document.createElement(
                numbered ? "ol" : "ul"
            );

            if (numbered) {
                list.start = parseInt(line, 10);
            }

            while (i < lines.length) {
                const match = lines[i].trim().match(pattern);

                if (!match) break;

                const item = document.createElement("li");
                renderInline(item, match[1]);

                list.appendChild(item);
                i++;
            }

            container.appendChild(list);
            continue;
        }

        // 一般段落
        const paragraph = document.createElement("p");

        renderInline(paragraph, line);
        container.appendChild(paragraph);

        i++;
    }
}

function createToolTrace(toolCalls) {
    if (!Array.isArray(toolCalls) || !toolCalls.length) {
        return null;
    }

    const panel = document.createElement("div");
    panel.className = "tool-trace";

    const header = document.createElement("div");
    header.className = "tool-trace-header";

    const title = document.createElement("strong");
    title.textContent = "AI 工具執行紀錄";

    const count = document.createElement("span");
    count.className = "tool-trace-count";
    count.textContent = `${toolCalls.length} 次調用`;

    header.appendChild(title);
    header.appendChild(count);
    panel.appendChild(header);

    toolCalls.forEach(call => {
        const row = document.createElement("div");
        row.className = "tool-trace-row";

        const info = document.createElement("div");
        info.className = "tool-trace-info";

        const name = document.createElement("div");
        name.className = "tool-trace-name";
        name.textContent = call.label || "分析工具";

        const code = document.createElement("small");
        code.textContent = call.tool || "";

        info.appendChild(name);
        info.appendChild(code);

        const badge = document.createElement("span");

        const status = ["success", "error", "called"]
            .includes(call.status)
            ? call.status
            : "called";

        badge.className = `tool-status ${status}`;

        if (status === "success") {
            badge.textContent = "✓ 執行成功";
        } else if (status === "error") {
            badge.textContent = "執行失敗";
        } else {
            badge.textContent = "已調用，待確認";
        }

        row.appendChild(info);
        row.appendChild(badge);
        panel.appendChild(row);
    });

    return panel;
}

function addMessage(type, text, toolCalls = []) {
    const message = document.createElement("div");
    message.className = `message ${type}-message`;

    const label = document.createElement("div");
    label.className = "message-label";

    if (type === "user") {
        label.textContent = "您";
    } else if (type === "error") {
        label.textContent = "系統通知";
    } else {
        label.textContent = "StockLens AI";
    }

    const content = document.createElement("div");
    content.className = "message-content";

    if (type === "assistant") {
        content.classList.add("ai-markdown");
        renderMarkdown(content, text);
    } else {
        content.textContent = text;
    }

    message.appendChild(label);

    if (type === "assistant") {
        const tracePanel = createToolTrace(toolCalls);

        if (tracePanel) {
            message.appendChild(tracePanel);
        }
    }

    message.appendChild(content);

    chatMessages.appendChild(message);
    chatMessages.scrollTop = chatMessages.scrollHeight;

    return message;
}

function updateControls() {
    sendButton.disabled = isLoading || !chatInput.value.trim();
    chatInput.disabled = isLoading;
    
    if (newChatButton) {
        newChatButton.disabled = isLoading;
    }

    sendButton.textContent = isLoading
        ? "分析中..."
        : "發送訊息";

    promptButtons.forEach(button => {
        button.disabled = isLoading;
    });
}

chatInput.addEventListener("input", updateControls);

promptButtons.forEach(button => {
    button.addEventListener("click", () => {
        if (isLoading) return;

        chatInput.value = button.dataset.prompt;
        updateControls();
        chatInput.focus();
    });
});

chatForm.addEventListener("submit", async event => {
    event.preventDefault();

    const message = chatInput.value.trim();

    if (!message || isLoading) return;

    addMessage("user", message);

    chatInput.value = "";
    isLoading = true;
    updateControls();

    const loading = addMessage(
        "assistant",
        "正在分析您的問題，請稍候..."
    );

    try {
        const response = await fetch("/api/agent/chat", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
                "X-CSRF-Token": chatForm.dataset.csrfToken
            },
            body: JSON.stringify({
                message: message,
                session_id: sessionId
            })
        });

        const data = await response.json().catch(() => null);

        loading.remove();

        if (
            !response.ok ||
            data?.status !== "ok" ||
            typeof data.output !== "string"
        ) {
            addMessage(
                "error",
                data?.message || "AI 服務回應異常，請稍後再試。"
            );
        } else {
            addMessage(
                "assistant",
                data.output,
                data.tool_trace_available === true
                    ? data.tool_calls
                    : []
            );
        }

    } catch (error) {
        loading.remove();

        addMessage(
            "error",
            "無法連線至 AI 服務，請確認 Flask 與 n8n 是否正常運作。"
        );

    } finally {
        isLoading = false;
        updateControls();
        chatInput.focus();
    }
});

updateControls();

newChatButton?.addEventListener("click", () => {
        if (isLoading) return;

    sessionId = crypto.randomUUID();
    chatMessages.replaceChildren();
    chatInput.value = "";

    addMessage(
        "assistant",
        "您好！已為您開啟新的對話。今天想了解什麼投資問題？"
    );

    updateControls();
    chatInput.focus();
});

(() => {
    const url = new URL(window.location.href);

    const stockCode = (
        url.searchParams.get("stock_code") || ""
    ).trim().toUpperCase();

    if (!/^\d{4,6}[A-Z]?$/.test(stockCode)) return;

    chatInput.value =
        `請整合 ${stockCode} 的最近收盤價、` +
        `基本面金融指標及近三個月技術面資料，` +
        `提供完整股票研究報告、風險分析與資料來源。`;

    updateControls();
    chatInput.focus();

    url.searchParams.delete("stock_code");

    window.history.replaceState(
        null,
        "",
        url.pathname + url.search + url.hash
    );
})();